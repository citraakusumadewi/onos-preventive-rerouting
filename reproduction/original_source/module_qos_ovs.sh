
#!/bin/bash
set -e

SERVER_PORT="s5-eth2"

echo "=== OVS QoS Configuration ==="

# Check for existing QoS configuration
if [ "$(sudo ovs-vsctl get Port "$SERVER_PORT" qos)" != "[]" ]; then
    echo "QoS already exists. Check configuration first."
    exit 1
fi

# Remove existing TCLink root shaping on server egress
sudo tc qdisc del dev "$SERVER_PORT" root 2>/dev/null || true

# Apply HTB queues
sudo ovs-vsctl -- set Port "$SERVER_PORT" qos=@qos \
    -- --id=@qos create QoS type=linux-htb \
    other-config:max-rate=100000000 \
    queues:0=@q0 queues:1=@q1 queues:2=@q2 queues:3=@q3 \
    -- --id=@q0 create Queue \
    other-config:max-rate=100000000 \
    other-config:priority=3 \
    -- --id=@q1 create Queue \
    other-config:min-rate=20000000 \
    other-config:max-rate=40000000 \
    other-config:priority=0 \
    -- --id=@q2 create Queue \
    other-config:min-rate=10000000 \
    other-config:max-rate=20000000 \
    other-config:priority=1 \
    -- --id=@q3 create Queue \
    other-config:min-rate=1000000 \
    other-config:max-rate=5000000 \
    other-config:priority=2

echo "OVS QoS configured successfully."
