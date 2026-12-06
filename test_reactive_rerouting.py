import os

import time
import signal
import re
import subprocess
from pathlib import Path
from datetime import datetime

timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

folder = Path(os.environ.get("SDN_PROJECT_DIR", str(Path.cwd()))).resolve() / "results" / "rerouting" / f"reactive_{timestamp}"

folder.mkdir(parents=True, exist_ok=False)

h1 = net.get("h1")
server_ip = "192.168.1.9"

processes = []
logs = []
link_changed = False
down_time = None

events = open(folder / "events.txt", "w")


def event(message):
    now = time.time()
    text = f"{now:.6f} | {message}"
    print(text)
    events.write(text + "\n")
    events.flush()
    return now


def start_capture(interface, filename):
    log = open(folder / filename, "w")
    logs.append(log)

    process = subprocess.Popen(
        [
            "tcpdump", "-nn", "-l", "-tt",
            "-i", interface,
            "icmp and host 192.168.1.1 "
            "and host 192.168.1.9"
        ],
        stdout=log,
        stderr=subprocess.STDOUT
    )

    processes.append(process)
    return process


try:
    print("=== REACTIVE REROUTING TEST ===")

    event("TEST_INITIALIZED")

    # Warm up connectivity
    print(h1.cmd(f"ping -c 5 -i 0.2 {server_ip}"))

    # Capture primary and alternative paths
    primary = start_capture(
        "s2-eth1", "primary_path.txt"
    )

    alternative = start_capture(
        "s2-eth2", "alternative_path.txt"
    )

    time.sleep(1)

    if primary.poll() is not None:
        raise RuntimeError("Primary capture failed")

    if alternative.poll() is not None:
        raise RuntimeError("Alternative capture failed")

    # Start continuous timestamped ping
    ping_log = open(folder / "ping.txt", "w")
    logs.append(ping_log)

    event("PING_STARTED")

    ping = h1.popen(
        [
            "ping", "-n", "-D", "-O",
            "-i", "0.2", "-w", "30",
            server_ip
        ],
        stdout=ping_log,
        stderr=subprocess.STDOUT
    )

    processes.append(ping)

    # Normal network condition
    time.sleep(5)

    # Verify the primary path before failure
    captured = (folder / "primary_path.txt").read_text()

    if ("ICMP echo request" not in captured or
            "ICMP echo reply" not in captured):
        raise RuntimeError(
            "Primary path not verified. Test aborted."
        )

    event("PRIMARY_PATH_VERIFIED")

    # Trigger link failure
    event("LINK_DOWN_REQUESTED")

    link_changed = True
    net.configLinkStatus("s1", "s2", "down")

    down_time = event("LINK_DOWN_COMPLETED")

    # Observe recovery while the link remains down
    ping.wait(timeout=40)

    event("PING_FINISHED")

finally:
    # Stop capture and monitoring processes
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

    # Restore the original topology
    if link_changed:
        net.configLinkStatus("s1", "s2", "up")
        event("LINK_RESTORED")

    events.close()


# Generate preliminary recovery summary
if down_time is not None:
    text = (folder / "ping.txt").read_text()

    replies = []

    for line in text.splitlines():
        match = re.search(
            r"\[(\d+\.\d+)\].*bytes from.*icmp_seq=(\d+)",
            line
        )

        if match:
            replies.append(
                (float(match.group(1)), int(match.group(2)))
            )

    after_failure = [
        (t, seq) for t, seq in replies
        if t >= down_time
    ]

    summary = []

    if after_failure:
        first_time, first_seq = after_failure[0]
        elapsed = (first_time - down_time) * 1000

        summary.append(
            f"First reply after link down: {elapsed:.3f} ms"
        )

        summary.append(
            f"First successful sequence: {first_seq}"
        )
    else:
        summary.append(
            "No recovery observed during test"
        )

    for line in text.splitlines():
        if "packets transmitted" in line or "rtt min" in line:
            summary.append(line)

    result = "\n".join(summary)

    (folder / "summary.txt").write_text(result + "\n")

    print("\n=== TEST SUMMARY ===")
    print(result)

print(f"\nResults saved in: {folder}")
