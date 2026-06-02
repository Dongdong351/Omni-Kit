#!/usr/bin/env bash
set -euo pipefail

cat >&2 <<'EOF'
[realsense-python-net] legacy pyrealsense2_net transport is disabled.
[realsense-python-net] Use scripts/setup/realsense/install_librealsense_python_dds.sh in the PC container instead.
EOF

exit 3
