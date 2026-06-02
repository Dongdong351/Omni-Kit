#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
REPO_ROOT=$(cd "$SCRIPT_DIR/../../.." && pwd)

BRIDGE_CONFIG="${BRIDGE_CONFIG:-$REPO_ROOT/omni_kit/config/network/realsense_bridge.yaml}"
LIBREALSENSE_VERSION="${LIBREALSENSE_VERSION:-2.57.7}"
REALSENSE_BACKEND="${REALSENSE_BACKEND:-rsusb}"
BUILD_ROOT="${BUILD_ROOT:-/tmp/realsense-dds-adapter-build}"
SRC_DIR="$BUILD_ROOT/librealsense"
BUILD_DIR="$SRC_DIR/build"
PATCH_DIR="$SCRIPT_DIR/patches"
REALSENSE_CONFIG_TEMPLATE="$SCRIPT_DIR/realsense-config.dds-adapter.json"
REALSENSE_CONFIG_DEST="${REALSENSE_CONFIG_DEST:-/root/.realsense-config.json}"
INSTALL_REALSENSE_CONFIG="${INSTALL_REALSENSE_CONFIG:-1}"
SKIP_APT="${SKIP_APT:-0}"
INSTALL_UDEV_RULES="${INSTALL_UDEV_RULES:-1}"
INSTALL_RUNTIME="${INSTALL_RUNTIME:-1}"

APT_PACKAGES=(
  build-essential
  cmake
  git
  libasio-dev
  libgl1-mesa-dev
  libglfw3-dev
  libglu1-mesa-dev
  libgtk-3-dev
  libssl-dev
  libtinyxml2-dev
  libudev-dev
  libusb-1.0-0-dev
  patch
  pkg-config
  python3-yaml
)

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
      echo "[realsense-dds-adapter] invalid boolean value: $1" >&2
      exit 1
      ;;
  esac
}

backend_force_rsusb_value() {
  case "$REALSENSE_BACKEND" in
    rsusb)
      echo "ON"
      ;;
    native)
      echo "OFF"
      ;;
    *)
      echo "[realsense-dds-adapter] invalid REALSENSE_BACKEND: $REALSENSE_BACKEND (expected rsusb or native)" >&2
      exit 1
      ;;
  esac
}

install_udev_rules() {
  if ! is_truthy "$INSTALL_UDEV_RULES"; then
    echo "[realsense-dds-adapter] skipping udev rules install"
    return 0
  fi

  local rules_src="$SRC_DIR/config/99-realsense-libusb.rules"
  local rules_dst="/etc/udev/rules.d/99-realsense-libusb.rules"

  if [[ ! -f "$rules_src" ]]; then
    echo "[realsense-dds-adapter] udev rules file missing: $rules_src" >&2
    exit 1
  fi

  run_privileged install -Dm644 "$rules_src" "$rules_dst"
  run_privileged udevadm control --reload-rules
  run_privileged udevadm trigger
}

apply_lrs_patches() {
  local patch_path
  local applied=0

  if [[ ! -d "$PATCH_DIR" ]]; then
    echo "[realsense-dds-adapter] patch dir not found, skipping: $PATCH_DIR"
    return 0
  fi

  for patch_path in "$PATCH_DIR"/librealsense-"$LIBREALSENSE_VERSION"-*.patch; do
    [[ -f "$patch_path" ]] || continue
    echo "[realsense-dds-adapter] applying patch: $(basename "$patch_path")"
    patch -d "$SRC_DIR" -p1 < "$patch_path"
    applied=$((applied + 1))
  done

  if [[ "$applied" -eq 0 ]]; then
    echo "[realsense-dds-adapter] no patches matched librealsense-$LIBREALSENSE_VERSION"
  fi
}

