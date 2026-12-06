# Experiments and hands-on demo

## Terminal map

1. Ubuntu controller terminal: ONOS service (leave running).
2. Ubuntu ONOS CLI: application status and activation.
3. Mininet CLI: commands at `mininet>`.
4. Separate Mininet SSH shell: Linux, OVS, tc, REST scripts.
5. Windows PowerShell: SCP/backup only.

## Port map (recorded topology)

| Link | Interfaces |
|---|---|
| S1–S2 | s1-eth1 / s2-eth1 |
| S2–S3 | s2-eth2 / s3-eth1 |
| S3–S4 | s3-eth2 / s4-eth1 |
| S4–S1 | s4-eth2 / s1-eth2 |
| S1–S5 | s1-eth3 / s5-eth1 |
| S2–S6 | s2-eth3 / s6-eth1 |
| S3–S7 | s3-eth3 / s7-eth1 |
| S4–S8 | s4-eth3 / s8-eth1 |
| S5–H9 | s5-eth2 / h9-eth0 |
| S6–H1/H2 | s6-eth2 / s6-eth3 |
| S7–H3/H4 | s7-eth2 / s7-eth3 |
| S8–H5/H6 | s8-eth2 / s8-eth3 |

Client IPs 192.168.1.1–6/24, server 192.168.1.9/24. DPID is the switch number padded to 16 hexadecimal digits. Verify OpenFlow ports with `sudo ovs-ofctl -O OpenFlow13 show s2` etc. before testing; scripts assume this exact topology.

## Preliminary QoS demonstration (built-in fwd active)

Terminal 3, after topology and QoS setup:

```python
px exec(open('test_multiple_clients.py').read(), {'net': net, 'protocol': 'udp', 'count': 3})
```

Use protocol `tcp` or `udp`, count 1, 3 or 6. These tests are distinct from controlled H1–H9 comparison. Terminal 4: `sudo tc -s class show dev s5-eth2` and `sudo ovs-ofctl -O OpenFlow13 dump-flows s5 | grep set_queue`.

## Controlled experiments

Terminal 3, set static ARP:

```python
px net.get('h1').setARP(net.get('h9').IP(), net.get('h9').MAC())
px net.get('h9').setARP(net.get('h1').IP(), net.get('h1').MAC())
```

Terminal 4: install primary path (use `bash reset_primary.sh` between every trial, including the first if old custom routes exist). Equivalent original sequence: `python3 module_routing_onos.py clear`, verify priorities 45000/45001 absent on S1–S6, then `python3 module_routing_onos.py primary`. Do not delete QoS flows. The new reset helper has not been run against the VM yet.

Terminal 2: `app deactivate org.onosproject.fwd`. Terminal 3: `links` and `h1 ping -c 10 -i 0.2 192.168.1.9` (zero loss). Do not use pingall while forwarding is disabled. Terminal 4: verify QoS and `sudo tc class show dev s2-eth1` / `sudo tc qdisc show dev s2-eth1`. Expect 100 Mbps and no NetEm; all backbone links ACTIVE in ONOS.

Terminal 3, run one command at a time; reset the primary route before EACH run:

```python
px exec(open('test_rerouting_comparison.py').read(), {'net': net, 'mode': 'reactive'})
px exec(open('test_rerouting_comparison.py').read(), {'net': net, 'mode': 'preventive'})
px exec(open('test_qos_comparison.py').read(), {'net': net, 'mode': 'reactive', 'traffic': 'udp'})
px exec(open('test_qos_comparison.py').read(), {'net': net, 'mode': 'preventive', 'traffic': 'udp'})
px exec(open('test_qos_comparison.py').read(), {'net': net, 'mode': 'reactive', 'traffic': 'tcp'})
px exec(open('test_qos_comparison.py').read(), {'net': net, 'mode': 'preventive', 'traffic': 'tcp'})
```

Three valid runs per mode per traffic scenario. Original ordering within each scenario: R1, P1, P2, R2, R3, P3 (excluding initialization-only attempts). Each run has its own timestamp folder under `results/rerouting/`. Check `events.txt` for successful observation and link restoration, `ping.txt` final statistics, `metrics.csv`, captures and iperf reports where applicable. Verify each run starts from primary route; do not run concurrent experiments. Time values derive from Mininet VM; use relative times for comparisons.

Optional independent demonstrations: reset then `px exec(open('module_preventive_rerouting.py').read(), {'net': net})` for delay-only; reset then `px exec(open('test_preventive_congestion.py').read(), {'net': net})` for 10 Mbps bottleneck with 10M UDP. The latter isolates utilization as trigger. Neither is part of the 18 controlled trials. Keep both links active in these demonstrations.

## Demo flow (two presenters)

Operator starts controller and Mininet, shows topology, initial connectivity and QoS rules; presenter explains the two triggers and fixed paths. Operator runs reactive ICMP comparison, then reset and preventive ICMP comparison. Presenter highlights delay at 10 s, failure at 45 s, earlier alternative traffic in preventive, and packet loss difference. Use saved results for additional TCP/UDP comparisons. Show `events.txt`, `ping.txt`, and `alternative_path.txt` as evidence. Do not claim the controller predicts a failure or that all traffic is automatically rerouted (scope is H1–H9).

## Finish / recover the lab

After a completed experiment, the primary link is restored but traffic remains on the alternative path. Check `links`, `sudo tc qdisc show dev s2-eth1`, and class capacity 100 Mbps. If a run stops abnormally, inspect before modifying; only remove experiment-owned NetEm handle 10: under 5:1 if present; restore S1–S2 using `link s1 s2 up` in Mininet if down. Restore the HTB rate to 100 Mbps if still reduced. Do not flush every flow or QoS queue. Between trials clear and reinstall primary rules. To return to general connectivity after all experiments, activate `org.onosproject.fwd` in ONOS CLI, clear `reroute.lab` custom flows, then check `pingall`. If connectivity is not restored, inspect ONOS device/link status and do not repeatedly reinstall QoS. Archive raw results before cleanup.
