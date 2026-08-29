# -------- CODE START --------

from pox.core import core
from pox.openflow import *
import pox.openflow.libopenflow_01 as of
from pox.lib.packet.arp import arp
from pox.lib.packet.ipv4 import ipv4
from pox.lib.addresses import EthAddr, IPAddr
from pox.lib.packet.ethernet import ethernet

log = core.getLogger()

import time
import random


class SimpleLoadBalancer(object):

    def __init__(self, service_ip, server_ips=[]):
        core.openflow.addListeners(self)

        # Public IP address of the service
        self.service_ip = service_ip

        # List of real backend server IP addresses
        self.server_ips = server_ips

        # Server information:
        # server IP -> {MAC address, switch port}
        self.server_mapping = {}

        # Client information:
        # client IP -> {MAC address, switch port}
        self.client_mapping = {}

        # Load-balancing decision:
        # client IP -> selected server IP
        self.lb_mapping = {}

        # Fake MAC address is initialized when the switch connects
        self.lb_mac = None

        # Connection to the OpenFlow switch
        self.connection = None

        log.info("Simple Load Balancer initialized")
        log.info("Service IP: %s", self.service_ip)
        log.info("Servers: %s", self.server_ips)

    def _handle_ConnectionUp(self, event):  # new switch connection
        self.lb_mac = EthAddr("0A:00:00:00:00:01")
        self.connection = event.connection

        log.info("Switch connected to Simple Load Balancer")
        log.info("Load Balancer MAC: %s", self.lb_mac)

        # Proactively discover every server's MAC address
        for server_ip in self.server_ips:
            log.info("Sending ARP request for server %s", server_ip)
            self.send_proxied_arp_request(self.connection, server_ip)

    def update_lb_mapping(self, client_ip):
        # Select randomly from servers that have already
        # been discovered through ARP
        available_servers = list(self.server_mapping.keys())

        if not available_servers:
            log.warning("No backend servers have been discovered yet")
            return None

        # Randomly select one available backend server
        selected_server = random.choice(available_servers)

        # Store the load-balancing decision
        self.lb_mapping[client_ip] = selected_server

        log.info(
            "Load balancer selected server %s for client %s",
            selected_server,
            client_ip
        )

        return selected_server

    def send_proxied_arp_reply(
        self,
        packet,
        connection,
        outport,
        requested_mac
    ):
        # Extract the original ARP request
        request = packet.payload

        # Create the ARP reply
        a = arp()
        a.opcode = arp.REPLY

        # Pretend that the requested IP belongs to the load balancer
        a.hwsrc = requested_mac
        a.protosrc = request.protodst

        # Send the reply back to the original requester
        a.hwdst = request.hwsrc
        a.protodst = request.protosrc

        # Wrap the ARP reply inside an Ethernet frame
        e = ethernet()
        e.type = ethernet.ARP_TYPE
        e.src = requested_mac
        e.dst = request.hwsrc
        e.payload = a

        # Create an OpenFlow packet-out message
        msg = of.ofp_packet_out()
        msg.data = e.pack()

        # Send the packet through the port where the ARP request came from
        msg.actions.append(
            of.ofp_action_output(port=outport)
        )

        connection.send(msg)

        log.info(
            "Sent proxied ARP reply: %s is at %s",
            request.protodst,
            requested_mac
        )

    def send_proxied_arp_request(self, connection, ip):
        # Create an ARP request
        a = arp()
        a.opcode = arp.REQUEST

        # The request comes from the load balancer's fake MAC
        a.hwsrc = self.lb_mac

        # We don't assign a meaningful sender IP here
        a.protosrc = IPAddr("0.0.0.0")

        # Unknown destination MAC address
        a.hwdst = EthAddr("00:00:00:00:00:00")

        # IP address whose MAC we want to discover
        a.protodst = ip

        # Wrap the ARP request inside an Ethernet frame
        e = ethernet()
        e.type = ethernet.ARP_TYPE
        e.src = self.lb_mac
        e.dst = EthAddr("ff:ff:ff:ff:ff:ff")
        e.payload = a

        # Send the packet out through all switch ports
        msg = of.ofp_packet_out()
        msg.data = e.pack()

        msg.actions.append(
            of.ofp_action_output(port=of.OFPP_FLOOD)
        )

        connection.send(msg)

        log.info("ARP request flooded for IP %s", ip)

    def install_flow_rule_client_to_server(
        self,
        connection,
        outport,
        client_ip,
        server_ip,
        buffer_id=of.NO_BUFFER
    ):
        # Create an OpenFlow flow rule
        msg = of.ofp_flow_mod()

        # Assignment requirement: expire after 10 seconds of inactivity
        msg.idle_timeout = 10

        # Keep the default hard timeout unchanged
        msg.buffer_id = buffer_id

        # -------------------------
        # MATCH
        # -------------------------

        # Match IP packets only (EtherType 0x800)
        msg.match.dl_type = 0x800

        # Match packets from this client
        msg.match.nw_src = client_ip

        # Match packets directed to the public service IP
        msg.match.nw_dst = self.service_ip

        # -------------------------
        # ACTIONS
        # -------------------------

        # The server should see the load balancer's fake MAC
        msg.actions.append(
            of.ofp_action_dl_addr.set_src(self.lb_mac)
        )

        # Rewrite destination MAC to the selected server's MAC
        msg.actions.append(
            of.ofp_action_dl_addr.set_dst(
                self.server_mapping[server_ip]["mac"]
            )
        )

        # Rewrite the service IP to the real server IP
        msg.actions.append(
            of.ofp_action_nw_addr.set_dst(server_ip)
        )

        # Send the packet to the selected server's switch port
        msg.actions.append(
            of.ofp_action_output(port=outport)
        )

        # Install the rule in the switch
        connection.send(msg)

        log.info(
            "Installed CLIENT -> SERVER flow: %s -> %s "
            "(server %s, port %s)",
            client_ip,
            self.service_ip,
            server_ip,
            outport
        )

    def install_flow_rule_server_to_client(
        self,
        connection,
        outport,
        server_ip,
        client_ip,
        buffer_id=of.NO_BUFFER
    ):
        # Create an OpenFlow flow rule
        msg = of.ofp_flow_mod()

        # Assignment requirement: expire after 10 seconds of inactivity
        msg.idle_timeout = 10

        # Keep the default hard timeout unchanged
        msg.buffer_id = buffer_id

        # -------------------------
        # MATCH
        # -------------------------

        # Match IP packets only (EtherType 0x800)
        msg.match.dl_type = 0x800

        # Match packets coming from this server
        msg.match.nw_src = server_ip

        # Match packets going to this client
        msg.match.nw_dst = client_ip

        # -------------------------
        # ACTIONS
        # -------------------------

        # Client should see the source MAC as the load balancer
        msg.actions.append(
            of.ofp_action_dl_addr.set_src(self.lb_mac)
        )

        # Destination MAC must be the client's real MAC
        msg.actions.append(
            of.ofp_action_dl_addr.set_dst(
                self.client_mapping[client_ip]["mac"]
            )
        )

        # Rewrite the real server IP to the public service IP
        msg.actions.append(
            of.ofp_action_nw_addr.set_src(self.service_ip)
        )

        # Send the packet to the client's switch port
        msg.actions.append(
            of.ofp_action_output(port=outport)
        )

        # Install the rule in the switch
        connection.send(msg)

        log.info(
            "Installed SERVER -> CLIENT flow: server %s -> client %s (port %s)",
            server_ip,
            client_ip,
            outport
        )

    def _handle_PacketIn(self, event):
        packet = event.parsed
        connection = event.connection
        inport = event.port

        # -------------------------------------------------
        # ARP PACKETS
        # -------------------------------------------------
        if packet.type == packet.ARP_TYPE:
            # Extract the ARP packet
            arp_packet = packet.payload

            log.info(
                "ARP packet received: opcode=%s, source=%s, destination=%s",
                arp_packet.opcode,
                arp_packet.protosrc,
                arp_packet.protodst
            )

            # -------------------------------------------------
            # CASE 1: ARP reply from a backend server
            # -------------------------------------------------
            if arp_packet.opcode == arp.REPLY:
                source_ip = arp_packet.protosrc

                # Check whether the reply came from one of our servers
                if source_ip in self.server_ips:
                    self.server_mapping[source_ip] = {
                        "mac": arp_packet.hwsrc,
                        "port": inport
                    }

                    log.info(
                        "Discovered server %s -> MAC %s, port %s",
                        source_ip,
                        arp_packet.hwsrc,
                        inport
                    )

                    return

            # -------------------------------------------------
            # CASE 2: ARP request
            # -------------------------------------------------
            elif arp_packet.opcode == arp.REQUEST:
                source_ip = arp_packet.protosrc
                destination_ip = arp_packet.protodst

                # ---------------------------------------------
                # CLIENT asks: Who has the SERVICE IP?
                # ---------------------------------------------
                if destination_ip == self.service_ip:
                    # Store client MAC address and switch port
                    self.client_mapping[source_ip] = {
                        "mac": arp_packet.hwsrc,
                        "port": inport
                    }

                    log.info(
                        "Client %s requested service IP %s",
                        source_ip,
                        self.service_ip
                    )

                    # Reply using the fake load balancer MAC
                    self.send_proxied_arp_reply(
                        packet,
                        connection,
                        inport,
                        self.lb_mac
                    )

                    return

                # ---------------------------------------------
                # SERVER asks: Who has a CLIENT IP?
                # ---------------------------------------------
                elif source_ip in self.server_ips:
                    requested_client_ip = destination_ip

                    # We should already know the client because
                    # it previously requested the service IP
                    if requested_client_ip in self.client_mapping:
                        log.info(
                            "Server %s requested client %s",
                            source_ip,
                            requested_client_ip
                        )

                        # Reply with the fake load balancer MAC
                        self.send_proxied_arp_reply(
                            packet,
                            connection,
                            inport,
                            self.lb_mac
                        )

                    else:
                        log.warning(
                            "Server requested unknown client IP %s",
                            requested_client_ip
                        )

                    return

            log.info("Unhandled ARP packet")
            return

    # -------------------------------------------------
    # IP PACKETS
        # -------------------------------------------------
        # IP PACKETS
        # -------------------------------------------------
        elif packet.type == packet.IP_TYPE:
            # Extract IPv4 packet
            ip_packet = packet.payload

            source_ip = ip_packet.srcip
            destination_ip = ip_packet.dstip

            log.info(
                "IP packet received: %s -> %s",
                source_ip,
                destination_ip
            )

            # -------------------------------------------------
            # CASE 1: CLIENT -> SERVICE
            # -------------------------------------------------
            # Traffic must:
            # 1. Not come from a backend server
            # 2. Be directed to the public service IP

            if (
                source_ip not in self.server_ips
                and destination_ip == self.service_ip
            ):
                log.info(
                    "New client request: %s -> service %s",
                    source_ip,
                    destination_ip
                )

                # Make sure we know this client
                if source_ip not in self.client_mapping:
                    log.warning(
                        "Unknown client %s. No ARP information available.",
                        source_ip
                    )

                    return

                # Select a backend server
                server_ip = self.update_lb_mapping(source_ip)

                # Make sure a server was selected
                if server_ip is None:
                    log.warning(
                        "No discovered backend server available"
                    )

                    return

                # Make sure the selected server was discovered
                if server_ip not in self.server_mapping:
                    log.warning(
                        "Server %s has not been discovered yet",
                        server_ip
                    )

                    return

                # Get selected server's switch port
                server_port = self.server_mapping[server_ip]["port"]

                # Install CLIENT -> SERVER flow
                self.install_flow_rule_client_to_server(
                    connection,
                    server_port,
                    source_ip,
                    server_ip,
                    event.ofp.buffer_id
                )

                # Install SERVER -> CLIENT reverse flow
                client_port = self.client_mapping[source_ip]["port"]

                self.install_flow_rule_server_to_client(
                    connection,
                    client_port,
                    server_ip,
                    source_ip
                )

                return

            # -------------------------------------------------
            # CASE 2: SERVER -> CLIENT
            # -------------------------------------------------
            elif source_ip in self.server_ips:
                client_ip = destination_ip

                # Make sure we know the client
                if client_ip not in self.client_mapping:
                    log.warning(
                        "Server %s is trying to reach unknown client %s",
                        source_ip,
                        client_ip
                    )

                    return

                log.info(
                    "Server response detected: %s -> %s",
                    source_ip,
                    client_ip
                )

                # If the reverse flow reached the controller,
                # install the SERVER -> CLIENT rule
                client_port = self.client_mapping[client_ip]["port"]

                self.install_flow_rule_server_to_client(
                    connection,
                    client_port,
                    source_ip,
                    client_ip,
                    event.ofp.buffer_id
                )

                return

            # -------------------------------------------------
            # Ignore other IP traffic
            # -------------------------------------------------
            else:
                log.info(
                    "Ignoring IP packet: %s -> %s",
                    source_ip,
                    destination_ip
                )

                return

        # -------------------------------------------------
        # UNKNOWN PACKET TYPE
        # -------------------------------------------------
        else:
            log.info(
                "Unknown Packet type: %s",
                packet.type
            )

            return

# launch application with following arguments:
# ip: public service IP, servers: IP addresses of servers (in string format)
def launch(ip, servers):
    log.info("Loading Simple Load Balancer module")

    # Convert comma-separated server IPs into a list
    server_ips = servers.replace(",", " ").split()

    # Convert server IP strings into POX IPAddr objects
    server_ips = [IPAddr(x) for x in server_ips]

    # Convert the public service IP into an IPAddr object
    service_ip = IPAddr(ip)

    # Create and register the load balancer application
    core.registerNew(
        SimpleLoadBalancer,
        service_ip,
        server_ips
    )


# -------- CODE END --------