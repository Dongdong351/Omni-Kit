#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
REPO_ROOT=$(cd "$SCRIPT_DIR/../../.." && pwd)

BRIDGE_CONFIG="${BRIDGE_CONFIG:-$REPO_ROOT/omni_kit/config/network/realsense_bridge.yaml}"
BUILD_ROOT="${BUILD_ROOT:-/tmp/realsense-dds-adapter-build}"
SRC_DIR="$BUILD_ROOT/librealsense"
BUILD_DIR="$SRC_DIR/build"
RELEASE_DIR="$BUILD_DIR/Release"
REALSENSE_CONFIG_TEMPLATE="$SCRIPT_DIR/realsense-config.dds-adapter.json"
REALSENSE_CONFIG_DEST="${REALSENSE_CONFIG_DEST:-/root/.realsense-config.json}"
SERVICE_NAME="${SERVICE_NAME:-realsense-dds-adapter.service}"
RESTART_SERVICE="${RESTART_SERVICE:-1}"

run_privileged() {
  if [[ "$(id -u)" -eq 0 ]]; then
    "$@"
  else
    sudo "$@"
  fi
}

is_truthy() {
  case "$1" in
    1|true|yes|on)
      return 0
      ;;
    0|false|no|off)
      return 1
      ;;
    *)
      echo "[realsense-dds-runtime] invalid boolean value: $1" >&2
      exit 1
      ;;
  esac
}

require_file() {
  local path="$1"
  if [[ ! -f "$path" ]]; then
    echo "[realsense-dds-runtime] missing file: $path" >&2
    exit 1
  fi
}

install_binary() {
  local name="$1"
  local src="$RELEASE_DIR/$name"
  require_file "$src"
  run_privileged install -Dm755 "$src" "/usr/local/bin/$name"
}

install_realsense_config() {
  require_file "$REALSENSE_CONFIG_TEMPLATE"
  require_file "$BRIDGE_CONFIG"

  local rendered_config
  rendered_config="$(mktemp)"
  python3 - "$REALSENSE_CONFIG_TEMPLATE" "$BRIDGE_CONFIG" "$rendered_config" <<'PY'
import ipaddress
import json
import sys
from pathlib import Path

import yaml

template_path = Path(sys.argv[1])
bridge_config_path = Path(sys.argv[2])
output_path = Path(sys.argv[3])

payload = json.loads(template_path.read_text(encoding="utf-8"))
bridge_config = yaml.safe_load(bridge_config_path.read_text(encoding="utf-8")) or {}
edge_device = bridge_config.get("edge_device") or {}
server_ip = str(ipaddress.ip_interface(str(edge_device.get("ip_cidr", "")).strip()).ip)

dds = payload.setdefault("context", {}).setdefault("dds", {})
udp = dds.setdefault("udp", {})
udp["whitelist"] = [server_ip]

output_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
PY
  run_privileged install -Dm644 "$rendered_config" "$REALSENSE_CONFIG_DEST"
  rm -f "$rendered_config"
}

echo "[realsense-dds-runtime] repo root: $REPO_ROOT"
echo "[realsense-dds-runtime] build root: $BUILD_ROOT"

install_binary rs-dds-adapter
install_binary rs-dds-sniffer
install_binary rs-enumerate-devices
install_binary rs-fw-update

lib_path="$(find "$RELEASE_DIR" -maxdepth 1 -type f -name 'librealsense2.so.*.*' | sort | tail -1)"
require_file "$lib_path"
lib_name="$(basename "$lib_path")"
lib_minor="${lib_name%.*}"

run_privileged install -Dm755 "$lib_path" "/usr/local/lib/$lib_name"
run_privileged ln -sf "$lib_name" "/usr/local/lib/$lib_minor"
run_privileged ln -sf "$lib_minor" /usr/local/lib/librealsense2.so
run_privileged ldconfig

install_realsense_config

if is_truthy "$RESTART_SERVICE"; then
  run_privileged systemctl restart "$SERVICE_NAME"
  run_privileged systemctl status "$SERVICE_NAME" --no-pager
else
  echo "[realsense-dds-runtime] skipping service restart"
fi

echo "[realsense-dds-runtime] done"
