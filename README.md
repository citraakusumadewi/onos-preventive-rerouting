# QoS Evaluation of Preventive and Reactive Rerouting in an ONOS-Based SDN

Telecommunications Engineering — Software-Defined Networking final project, Telkom University.

This laboratory compares failure-triggered reactive rerouting and threshold-based preventive rerouting. Both use the same custom ONOS REST flow installation mechanism, topology, and QoS configuration. Preventive mode can move H1–H9 traffic while the primary link remains active. It is not a predictive failure model or a native Java ONOS application.

## Architecture

```mermaid
flowchart TD
    M[Python monitoring and decision engine] <-->|REST API| O[ONOS 2.7.0]
    O -->|OpenFlow 1.3| N[Mininet / Open vSwitch]
    N -->|ICMP and iperf measurements| M
    M --> L[CSV and text logs]
```

The eight-switch ring–tree topology has six clients and one server. All links have nominal capacity 100 Mbps. The four access switches each have one uplink. Primary path: H1–S6–S2–S1–S5–H9 (3 inter-switch hops). Alternative: H1–S6–S2–S3–S4–S1–S5–H9 (5 inter-switch hops).

```mermaid
flowchart LR
    H1 & H2 --- S6 --- S2 --- S1 --- S5 --- H9
    S2 --- S3 --- S4 --- S1
    S3 --- S7 --- H3 & H4
    S4 --- S8 --- H5 & H6
```

## Experimental design

- Primary impairment: 25 ms additional delay on S2-eth1 at t=10 s, then link S1–S2 down at t=45 s. Observation nominally 70 s.
- Reactive: reroute after ONOS reports primary link unavailable. Preventive: RTT ≥ 10.097 ms OR primary utilization ≥ 80%, sustained for three fresh samples, with primary still active and alternative active and below 80% utilization; failure fallback remains available.
- ONOS statistics were observed to update approximately every 5 s, despite polling around 1 s. Primary and alternative are fixed candidates; hop count describes the preference for the shorter primary route, not a dynamic shortest-path computation.
- QoS at S5 server-facing egress: TCP queue 1 (20–40 Mbps), UDP queue 2 (10–20 Mbps), ICMP queue 3 (1–5 Mbps), default queue 0 (up to 100 Mbps). These are configured class min/max rates, shared among flows; not measured guarantees.
- Comparative runs isolate H1–H9 with static ARP and disable built-in `org.onosproject.fwd`. The earlier built-in reactive baseline and 1/3/6-client tests are preliminary experiments, not part of the 18 controlled trials.
- Three trials per method for ICMP-only, UDP+ICMP, and TCP+ICMP. iperf2 application traffic nominally lasts 65 s; UDP target `10M`, TCP unpaced. QoS stays active in both modes.

## Results

| Metric (trial mean) | Reactive | Preventive |
|---|---:|---:|
| RTT, ICMP-only (ms) | 14.077 | 7.186 |
| RTT, UDP scenario (ms) | 14.415 | 7.562 |
| RTT, TCP scenario (ms) | 14.695 | 8.529 |
| UDP receiver throughput (Mbps) | 9.627 | 10.500 |
| TCP receiver throughput (Mbps) | 31.467 | 35.600 |
| UDP datagram loss (%) | 8.200 | 0.000 |
| ICMP packets lost, 9 runs per method | 233 | 0 |

![RTT results](data/analysis/figures/01_rtt.png)
![Receiver throughput](data/analysis/figures/03_throughput.png)

These are descriptive results from the recorded laboratory, not universal guarantees. The synthetic degradation precedes the scheduled failure; the algorithm does not predict failures. Direct TCP packet loss and end-to-end TCP recovery are not measured. UDP final reported jitter and mean interval jitter are distinct. Alternative RTT is observed after switching; there is no independent alternative RTT probe. No QoS-off comparison was performed. Three initialization-only attempts are excluded, retained in raw data.

## Reproduction

1. [Installation and network setup](docs/SETUP.md)
2. [Experiment and hands-on commands](docs/EXPERIMENTS.md)
3. [Data and source provenance](docs/PROVENANCE.md)

The root scripts contain small portability changes only (environment-configurable REST URL/user and project folder). The exact measured source is preserved in `reproduction/original_source/`. New runs write to ignored `results/`; historical records are in `data/raw/results/`, with the processed dataset and figures in `data/analysis/`.

Tested original laboratory: ONOS 2.7.0, Java 11, Ubuntu 22.04.5 controller VM, Mininet VM with Python 3.8.5, OVS 2.13.1, iperf 2.0.13. Root package and reset helper passed offline syntax checks; fresh deployment has not yet been validated. Use an isolated lab only. Do not expose legacy ONOS REST/SSH/OpenFlow ports to the Internet or reuse lab credentials in production.
