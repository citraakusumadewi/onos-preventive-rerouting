
#!/bin/bash
set -e

ONOS_IP="${ONOS_IP:-192.168.56.10}"
ONOS_PORT="${ONOS_PORT:-8181}"
DEVICE="of:0000000000000005"
SERVER_PORT="2"
SERVER_IP="192.168.1.9/32"

read -rsp "ONOS password: " PASSWORD
echo

AUTH="${ONOS_USER:-onos}:$PASSWORD"
BASE="${ONOS_BASE_URL:-http://$ONOS_IP:$ONOS_PORT/onos/v1}"
URL="${BASE%/}/flows/$DEVICE?appId=qos.app"

install_flow() {
    local name="$1"
    local protocol="$2"
    local queue="$3"
    local priority="$4"

    echo "Installing $name flow..."

    curl -fsS -u "$AUTH" \
        -X POST \
        -H "Content-Type: application/json" \
        -w "\nHTTP Status: %{http_code}\n" \
        "$URL" \
        -d "{
            \"priority\": $priority,
            \"isPermanent\": true,
            \"selector\": {
                \"criteria\": [
                    {
                        \"type\": \"ETH_TYPE\",
                        \"ethType\": \"0x0800\"
                    },
                    {
                        \"type\": \"IP_PROTO\",
                        \"protocol\": $protocol
                    },
                    {
                        \"type\": \"IPV4_DST\",
                        \"ip\": \"$SERVER_IP\"
                    }
                ]
            },
            \"treatment\": {
                \"instructions\": [
                    {
                        \"type\": \"QUEUE\",
                        \"queueId\": $queue
                    },
                    {
                        \"type\": \"OUTPUT\",
                        \"port\": \"$SERVER_PORT\"
                    }
                ]
            }
        }"
}

install_flow TCP 6 1 40000
install_flow UDP 17 2 39000
install_flow ICMP 1 3 38000

echo "ONOS QoS flow requests completed."
