
#!/bin/bash
set -e

cd "$(dirname "$0")"

echo "================================"
echo "       SDN QoS SETUP"
echo "================================"

echo "[1/2] Configuring OVS queues..."
bash module_qos_ovs.sh

sleep 3

echo "[2/2] Installing ONOS flows..."
bash module_qos_onos.sh

echo "================================"
echo "       SETUP COMPLETE"
echo "================================"
