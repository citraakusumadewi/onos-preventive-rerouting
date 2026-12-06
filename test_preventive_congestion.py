import os

import sys
import time
import csv
import re
import signal
import statistics
import subprocess

from pathlib import Path
from datetime import datetime

PROJECT = Path(os.environ.get("SDN_PROJECT_DIR", str(Path.cwd()))).resolve()
sys.path.insert(0, str(PROJECT))

import module_network_monitor as monitoring
import module_routing_onos as routing


# ==========================================
# CONFIGURATION
# ==========================================

BASELINE_RTT = 0.097
RTT_THRESHOLD = BASELINE_RTT + 10
UTIL_THRESHOLD = 80
REQUIRED_SAMPLES = 3

PRIMARY = "S2-S1"

ALTERNATIVE = [
    "S2-S3",
    "S3-S4",
    "S4-S1"
]

HOPS = {
    "primary": 3,
    "alternative": 5
}

TEST_DELAY = "25ms"
MAX_DURATION = 120


# ==========================================
# INITIALIZATION
# ==========================================

timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

folder = (
    PROJECT / "results" / "rerouting"
    / f"preventive_congestion_{timestamp}"
)

folder.mkdir(parents=True, exist_ok=False)

h1 = net.get("h1")

monitor = monitoring.NetworkMonitor("")
monitor.auth = routing.auth

processes = []
logs = []

degraded_count = 0
sample_count = 0
post_switch_samples = 0

bottleneck = False
udp_client = None
switched = False

events = open(folder / "events.txt", "w")


# ==========================================
# EVENT LOGGER
# ==========================================

def event(message):

    text = f"{time.time():.6f} | {message}"

    print(text, flush=True)
    events.write(text + "\n")
    events.flush()


# ==========================================
# PATH AVAILABILITY
# ==========================================

def active_links():

    data = routing.api("GET", "/links")

    active = set()

    for link in data["links"]:

        if link.get("state") != "ACTIVE":
            continue

        src = link["src"]
        dst = link["dst"]

        source = (
            int(src["device"].split(":")[-1], 16),
            int(src["port"])
        )

        destination = (
            int(dst["device"].split(":")[-1], 16),
            int(dst["port"])
        )

        active.add((source, destination))

    return active


def link_available(name, active):

    a, b = monitoring.LINKS[name]

    return (
        (a, b) in active
        and (b, a) in active
    )


def alternative_available(active):

    return all(
        link_available(name, active)
        for name in ALTERNATIVE
    )


# ==========================================
# CONTINUOUS RTT MONITORING
# ==========================================

def read_rtt(since):

    values = []

    text = (folder / "ping.txt").read_text()

    pattern = (
        r"\[(\d+\.\d+)\].*?"
        r"bytes from.*?time=([\d.]+)"
    )

    for match in re.finditer(pattern, text):

        timestamp = float(match.group(1))
        rtt = float(match.group(2))

        if timestamp >= since:
            values.append(rtt)

    if not values:
        return None

    return statistics.mean(values)


# ==========================================
# TRAFFIC CAPTURE
# ==========================================

def capture(interface, filename):

    log = open(folder / filename, "w")
    logs.append(log)

    process = subprocess.Popen(
        [
            "tcpdump",
            "-nn", "-l", "-tt",
            "-i", interface,
            "icmp and host 192.168.1.1 "
            "and host 192.168.1.9"
        ],
        stdout=log,
        stderr=subprocess.STDOUT
    )

    processes.append(process)


# ==========================================
# MAIN EXPERIMENT
# ==========================================

