import os

import json
import time
import csv
import base64
import getpass

from pathlib import Path
from datetime import datetime
from urllib.request import Request, urlopen


# ==========================================
# CONFIGURATION
# ==========================================

BASE = os.environ.get("ONOS_BASE_URL", "http://192.168.56.10:8181/onos/v1").rstrip("/")

LINKS = {
    "S2-S1": ((2, 1), (1, 1)),
    "S2-S3": ((2, 2), (3, 1)),
    "S3-S4": ((3, 2), (4, 1)),
    "S4-S1": ((4, 2), (1, 2))
}

CAPACITY = {
    "S2-S1": 100_000_000,
    "S2-S3": 100_000_000,
    "S3-S4": 100_000_000,
    "S4-S1": 100_000_000
}

POLL_INTERVAL = 1
MONITOR_DURATION = 30


# ==========================================
# NETWORK MONITOR
# ==========================================

class NetworkMonitor:

    def __init__(self, password):

        self.auth = base64.b64encode(
            (os.environ.get("ONOS_USER", "onos") + ":" + password).encode()
        ).decode()

        self.previous = None

    def api(self, path):

        request = Request(
            BASE + path,
            headers={
                "Authorization": "Basic " + self.auth,
                "Accept": "application/json"
            }
        )

        with urlopen(request, timeout=10) as response:
            return json.loads(response.read())

    def collect(self):

        snapshot = {}

        for sw in [1, 2, 3, 4]:

            device = f"of:{sw:016x}"

            data = self.api(
                "/statistics/ports/" + device
            )

            for item in data["statistics"]:
                for port in item["ports"]:

                    key = (sw, int(port["port"]))

                    snapshot[key] = {
                        "bytes": int(port["bytesSent"]),
                        "duration": int(port["durationSec"])
                    }

        required = {
            endpoint
            for endpoints in LINKS.values()
            for endpoint in endpoints
        }

        if not required.issubset(snapshot):
            raise RuntimeError("Missing port statistics")

        return {
            key: snapshot[key] for key in required
        }

    def sample(self):

        current = self.collect()

        if self.previous is None:
            self.previous = current
            return None

        # Detect counter or port resets
        for key in current:

            old = self.previous[key]
            new = current[key]

            if (new["duration"] < old["duration"]
                    or new["bytes"] < old["bytes"]):

                self.previous = current

                print("Counter reset detected")
                return None

        # Ignore stale controller statistics
        if any(
            current[key]["duration"]
            <= self.previous[key]["duration"]
            for key in current
        ):
            return None

        rates = {}

        for key in current:

            old = self.previous[key]
            new = current[key]

            delta_bytes = new["bytes"] - old["bytes"]

            delta_time = (
                new["duration"] - old["duration"]
            )

            rates[key] = (
                delta_bytes * 8 / delta_time
            )

        self.previous = current

        results = {}

        for name, endpoints in LINKS.items():

            forward = rates[endpoints[0]]
            reverse = rates[endpoints[1]]

            utilization = (
                max(forward, reverse)
                / CAPACITY[name] * 100
            )

            results[name] = {
                "forward_mbps": forward / 1_000_000,
                "reverse_mbps": reverse / 1_000_000,
                "utilization": utilization
            }

        return results


# ==========================================
# MONITORING TEST
# ==========================================

def main():

    password = getpass.getpass("ONOS password: ")
    monitor = NetworkMonitor(password)

    folder = Path(os.environ.get("SDN_PROJECT_DIR", str(Path.cwd()))).resolve() / "results" / "monitoring"

    folder.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now().strftime(
        "%Y%m%d_%H%M%S"
    )

    filename = folder / f"link_stats_{timestamp}.csv"

    print("\n=== ONOS NETWORK MONITORING ===")
    print("Collecting port statistics...")
    print("Waiting for fresh ONOS samples...\n")

    start = time.monotonic()
    count = 0

    with open(filename, "w", newline="") as file:

        writer = csv.writer(file)

        writer.writerow([
            "timestamp",
            "sample",
            "link",
            "forward_mbps",
            "reverse_mbps",
            "utilization_percent"
        ])

        while time.monotonic() - start < MONITOR_DURATION:

            results = monitor.sample()

            if results is not None:

                count += 1
                now = datetime.now().isoformat()

                print(f"\n=== Sample {count} ===")

                for link, stats in results.items():

                    forward = stats["forward_mbps"]
                    reverse = stats["reverse_mbps"]
                    util = stats["utilization"]

                    print(
                        f"{link}: "
                        f"TX={forward:.4f} Mbps | "
                        f"RX-direction={reverse:.4f} Mbps | "
                        f"Utilization={util:.3f}%"
                    )

                    writer.writerow([
                        now,
                        count,
                        link,
                        round(forward, 6),
                        round(reverse, 6),
                        round(util, 6)
                    ])

                file.flush()

            time.sleep(POLL_INTERVAL)

    print("\n=== MONITORING COMPLETED ===")
    print(f"Fresh samples: {count}")
    print(f"Results saved in: {filename}")

    if count == 0:
        print("WARNING: No fresh samples received")


if __name__ == "__main__":
    main()
