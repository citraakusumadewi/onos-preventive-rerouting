# Installation and setup

This guide reconstructs the original two-VM lab. Fresh installation is not yet independently verified; use the recorded versions for reproduction. Do not reinstall the already-working VMs merely to publish the repository.

## 1. VM network

Use VirtualBox with NAT for Internet access and the same host-only network on both VMs. Example lab subnet: 192.168.56.0/24. Controller 192.168.56.10, Mininet 192.168.56.20. Verify interface names with `ip -br addr`; do not blindly apply the example interface names. Configure persistent addresses through the OS network configuration. In the original lab, Ubuntu `enp0s8` and Mininet `eth0` were the host-only interfaces. Verify connectivity between the VMs; OpenFlow TCP 6653, REST TCP 8181, ONOS CLI TCP 8101 (local controller access).

## 2. Controller VM (Terminal 1)

For a **fresh** Ubuntu controller VM, install Java 11 and required utilities, download the pinned ONOS release, and unpack it:

```bash
sudo apt update
sudo apt install openjdk-11-jdk wget curl openssh-client
cd /opt
sudo wget https://repo1.maven.org/maven2/org/onosproject/onos-releases/2.7.0/onos-2.7.0.tar.gz
sudo tar -xzf onos-2.7.0.tar.gz
sudo ln -s /opt/onos-2.7.0 /opt/onos
export JAVA_HOME=/usr/lib/jvm/java-11-openjdk-amd64
sudo -E /opt/onos/bin/onos-service start
```

Do not create the symlink over an existing installation. Keep the foreground process running. Check `ss -lnt` for 8101, 8181 and 6653 after application activation. Reference: [ONOS single-machine installation](https://wiki.onosproject.org/display/ONOS/Installing%2Bon%2Ba%2Bsingle%2Bmachine).

The original lab encountered a legacy Karaf ZIP extra-field validation issue on updated Java 11. Only if the same exact error occurs, stop ONOS, back up the Karaf data directory before moving it, and consider the original lab workaround (`JAVA_OPTS` and `JAVA_TOOL_OPTIONS` set to `-Djdk.util.zip.disableZip64ExtraFieldValidation=true` with `sudo -E`). This relaxes validation; use only in the isolated lab with trusted artifacts. Do not clear Karaf data on a working instance.

## 3. ONOS CLI (Terminal 2)

```bash
ssh -o HostKeyAlgorithms=+ssh-rsa -p 8101 onos@localhost
```

Use your lab credentials. Legacy RSA compatibility is for this isolated instance only. Inside ONOS CLI:

```text
app activate org.onosproject.openflow
app activate org.onosproject.fwd
app activate org.onosproject.gui2
```

GUI: `http://192.168.56.10:8181/onos/ui/`. Do not expose to the public Internet.

## 4. Mininet VM (Terminals 3 and 4)

Install tools on a fresh lab only. Pin/verify actual versions if reproducing the recorded setup.

```bash
sudo apt update
sudo apt install mininet openvswitch-switch iperf tcpdump iproute2 curl python3 openssh-server netcat-openbsd
iperf -v
ovs-vsctl --version
python3 --version
nc -vz 192.168.56.10 6653
nc -vz 192.168.56.10 8181
```

Use iperf **2**, not iperf3. Put this repository in `~/TubesSDN` (or another folder). Start Mininet from that folder and do not change its working directory during experiments. Optional `SDN_PROJECT_DIR` and `ONOS_BASE_URL` environment variables must be set consistently in both the shell and root Mininet environment if using non-default paths/addresses. Default project directory is the current working directory; default REST URL is `http://192.168.56.10:8181/onos/v1`, user `onos`. Passwords are prompted, not stored in files; Python imports cache authentication for the life of the Mininet CLI process.

Terminal 3:

```bash
cd ~/TubesSDN
sudo mn --custom tubessdn_topo.py --topo mytree --controller=remote,ip=192.168.56.10,port=6653 --link=tc --switch=ovs,protocols=OpenFlow13 --wait
```

In `mininet>` run `links`, `net`, `pingall`. GUI should show 8 devices, 7 hosts, and 16 directed inter-switch links after discovery. Confirm STP is not blocking candidate ports (explicit controlled routes do not require STP). Do not introduce uncontrolled flooding on the ring. Check interface/port mapping against `docs/EXPERIMENTS.md`.

Terminal 4 (a separate SSH shell in the same directory):

```bash
cd ~/TubesSDN
bash master_setup.sh
sudo ovs-vsctl list QoS
sudo ovs-ofctl -O OpenFlow13 dump-flows s5 | grep set_queue
sudo tc -s class show dev s5-eth2
```

Expect queue actions 1, 2, 3. The setup script is for fresh QoS only; it stops if the port already has QoS. If OVS setup succeeded but the REST step failed, rerun only `bash module_qos_onos.sh` after correcting the issue. Check that S2-eth1 retains HTB root 5: and class 5:1 with 100 Mbps; the experiments assume those exact handles. Never replace its root qdisc just to resolve a mismatch.

Continue with [EXPERIMENTS.md](EXPERIMENTS.md).