try:

    event("TEST_INITIALIZED")

    # Verify primary routing is active
    for switch in ["s1", "s2"]:

        flows = subprocess.check_output(
            [
                "ovs-ofctl", "-O", "OpenFlow13",
                "dump-flows", switch
            ],
            text=True
        )

        if "priority=45001" in flows:
            raise RuntimeError(
                "Alternative route already active"
            )

        if "priority=45000" not in flows:
            raise RuntimeError(
                "Primary routing rules missing"
            )

    # Check that no previous NetEm remains
    qdisc = subprocess.check_output(
        ["tc", "qdisc", "show", "dev", "s2-eth1"],
        text=True
    )

    if "netem" in qdisc:
        raise RuntimeError(
            "Existing NetEm configuration detected"
        )

    active = active_links()

    if not link_available(PRIMARY, active):
        raise RuntimeError("Primary link unavailable")

    if not alternative_available(active):
        raise RuntimeError("Alternative path unavailable")

    print(h1.cmd(
        "ping -c 5 -i 0.2 192.168.1.9"
    ))

    capture("s2-eth1", "primary_path.txt")
    capture("s2-eth2", "alternative_path.txt")

    time.sleep(1)

    if any(p.poll() is not None for p in processes):
        raise RuntimeError("Packet capture failed")

    ping_log = open(folder / "ping.txt", "w")
    logs.append(ping_log)

    ping = h1.popen(
        [
            "stdbuf", "-oL",
            "ping", "-n", "-D", "-O",
            "-i", "0.2", "192.168.1.9"
        ],
        stdout=ping_log,
        stderr=subprocess.STDOUT
    )

    processes.append(ping)

    event("MONITORING_STARTED")

    start = time.monotonic()
    last_sample = time.time()

    with open(
        folder / "metrics.csv",
        "w", newline=""
    ) as file:

        writer = csv.writer(file)

        writer.writerow([
            "timestamp",
            "sample",
            "rtt_ms",
            "primary_util_percent",
            "alternative_util_percent",
            "degraded_count",
            "active_path",
            "decision"
        ])

        while time.monotonic() - start < MAX_DURATION:

            if ping.poll() is not None:
                raise RuntimeError("RTT probe stopped")

            result = monitor.sample()

            if result is None:
                time.sleep(1)
                continue

            now = time.time()
            sample_count += 1

            rtt = read_rtt(last_sample)
            last_sample = now

            primary_util = result[PRIMARY]["utilization"]

            if bottleneck:
                primary_util = max(
                    result[PRIMARY]["forward_mbps"] * 10,
                    result[PRIMARY]["reverse_mbps"]
                )

            alternative_util = max(
                result[name]["utilization"]
                for name in ALTERNATIVE
            )

            active_path = (
                "alternative" if switched
                else "primary"
            )

            decision = "MONITOR"

            if not switched:

                degraded = (
                    bottleneck
                    and primary_util >= UTIL_THRESHOLD
                )

                if degraded:
                    degraded_count += 1
                else:
                    degraded_count = 0

                if degraded_count >= REQUIRED_SAMPLES:

                    active = active_links()

                    primary_up = link_available(
                        PRIMARY, active
                    )

                    alternative_ok = (
                        alternative_available(active)
                        and alternative_util < UTIL_THRESHOLD
                    )

                    if primary_up and alternative_ok:
                        decision = "REROUTE"
                    else:
                        decision = "ALTERNATIVE_NOT_ELIGIBLE"

                else:
                    decision = "MAINTAIN_PRIMARY"

            else:
                post_switch_samples += 1
                decision = "OBSERVE_ALTERNATIVE"

            rtt_text = (
                f"{rtt:.3f}"
                if rtt is not None else "N/A"
            )

            print(
                f"Sample {sample_count} | "
                f"RTT={rtt_text} ms | "
                f"Primary={primary_util:.3f}% | "
                f"Alternative={alternative_util:.3f}% | "
                f"Count={degraded_count} | "
                f"{decision}",
                flush=True
            )

            writer.writerow([
                now,
                sample_count,
                rtt,
                primary_util,
                alternative_util,
                degraded_count,
                active_path,
                decision
            ])

            file.flush()

            # Automatic routing decision
            if decision == "REROUTE":

                event("THRESHOLD_CONFIRMED")
                event("PRIMARY_LINK_STILL_UP")
                event("REROUTE_REQUESTED")

                routing.alternative()

                switched = True

                event("ALTERNATIVE_FLOW_RULES_ADDED")

                # Exclude the transition window
                # from the next RTT measurement
                last_sample = time.time()

            # Inject congestion after two samples
            if sample_count == 2 and not bottleneck:

                subprocess.check_call([
                    "tc", "class", "change",
                    "dev", "s2-eth1",
                    "parent", "5:",
                    "classid", "5:1", "htb",
                    "rate", "10mbit",
                    "ceil", "10mbit"
                ])

                bottleneck = True
                event("BOTTLENECK_10MBPS_APPLIED")

                server_log = open(
                    folder / "udp_server.txt", "w"
                )
                logs.append(server_log)

                server = net.get("h9").popen(
                    ["iperf", "-s", "-u",
                     "-p", "6301", "-i", "1"],
                    stdout=server_log,
                    stderr=subprocess.STDOUT
                )

                processes.append(server)
                time.sleep(1)

                if server.poll() is not None:
                    raise RuntimeError(
                        "UDP server failed to start"
                    )

                client_log = open(
                    folder / "udp_client.txt", "w"
                )
                logs.append(client_log)

                udp_client = h1.popen(
                    ["iperf", "-c", "192.168.1.9",
                     "-u", "-b", "10M",
                     "-p", "6301", "-t", "60",
                     "-i", "1"],
                    stdout=client_log,
                    stderr=subprocess.STDOUT
                )

                processes.append(udp_client)
                event("UDP_TRAFFIC_STARTED")

            # Observe three samples after rerouting
            if (switched
                    and post_switch_samples >= 3
                    and udp_client is not None
                    and udp_client.poll() is not None):

                event("POST_REROUTE_OBSERVATION_COMPLETED")
                break

            time.sleep(1)

    if switched:
        event("AUTOMATIC_REROUTING_EXECUTED")
    else:
        event("NO_REROUTING_OBSERVED")


# ==========================================
# CLEANUP
# ==========================================

finally:

    for process in processes:

        if process.poll() is None:
            process.send_signal(signal.SIGINT)

    for process in processes:

        try:
            process.wait(timeout=3)

        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()

    for log in logs:
        log.close()

    if bottleneck:

        status = subprocess.call([
            "tc", "class", "change",
            "dev", "s2-eth1",
            "parent", "5:",
            "classid", "5:1", "htb",
            "rate", "100mbit",
            "ceil", "100mbit",
            "burst", "15337b",
            "cburst", "1600b"
        ])

        if status == 0:
            event("LINK_CAPACITY_RESTORED")
        else:
            event("WARNING_CAPACITY_RESTORE_FAILED")

    event("TEST_FINISHED")

    events.close()

    print(f"\nResults saved in: {folder}")
