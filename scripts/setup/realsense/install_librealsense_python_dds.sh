#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
REPO_ROOT=$(cd "$SCRIPT_DIR/../../.." && pwd)

LIBREALSENSE_VERSION="${LIBREALSENSE_VERSION:-2.57.7}"
BUILD_ROOT="${BUILD_ROOT:-/tmp/realsense-python-dds-build}"
SRC_DIR="$BUILD_ROOT/librealsense"
BUILD_DIR="$SRC_DIR/build"
PYTHON_BIN="${PYTHON_BIN:-$(command -v python3)}"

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
  libusb-1.0-0-dev
  pkg-config
  python3-dev
  python3-numpy
  python3-pip
  python3-setuptools
  python3-wheel
)

run_privileged() {
  if [[ "$(id -u)" -eq 0 ]]; then
    "$@"
  else
    sudo "$@"
  fi
}

manual_install_runtime() {
  local bin_name
  for bin_name in rs-enumerate-devices rs-dds-sniffer; do
    if [[ ! -x "$BUILD_DIR/Release/$bin_name" ]]; then
      echo "[realsense-python-dds] built binary missing: $BUILD_DIR/Release/$bin_name" >&2
      exit 1
    fi
    run_privileged install -Dm755 "$BUILD_DIR/Release/$bin_name" "/usr/local/bin/$bin_name"
  done

  local lib_path
  local lib_name
  local soname
  shopt -s nullglob
  for lib_path in "$BUILD_DIR"/librealsense2.so.*.* "$BUILD_DIR"/Release/librealsense2.so.*.*; do
    lib_name="$(basename "$lib_path")"
    soname="${lib_name%.*}"
    run_privileged install -Dm755 "$lib_path" "/usr/local/lib/$lib_name"
    run_privileged ln -sf "$lib_name" "/usr/local/lib/$soname"
    run_privileged ln -sf "$soname" "/usr/local/lib/librealsense2.so"
  done
  shopt -u nullglob
}

manual_install_python_modules() {
  local site_packages
  site_packages="$("$PYTHON_BIN" - <<'PY'
import sysconfig

print(sysconfig.get_paths().get("platlib") or sysconfig.get_paths()["purelib"])
PY
)"

  run_privileged mkdir -p "$site_packages"

  local module_path
  local module_name
  local installed_pyrealsense2=0
  shopt -s nullglob
  for module_path in \
    "$BUILD_DIR"/Release/pyrealsense2*.so \
    "$BUILD_DIR"/Release/pyrealsense2*.so.* \
    "$BUILD_DIR"/Release/pyrsutils*.so \
    "$BUILD_DIR"/Release/pyrsutils*.so.* \
    "$BUILD_DIR"/Release/pybackend2*.so \
    "$BUILD_DIR"/Release/pybackend2*.so.*; do
    module_name="$(basename "$module_path")"
    run_privileged install -Dm755 "$module_path" "$site_packages/$(basename "$module_path")"
    if [[ "$module_name" == pyrealsense2*.so* ]]; then
      installed_pyrealsense2=1
    fi
  done
  shopt -u nullglob

  if [[ "$installed_pyrealsense2" -ne 1 ]]; then
    echo "[realsense-python-dds] built python module missing under $BUILD_DIR" >&2
    exit 1
  fi
}

echo "[realsense-python-dds] repo root: $REPO_ROOT"
echo "[realsense-python-dds] librealsense: v${LIBREALSENSE_VERSION}"
echo "[realsense-python-dds] python: $PYTHON_BIN"
echo "[realsense-python-dds] installing build dependencies"
run_privileged apt-get update
run_privileged apt-get install -y --no-install-recommends "${APT_PACKAGES[@]}"

rm -rf "$BUILD_ROOT"
mkdir -p "$BUILD_ROOT"

echo "[realsense-python-dds] cloning librealsense v${LIBREALSENSE_VERSION}"
git clone --depth 1 --branch "v${LIBREALSENSE_VERSION}" \
  https://github.com/IntelRealSense/librealsense.git "$SRC_DIR"

if [[ ! -d "$SRC_DIR/tools/dds/dds-adapter" ]]; then
  echo "[realsense-python-dds] librealsense v${LIBREALSENSE_VERSION} does not ship DDS support" >&2
  exit 1
fi

mkdir -p "$BUILD_DIR"
cd "$BUILD_DIR"

echo "[realsense-python-dds] configuring python + DDS build"
cmake .. \
  -DCMAKE_BUILD_TYPE=Release \
  -DBUILD_WITH_DDS=ON \
  -DBUILD_PYTHON_BINDINGS=ON \
  -DBUILD_TOOLS=ON \
  -DFORCE_RSUSB_BACKEND=ON \
  -DBUILD_EXAMPLES=OFF \
  -DBUILD_GRAPHICAL_EXAMPLES=OFF \
  -DPYTHON_EXECUTABLE="$PYTHON_BIN"

echo "[realsense-python-dds] building"
cmake --build . -j"$(nproc)" --target \
  pyrealsense2 \
  pyrsutils \
  rs-enumerate-devices \
  rs-dds-sniffer

echo "[realsense-python-dds] installing to system"
if ! run_privileged cmake --install .; then
  echo "[realsense-python-dds] cmake install failed; installing required runtime pieces manually"
  manual_install_runtime
  manual_install_python_modules
fi
run_privileged ldconfig

echo "[realsense-python-dds] verifying python import and DDS context"
"$PYTHON_BIN" - <<'PY'
import pyrealsense2 as rs

ctx = rs.context('{"dds":{"enabled":true,"domain":0}}')
assert ctx is not None
print("[realsense-python-dds] pyrealsense2 DDS context OK")
PY

command -v rs-enumerate-devices >/dev/null
command -v rs-dds-sniffer >/dev/null

echo "[realsense-python-dds] done"
