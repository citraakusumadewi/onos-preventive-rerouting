#!/usr/bin/env bash
# Only run between trials in the isolated lab, with Mininet still running.
set -euo pipefail
cd "$(dirname "$0")"
python3 module_routing_onos.py clear
for attempt in $(seq 1 30); do
    remaining=0
    for sw in s1 s2 s3 s4 s5 s6; do
        flows=$(sudo ovs-ofctl -O OpenFlow13 dump-flows "$sw")
        if grep -Eq 'priority=45000|priority=45001' <<< "$flows"; then
            remaining=1
        fi
    done
    if [ "$remaining" -eq 0 ]; then
        python3 module_routing_onos.py primary
        exit 0
    fi
    sleep 1
done
echo "Custom flows still present; stop and investigate." >&2
exit 1
