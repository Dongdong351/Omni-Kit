#!/usr/bin/env bash
set -euo pipefail

cat >&2 <<'EOF'
[realsense-rs-server] legacy rs-server transport is disabled.
[realsense-rs-server] Use scripts/setup/realsense/install_librealsense_dds_adapter.sh on Jetson instead.
EOF

exit 3
