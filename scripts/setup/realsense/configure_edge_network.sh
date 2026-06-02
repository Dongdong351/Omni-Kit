#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
REPO_ROOT=$(cd "$SCRIPT_DIR/../../.." && pwd)
CONFIG_FILE="${1:-$REPO_ROOT/omni_kit/config/network/realsense_bridge.yaml}"

readarray -t CONFIG_VALUES < <(python3 - "$CONFIG_FILE" <<'PY'
from pathlib import Path
import sys
import yaml

path = Path(sys.argv[1])
payload = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
edge = payload.get("edge_device") or {}
print(str(edge.get("ethernet_interface", "")).strip())
print(str(edge.get("ip_cidr", "")).strip())
print(str(edge.get("gateway", "")).strip())
PY
)

ETHERNET_INTERFACE="${CONFIG_VALUES[0]:-}"
IP_CIDR="${CONFIG_VALUES[1]:-}"
GATEWAY="${CONFIG_VALUES[2]:-}"

if [[ -z "$ETHERNET_INTERFACE" || -z "$IP_CIDR" || -z "$GATEWAY" ]]; then
  echo "[realsense-network] invalid config: $CONFIG_FILE" >&2
  exit 1
fi

CONNECTION_NAME="realsense-bridge-${ETHERNET_INTERFACE}"

if nmcli -t -f NAME connection show | grep -Fxq "$CONNECTION_NAME"; then
  sudo nmcli connection modify "$CONNECTION_NAME" \
    connection.interface-name "$ETHERNET_INTERFACE" \
    ipv4.method manual \
    ipv4.addresses "$IP_CIDR" \
    connection.autoconnect yes
else
  sudo nmcli connection add type ethernet \
    con-name "$CONNECTION_NAME" \
    ifname "$ETHERNET_INTERFACE" \
    ipv4.method manual \
    ipv4.addresses "$IP_CIDR" \
    connection.autoconnect yes
fi

if [[ "$GATEWAY" == "0.0.0.0" ]]; then
  sudo nmcli connection modify "$CONNECTION_NAME" \
    ipv4.gateway "" \
    ipv4.never-default yes
else
  sudo nmcli connection modify "$CONNECTION_NAME" \
    ipv4.gateway "$GATEWAY" \
    ipv4.never-default no
fi

sudo nmcli connection up "$CONNECTION_NAME"
echo "[realsense-network] configured $ETHERNET_INTERFACE as $IP_CIDR via $CONNECTION_NAME"