install_realsense_config() {
  if ! is_truthy "$INSTALL_REALSENSE_CONFIG"; then
    echo "[realsense-dds-adapter] skipping RealSense DDS config install"
    return 0
  fi

  if [[ ! -f "$REALSENSE_CONFIG_TEMPLATE" ]]; then
    echo "[realsense-dds-adapter] config template missing: $REALSENSE_CONFIG_TEMPLATE" >&2
    exit 1
  fi
  if [[ ! -f "$BRIDGE_CONFIG" ]]; then
    echo "[realsense-dds-adapter] bridge config missing: $BRIDGE_CONFIG" >&2
    exit 1
  fi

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
  echo "[realsense-dds-adapter] installing DDS config to $REALSENSE_CONFIG_DEST"
  run_privileged install -Dm644 "$rendered_config" "$REALSENSE_CONFIG_DEST"
  rm -f "$rendered_config"
}

manual_install_runtime() {
  local bin_name
  for bin_name in rs-dds-adapter rs-dds-sniffer rs-enumerate-devices rs-fw-update; do
    if [[ ! -x "$BUILD_DIR/Release/$bin_name" ]]; then
      echo "[realsense-dds-adapter] built binary missing: $BUILD_DIR/Release/$bin_name" >&2
      exit 1
    fi
    run_privileged install -Dm755 "$BUILD_DIR/Release/$bin_name" "/usr/local/bin/$bin_name"
  done
}

install_runtime() {
  if ! is_truthy "$INSTALL_RUNTIME"; then
    echo "[realsense-dds-adapter] skipping runtime install"
    return 0
  fi

  echo "[realsense-dds-adapter] installing to system"
  if ! run_privileged cmake --install .; then
    echo "[realsense-dds-adapter] cmake install failed; installing required runtime tools manually"
  fi
  manual_install_runtime
  run_privileged ldconfig

  command -v rs-dds-adapter >/dev/null
  command -v rs-dds-sniffer >/dev/null
  command -v rs-enumerate-devices >/dev/null
  command -v rs-fw-update >/dev/null
}

echo "[realsense-dds-adapter] repo root: $REPO_ROOT"
echo "[realsense-dds-adapter] librealsense: v${LIBREALSENSE_VERSION}"
echo "[realsense-dds-adapter] backend: $REALSENSE_BACKEND"
if is_truthy "$SKIP_APT"; then
  echo "[realsense-dds-adapter] skipping build dependency install"
else
  echo "[realsense-dds-adapter] installing build dependencies"
  run_privileged apt-get update
  run_privileged apt-get install -y --no-install-recommends "${APT_PACKAGES[@]}"
fi

rm -rf "$BUILD_ROOT"
mkdir -p "$BUILD_ROOT"

echo "[realsense-dds-adapter] cloning librealsense v${LIBREALSENSE_VERSION}"
git clone --depth 1 --branch "v${LIBREALSENSE_VERSION}" \
  https://github.com/IntelRealSense/librealsense.git "$SRC_DIR"

if [[ ! -d "$SRC_DIR/tools/dds/dds-adapter" ]]; then
  echo "[realsense-dds-adapter] librealsense v${LIBREALSENSE_VERSION} does not ship rs-dds-adapter" >&2
  exit 1
fi

echo "[realsense-dds-adapter] applying local librealsense patches"
apply_lrs_patches

echo "[realsense-dds-adapter] installing DDS runtime config"
install_realsense_config

echo "[realsense-dds-adapter] installing udev rules"
install_udev_rules

mkdir -p "$BUILD_DIR"
cd "$BUILD_DIR"

echo "[realsense-dds-adapter] configuring DDS adapter build"
cmake .. \
  -DCMAKE_BUILD_TYPE=Release \
  -DBUILD_WITH_DDS=ON \
  -DBUILD_TOOLS=ON \
  -DBUILD_EXAMPLES=OFF \
  -DFORCE_RSUSB_BACKEND="$(backend_force_rsusb_value)" \
  -DBUILD_GRAPHICAL_EXAMPLES=OFF \
  -DBUILD_PYTHON_BINDINGS=OFF

echo "[realsense-dds-adapter] building"
cmake --build . -j"$(nproc)" --target \
  rs-dds-adapter \
  rs-dds-sniffer \
  rs-enumerate-devices \
  rs-fw-update

install_runtime

echo "[realsense-dds-adapter] done"
