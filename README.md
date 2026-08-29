# Simple Load Balancer using POX, OpenFlow and Mininet

## Table of Contents

1. [Project Overview](#project-overview)
2. [Problem Statement](#problem-statement)
3. [Architecture](#architecture)
4. [Network Topology](#network-topology)
5. [Project Components](#project-components)
6. [How the Load Balancer Works](#how-the-load-balancer-works)
7. [Load Balancing Strategy](#load-balancing-strategy)
8. [ARP Handling](#arp-handling)
9. [Packet Forwarding and Address Rewriting](#packet-forwarding-and-address-rewriting)
10. [OpenFlow Flow Rules](#openflow-flow-rules)
11. [Project Structure](#project-structure)
12. [Prerequisites](#prerequisites)
13. [How to Run the Project](#how-to-run-the-project)
14. [Testing](#testing)
15. [Verifying OpenFlow Rules](#verifying-openflow-rules)
16. [Expected Behaviour](#expected-behaviour)
17. [Important Data Structures](#important-data-structures)
18. [Main Functions](#main-functions)
19. [Conclusion](#conclusion)

---

# Project Overview

This project implements a simple Software Defined Networking (SDN) load balancer using the POX controller framework, OpenFlow, Open vSwitch, and Mininet.

The load balancer exposes a single public service IP address to multiple clients. Behind this public service IP, multiple backend servers are available.

Clients do not directly choose or communicate with a backend server. Instead, they send their traffic to a single public service IP. The SDN controller receives the traffic, selects one backend server, rewrites the packet addresses, and installs OpenFlow rules in the switch.

As a result, the clients experience the system as a single service while the controller transparently distributes requests among multiple backend servers.

The project demonstrates several important SDN concepts:

- Centralized network control
- OpenFlow-based forwarding
- ARP proxying
- Dynamic flow rule installation
- Load balancing
- IP address rewriting
- MAC address rewriting
- Bidirectional traffic forwarding

---

# Problem Statement

A group of clients needs to access a service.

Instead of exposing the real IP address of every backend server, the system exposes a single public service IP.

For example:

```text
Public Service IP: 10.1.2.3
```

The actual backend servers are:

```text
10.0.0.5
10.0.0.6
10.0.0.7
10.0.0.8
```

The clients send packets only to:

```text
10.1.2.3
```

The load balancer selects one backend server and transparently forwards the traffic to it.

The backend server response is then rewritten so that the client believes the response came from the public service IP.

---

# Architecture

The architecture consists of three major components:

1. Clients
2. OpenFlow Switch
3. POX SDN Controller / Load Balancer
4. Backend Servers

The overall architecture is:

```text
                         +-----------------------------+
                         |      POX SDN Controller     |
                         |                             |
                         |   SimpleLoadBalancer.py     |
                         |                             |
                         | - Server Discovery          |
                         | - ARP Proxy                 |
                         | - Load Balancing            |
                         | - Flow Installation         |
                         +-------------+---------------+
                                       |
                                       | OpenFlow
                                       |
                         +-------------v---------------+
                         |                             |
                         |       Open vSwitch          |
                         |            s1               |
                         |                             |
                         +------+------+------+---------+
                                |      |      |
                 +--------------+      |      +--------------+
                 |                     |                     |
                 v                     v                     v

          +-------------+       +-------------+       +-------------+
          |   Clients   |       |   Clients   |       |   Servers   |
          |  h1 - h4    |       |             |       |  h5 - h8    |
          +-------------+       +-------------+       +-------------+

```

The POX controller acts as the control plane.

The Open vSwitch acts as the data plane.

The controller decides how packets should be forwarded and installs flow rules into the switch.

Once flow rules are installed, subsequent packets can be forwarded directly by the switch without sending every packet to the controller.

---

# Network Topology

The Mininet topology contains one switch and eight hosts.

```text
                         +-------------------+
                         |      Switch s1    |
                         +-------------------+
                          /   /   /   /   \
                         /   /   /   /     \
                        /   /   /   /       \
                      h1  h2  h3  h4      h5 h6 h7 h8
```

The hosts are logically divided into two groups.

## Clients

```text
h1 -> 10.0.0.1
h2 -> 10.0.0.2
h3 -> 10.0.0.3
h4 -> 10.0.0.4
```

## Backend Servers

```text
h5 -> 10.0.0.5
h6 -> 10.0.0.6
h7 -> 10.0.0.7
h8 -> 10.0.0.8
```

## Public Service

```text
Service IP: 10.1.2.3
```

The service IP does not belong directly to one of the Mininet hosts.

Instead, it is represented by the load balancer.

The load balancer uses the following fake MAC address:

```text
0A:00:00:00:00:01
```

---

# Project Components

The project uses the following technologies.

## POX

POX is the SDN controller framework used to implement the load balancer logic.

The controller:

- Receives PacketIn events
- Processes ARP packets
- Processes IP packets
- Selects backend servers
- Installs OpenFlow flow rules

## OpenFlow

OpenFlow is used for communication between the controller and the switch.

The controller sends flow modification messages to the switch.

These rules define:

- Which packets should be matched
- How packet addresses should be modified
- Which switch port should forward the packet

## Open vSwitch

Open vSwitch acts as the OpenFlow switch.

It receives forwarding rules from the POX controller and applies them to network packets.

## Mininet

Mininet is used to create the virtual network topology containing:

- One OpenFlow switch
- Four clients
- Four backend servers

---

# How the Load Balancer Works

The operation of the load balancer can be divided into several stages.

---

## Stage 1: Switch Connection

When the OpenFlow switch connects to the POX controller, the following function handles the connection:

```python
_handle_ConnectionUp()
```

The load balancer:

1. Stores the OpenFlow switch connection.
2. Initializes the fake load balancer MAC address.
3. Sends ARP requests for all backend server IP addresses.

The fake MAC address is:

```text
0A:00:00:00:00:01
```

The controller then attempts to discover the MAC address and switch port of every backend server.

---

## Stage 2: Backend Server Discovery

The controller sends ARP requests for:

```text
10.0.0.5
10.0.0.6
10.0.0.7
10.0.0.8
```

The ARP requests are flooded through the switch.

Each backend server replies with its MAC address.

For example:

```text
Server IP:  10.0.0.5
Server MAC: 00:00:00:00:00:05
Switch Port: 5
```

The information is stored in:

```text
server_mapping
```

The structure is conceptually:

```text
Server IP
    |
    +-- MAC Address
    |
    +-- Switch Port
```

Example:

```text
10.0.0.5
    MAC  -> 00:00:00:00:00:05
    Port -> 5
```

---

# ARP Handling

ARP is required because clients need a MAC address before sending Ethernet frames to an IP address.

---

## Client Requests the Service IP

Suppose client `h1` wants to communicate with:

```text
10.1.2.3
```

The client first sends an ARP request:

```text
Who has 10.1.2.3?
```

The request reaches the POX controller.

The controller recognizes that the requested IP is the public service IP.

The controller stores the client information:

```text
Client IP
Client MAC
Switch Port
```

The controller then sends an ARP reply:

```text
10.1.2.3 is at 0A:00:00:00:00:01
```

Therefore, the client associates the service IP with the fake load balancer MAC address.

---

## Server Requests a Client MAC Address

A backend server may need to resolve the MAC address of a client.

For example:

```text
Server: 10.0.0.5
Client: 10.0.0.1
```

The server sends:

```text
Who has 10.0.0.1?
```

The load balancer intercepts this request and responds using its fake MAC address.

This allows the load balancer to remain logically between the client and server communication.

---

# Load Balancing Strategy

The current implementation uses random server selection.

The function responsible for selecting a backend server is:

```python
update_lb_mapping(client_ip)
```

A server is selected using:

```python
random.choice(self.server_ips)
```

For example:

```text
Client h1 -> Server h8
Client h2 -> Server h7
Client h3 -> Server h6
Client h4 -> Server h5
```

The actual selection is random, so the selected servers can be different each time the experiment is executed.

The selected mapping is stored as:

```text
Client IP -> Selected Server IP
```

Example:

```text
10.0.0.1 -> 10.0.0.8
```

---

# Packet Forwarding and Address Rewriting

The load balancer performs address rewriting in both directions.

This allows the clients to communicate with a single service IP while the actual traffic reaches different backend servers.

---

## Client to Server Traffic

Suppose the client sends:

```text
Source IP:      10.0.0.1
Destination IP: 10.1.2.3
```

The load balancer selects:

```text
Backend Server: 10.0.0.8
```

The switch modifies the packet.

### Before rewriting

```text
IP Source:      10.0.0.1
IP Destination: 10.1.2.3
```

### After rewriting

```text
IP Source:      10.0.0.1
IP Destination: 10.0.0.8
```

The Ethernet addresses are also modified.

### Source MAC

The packet source MAC is changed to:

```text
0A:00:00:00:00:01
```

### Destination MAC

The packet destination MAC is changed to the selected backend server's MAC.

For example:

```text
00:00:00:00:00:08
```

The packet is then forwarded to the appropriate switch port.

---

## Server to Client Traffic

The backend server sends a response.

For example:

```text
Source IP:      10.0.0.8
Destination IP: 10.0.0.1
```

The load balancer modifies the response.

### Before rewriting

```text
IP Source:      10.0.0.8
IP Destination: 10.0.0.1
```

### After rewriting

```text
IP Source:      10.1.2.3
IP Destination: 10.0.0.1
```

The source MAC is changed to:

```text
0A:00:00:00:00:01
```

The destination MAC is changed to the real MAC address of the client.

The client therefore receives:

```text
Response from 10.1.2.3
```

The client does not need to know which backend server actually processed the request.

---

# OpenFlow Flow Rules

The controller installs two types of flow rules.

---

## Client to Server Flow

The rule matches:

```text
IP Source      = Client IP
IP Destination = Public Service IP
```

The actions are:

```text
1. Change source MAC to Load Balancer MAC
2. Change destination MAC to Backend Server MAC
3. Change destination IP to Backend Server IP
4. Forward packet to Backend Server Port
```

Conceptually:

```text
Client
   |
   |  Destination = 10.1.2.3
   v
OpenFlow Switch
   |
   | Rewrite destination IP
   | 10.1.2.3 -> 10.0.0.X
   |
   v
Selected Backend Server
```

---

## Server to Client Flow

The rule matches:

```text
IP Source      = Backend Server IP
IP Destination = Client IP
```

The actions are:

```text
1. Change source MAC to Load Balancer MAC
2. Change destination MAC to Client MAC
3. Change source IP to Public Service IP
4. Forward packet to Client Port
```

Conceptually:

```text
Backend Server
   |
   | Source = 10.0.0.X
   v
OpenFlow Switch
   |
   | Rewrite source IP
   | 10.0.0.X -> 10.1.2.3
   |
   v
Client
```

---

## Flow Timeout

The installed OpenFlow flow rules use:

```text
Idle Timeout = 10 seconds
```

This means that a flow rule expires after 10 seconds of inactivity.

After expiration, a new packet may reach the controller and a new load-balancing decision can be made.

---

# Project Structure

The submission repository contains:

```text
SimpleLoadBalancer-Assignment/
│
├── SimpleLoadBalancer.py
│
└── README.md
```

The POX controller expects the application file to be placed in:

```text
~/pox/ext/SimpleLoadBalancer.py
```

---

# Prerequisites

Before running the project, make sure the following are installed.

- Linux or WSL
- Python
- POX Controller
- Mininet
- Open vSwitch

The project was executed using POX and Mininet in a Linux/WSL environment.

---

# How to Run the Project

The project requires multiple terminals.

It is important that the POX controller remains running while Mininet is running.

The recommended setup uses three terminals.

---

# Terminal 1: Start the POX Controller

Open the first WSL/Linux terminal.

Go to the POX directory:

```bash
cd ~/pox
```

Start the load balancer:

```bash
PYTHONPATH="$HOME/pox/ext:$PYTHONPATH" python3 pox.py SimpleLoadBalancer --ip=10.1.2.3 --servers=10.0.0.5,10.0.0.6,10.0.0.7,10.0.0.8
```

Do not close this terminal.

The expected output includes messages similar to:

```text
Loading Simple Load Balancer module
Simple Load Balancer initialized
Service IP: 10.1.2.3
Switch connected to Simple Load Balancer
Sending ARP request for server 10.0.0.5
Sending ARP request for server 10.0.0.6
Sending ARP request for server 10.0.0.7
Sending ARP request for server 10.0.0.8
```

After Mininet connects, the controller should discover the backend servers.

Example:

```text
Discovered server 10.0.0.5 -> MAC 00:00:00:00:00:05, port 5
Discovered server 10.0.0.6 -> MAC 00:00:00:00:00:06, port 6
Discovered server 10.0.0.7 -> MAC 00:00:00:00:00:07, port 7
Discovered server 10.0.0.8 -> MAC 00:00:00:00:00:08, port 8
```

---

# Terminal 2: Start Mininet

Open a second WSL/Linux terminal.

First clean any previous Mininet topology:

```bash
sudo mn -c
```

Then start the required topology:

```bash
sudo mn --topo single,8 --controller remote --mac --switch ovsk
```

The expected topology contains:

```text
h1 h2 h3 h4 h5 h6 h7 h8
```

and:

```text
s1
```

You should eventually reach:

```text
mininet>
```

Keep the POX controller running in Terminal 1.

---

# Terminal 3: Verify OpenFlow Rules

A third terminal can be used to inspect the flow rules installed in Open vSwitch.

Open another WSL/Linux terminal.

Run:

```bash
cd ~
```

Then:

```bash
sudo ovs-ofctl -O OpenFlow10 dump-flows s1
```

After client traffic is sent, the output should show installed rules.

For example:

```text
ip,nw_src=10.0.0.1,nw_dst=10.1.2.3
```

The rule should contain actions that modify:

- Source MAC address
- Destination MAC address
- Destination IP address
- Output port

A reverse rule should also be present for:

```text
Backend Server -> Client
```

---

# Testing

All testing commands below are executed inside the Mininet CLI in Terminal 2.

---

## Test Client h1

```bash
h1 ping -c 3 10.1.2.3
```

The first packet may be lost because ARP resolution and initial flow installation occur before normal forwarding begins.

Subsequent packets should receive replies.

Example:

```text
64 bytes from 10.1.2.3: icmp_seq=2
64 bytes from 10.1.2.3: icmp_seq=3
```

---

## Test Client h2

```bash
h2 ping -c 3 10.1.2.3
```

---

## Test Client h3

```bash
h3 ping -c 3 10.1.2.3
```

---

## Test Client h4

```bash
h4 ping -c 3 10.1.2.3
```

---

# Expected Controller Logs

While the clients send traffic, Terminal 1 should display messages similar to:

```text
Client 10.0.0.1 requested service IP 10.1.2.3
Sent proxied ARP reply
New client request: 10.0.0.1 -> service 10.1.2.3
Load balancer selected server 10.0.0.8 for client 10.0.0.1
Installed CLIENT -> SERVER flow
Installed SERVER -> CLIENT flow
```

Different clients may be assigned to different backend servers.

For example:

```text
Client 10.0.0.1 -> Server 10.0.0.8
Client 10.0.0.2 -> Server 10.0.0.7
Client 10.0.0.3 -> Server 10.0.0.7
Client 10.0.0.4 -> Server 10.0.0.6
```

Because the selection is random, these assignments can change between executions.

---

# Important Data Structures

The load balancer maintains three important mappings.

---

## `server_mapping`

Stores backend server information.

```text
Server IP
    |
    +-- MAC Address
    |
    +-- Switch Port
```

Example:

```text
10.0.0.5
{
    MAC:  00:00:00:00:00:05
    Port: 5
}
```

---

## `client_mapping`

Stores client information.

```text
Client IP
    |
    +-- MAC Address
    |
    +-- Switch Port
```

Example:

```text
10.0.0.1
{
    MAC:  00:00:00:00:00:01
    Port: 1
}
```

---

## `lb_mapping`

Stores the load-balancing decision.

```text
Client IP -> Selected Server IP
```

Example:

```text
10.0.0.1 -> 10.0.0.8
```

---

# Main Functions

## `__init__()`

Initializes:

- Service IP
- Backend server IPs
- Server mapping
- Client mapping
- Load balancing mapping
- OpenFlow listeners

---

## `_handle_ConnectionUp()`

Handles a new switch connection.

It:

- Stores the switch connection
- Initializes the load balancer MAC
- Sends ARP requests to discover backend servers

---

## `update_lb_mapping()`

Selects a backend server randomly and stores the mapping between a client and the selected server.

---

## `send_proxied_arp_reply()`

Creates and sends an ARP reply using the fake load balancer MAC address.

---

## `send_proxied_arp_request()`

Creates and floods ARP requests to discover backend server MAC addresses.

---

## `install_flow_rule_client_to_server()`

Installs a flow rule that:

- Matches client traffic to the service IP
- Rewrites the destination IP to the selected backend server
- Rewrites Ethernet MAC addresses
- Forwards the packet to the backend server

---

## `install_flow_rule_server_to_client()`

Installs a reverse flow rule that:

- Matches backend server traffic to a client
- Rewrites the source IP to the public service IP
- Rewrites Ethernet MAC addresses
- Forwards the packet to the client

---

## `_handle_PacketIn()`

Processes packets received by the controller.

It handles:

- ARP requests
- ARP replies
- Client-to-service IP traffic
- Server-to-client IP traffic

---

## `launch()`

Receives the command-line arguments:

```text
ip
servers
```

It converts the addresses to POX `IPAddr` objects and starts the load balancer.

---

# Example Complete Execution Sequence

The complete workflow is:

### Step 1

Start the POX controller in Terminal 1.

```bash
cd ~/pox
PYTHONPATH="$HOME/pox/ext:$PYTHONPATH" python3 pox.py SimpleLoadBalancer --ip=10.1.2.3 --servers=10.0.0.5,10.0.0.6,10.0.0.7,10.0.0.8
```

### Step 2

Open Terminal 2 and start Mininet.

```bash
cd ~
sudo mn -c
sudo mn --topo single,8 --controller remote --mac --switch ovsk
```

### Step 3

Wait for POX to discover all four backend servers.

### Step 4

Inside Mininet, test the first client.

```bash
h1 ping -c 3 10.1.2.3
```

### Step 5

Observe the POX controller logs and identify the selected backend server.

### Step 6

Repeat for other clients.

```bash
h2 ping -c 3 10.1.2.3
h3 ping -c 3 10.1.2.3
h4 ping -c 3 10.1.2.3
```

### Step 7

Open Terminal 3 and verify the installed OpenFlow rules.

```bash
sudo ovs-ofctl -O OpenFlow10 dump-flows s1
```

---

# Expected Behaviour

The expected behaviour of the project is:

1. The switch connects to the POX controller.
2. The controller discovers all backend servers using ARP.
3. A client requests the public service IP.
4. The controller responds with the fake load balancer MAC address.
5. The client sends an IP packet to the service IP.
6. The controller selects a backend server.
7. A Client -> Server flow rule is installed.
8. A Server -> Client flow rule is installed.
9. The packet is forwarded to the selected backend server.
10. The response is rewritten to appear as if it came from the public service IP.
11. The client receives the response from `10.1.2.3`.

---

# Conclusion

This project demonstrates the implementation of a simple SDN-based load balancer using POX, OpenFlow, Mininet, and Open vSwitch.

The implementation uses a centralized SDN controller to dynamically control how packets are forwarded through the network.

The load balancer provides a single public service IP while transparently distributing client traffic among multiple backend servers.

The project demonstrates the following concepts:

- Software Defined Networking
- Control plane and data plane separation
- OpenFlow
- ARP proxying
- Server discovery
- Random load balancing
- Dynamic flow installation
- IP address rewriting
- MAC address rewriting
- Bidirectional traffic forwarding

Clients communicate only with the public service IP:

```text
10.1.2.3
```

while the controller transparently selects and forwards traffic to one of the backend servers.

This demonstrates how network services such as load balancing can be implemented using programmable SDN controllers.