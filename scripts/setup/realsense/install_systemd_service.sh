#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
REPO_ROOT=$(cd "$SCRIPT_DIR/../../.." && pwd)

CONFIG_FILE="${1:-$REPO_ROOT/omni_kit/config/network/realsense_bridge.yaml}"
SERVICE_NAME="${SERVICE_NAME:-realsense-dds-adapter.service}"
LEGACY_SERVICE_NAME="${LEGACY_SERVICE_NAME:-realsense-rs-server.service}"
SYSTEMD_DIR="${SYSTEMD_DIR:-/etc/systemd/system}"
TARGET_PATH="$SYSTEMD_DIR/$SERVICE_NAME"
TEMPLATE_PATH="$SCRIPT_DIR/realsense-dds-adapter.service"
RENDERED_PATH="$(mktemp)"

run_privileged() {
  if [[ "$(id -u)" -eq 0 ]]; then
    "$@"
  else
    sudo "$@"
  fi
}

if [[ ! -f "$CONFIG_FILE" ]]; then
  echo "[realsense-systemd] config file not found: $CONFIG_FILE" >&2
  exit 1
fi

sed \
  -e "s#__CONFIG_FILE__#$CONFIG_FILE#g" \
  -e "s#__REPO_ROOT__#$REPO_ROOT#g" \
  "$TEMPLATE_PATH" > "$RENDERED_PATH"

if systemctl list-unit-files "$LEGACY_SERVICE_NAME" >/dev/null 2>&1; then
  run_privileged systemctl disable --now "$LEGACY_SERVICE_NAME" || true
fi

run_privileged cp "$RENDERED_PATH" "$TARGET_PATH"
rm -f "$RENDERED_PATH"

run_privileged systemctl daemon-reload
run_privileged systemctl enable "$SERVICE_NAME"
run_privileged systemctl restart "$SERVICE_NAME"
run_privileged systemctl status "$SERVICE_NAME" --no-pager
