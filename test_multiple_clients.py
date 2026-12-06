import os

import time
import subprocess
from pathlib import Path
from datetime import datetime

duration = 30
server_ip = "192.168.1.9"
base_port = 6100 if protocol == "tcp" else 6200

timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
folder = Path(os.environ.get("SDN_PROJECT_DIR", str(Path.cwd()))).resolve() / "results" / protocol / f"{count}clients_{timestamp}"

folder.mkdir(parents=True, exist_ok=False)

server = net.get("h9")
hosts = [net.get(f"h{i}") for i in range(1, count + 1)]

servers = []
clients = []
logs = []

try:
    print(f"Testing {protocol.upper()} with {count} clients")
    print(f"Results folder: {folder}")

    # Warm up connectivity
    for host in hosts:
        host.cmd(f"ping -c 3 -i 0.2 {server_ip}")

    # Start independent server processes
    for i, host in enumerate(hosts, 1):
        port = base_port + i
        log = open(folder / f"server_{host.name}.txt", "w")
        logs.append(log)

        cmd = ["iperf", "-s", "-p", str(port), "-i", "1"]

        if protocol == "udp":
            cmd += ["-u"]

        servers.append(server.popen(
            cmd, stdout=log, stderr=subprocess.STDOUT
        ))

    time.sleep(2)

    if any(p.poll() is not None for p in servers):
        raise RuntimeError("A server failed to start")

    # Start all clients concurrently
    start = time.monotonic()

    for i, host in enumerate(hosts, 1):
        port = base_port + i
        log = open(folder / f"client_{host.name}.txt", "w")
        logs.append(log)

        cmd = [
            "iperf", "-c", server_ip,
            "-p", str(port),
            "-t", str(duration),
            "-i", "1"
        ]

        if protocol == "udp":
            cmd += ["-u", "-b", "10M"]

        clients.append(host.popen(
            cmd, stdout=log, stderr=subprocess.STDOUT
        ))

        print(f"{host.name} started at "
              f"{time.monotonic() - start:.3f}s")

    # Wait for all clients
    for i, process in enumerate(clients, 1):
        status = process.wait(timeout=45)
        print(f"h{i} exit status: {status}")

    time.sleep(2)

    print("Test completed.")
    print(f"Results saved in: {folder}")

finally:
    for process in clients + servers:
        if process.poll() is None:
            process.terminate()

    for process in clients + servers:
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()

    for log in logs:
        log.close()
