import os

import sys
import json
import time
import base64
import getpass

from urllib.request import Request, urlopen
from urllib.error import HTTPError


# ==========================================
# ONOS CONFIGURATION
# ==========================================

BASE = os.environ.get("ONOS_BASE_URL", "http://192.168.56.10:8181/onos/v1").rstrip("/")
APP = "reroute.lab"

H1 = "192.168.1.1/32"
H9 = "192.168.1.9/32"

password = getpass.getpass("ONOS password: ")

auth = base64.b64encode(
    (os.environ.get("ONOS_USER", "onos") + ":" + password).encode()
).decode()


# ==========================================
# ONOS REST API
# ==========================================

def api(method, path, data=None):

    body = None

    headers = {
        "Authorization": "Basic " + auth,
        "Accept": "application/json"
    }

    if data is not None:
        body = json.dumps(data).encode()
        headers["Content-Type"] = "application/json"

    req = Request(
        BASE + path,
        data=body,
        method=method,
        headers=headers
    )

    try:
        with urlopen(req, timeout=15) as response:
            raw = response.read()
            return json.loads(raw) if raw else None

    except HTTPError as error:
        print(f"\nHTTP Error: {error.code}")
        print(f"Request: {method} {path}")
        print(error.read().decode(errors="replace"))
        raise


# ==========================================
# FLOW RULE GENERATOR
# ==========================================

def flow(sw, inport, outport,
         reverse=False, priority=45000):

    src, dst = (H9, H1) if reverse else (H1, H9)

    return {
        "deviceId": f"of:{sw:016x}",
        "priority": priority,
        "isPermanent": True,
        "selector": {
            "criteria": [
                {
                    "type": "IN_PORT",
                    "port": inport
                },
                {
                    "type": "ETH_TYPE",
                    "ethType": "0x0800"
                },
                {
                    "type": "IPV4_SRC",
                    "ip": src
                },
                {
                    "type": "IPV4_DST",
                    "ip": dst
                }
            ]
        },
        "treatment": {
            "instructions": [
                {
                    "type": "OUTPUT",
                    "port": str(outport)
                }
            ]
        }
    }


# ==========================================
# INSTALL AND VERIFY FLOW RULES
# ==========================================

def install(rules):

    result = api(
        "POST",
        "/flows?appId=" + APP,
        {"flows": rules}
    )

    created = result["flows"]

    if len(created) != len(rules):
        raise RuntimeError(
            "Incomplete flow response"
        )

    for item in created:

        device = item["deviceId"]
        flow_id = str(item["flowId"])

        path = "/flows/" + device

        for attempt in range(30):

            entries = api("GET", path)["flows"]

            matched = [
                f for f in entries
                if str(f["id"]) == flow_id
                and f["state"] == "ADDED"
            ]

            if matched:
                print(
                    device,
                    flow_id,
                    "ADDED"
                )
                break

            time.sleep(1)

        else:
            raise RuntimeError(
                "Flow not confirmed: " + flow_id
            )


# ==========================================
# PRIMARY PATH
# H1 - S6 - S2 - S1 - S5 - H9
# ==========================================

def primary():

    print("\nInstalling primary path...")

    rules = [

        # S6 forward and reverse
        flow(6, 2, 1),
        flow(6, 1, 2, True),

        # S2 forward and reverse
        flow(2, 3, 1),
        flow(2, 1, 3, True),

        # S1 forward and reverse
        flow(1, 1, 3),
        flow(1, 3, 1, True),

        # S5 reverse
        # Forward traffic retains existing QoS rules
        flow(5, 2, 1, True)
    ]

    install(rules)

    print("\nPRIMARY PATH ACTIVE")
    print("H1 -> S6 -> S2 -> S1 -> S5 -> H9")


# ==========================================
# ALTERNATIVE PATH
# H1 - S6 - S2 - S3 - S4 - S1 - S5 - H9
# ==========================================

def alternative():

    print("\nPreparing alternative path...")

    rules = [

        # S3 forward and reverse
        flow(3, 1, 2),
        flow(3, 2, 1, True),

        # S4 forward and reverse
        flow(4, 1, 2),
        flow(4, 2, 1, True),

        # S1 forward
        flow(1, 2, 3),

        # S2 reverse
        flow(2, 2, 3, True)
    ]

    install(rules)

    print("\nRedirecting traffic...")

    install([

        # Redirect forward traffic
        flow(2, 3, 2, priority=45001),

        # Redirect reverse traffic
        flow(1, 3, 2, True, priority=45001)
    ])

    print("\nALTERNATIVE PATH ACTIVE")
    print(
        "H1 -> S6 -> S2 -> S3 -> "
        "S4 -> S1 -> S5 -> H9"
    )


# ==========================================
# CLEAR CUSTOM ROUTING RULES
# ==========================================

def clear():

    api(
        "DELETE",
        "/flows/application/" + APP
    )

    print("Custom routing flow removal requested")
    print("Existing QoS rules are not targeted")


# ==========================================
# MAIN PROGRAM
# ==========================================

if __name__ == "__main__":

    mode = sys.argv[1] if len(sys.argv) == 2 else ""

    if mode == "primary":
        primary()

    elif mode == "alternative":
        alternative()

    elif mode == "clear":
        clear()

    else:
        print("Usage:")
        print("python3 module_routing_onos.py primary")
        print("python3 module_routing_onos.py alternative")
        print("python3 module_routing_onos.py clear")

