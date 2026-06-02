#!/usr/bin/env bash
#
# Run the preconfigured RealSense RViz monitor inside the voice_robot-dev container.
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd -- "$SCRIPT_DIR/../.." && pwd)"

CONTAINER_NAME="voice_robot-dev"
DOCKER_MOUNT_ROOT="/workspace"
CONFIG_FILE=""
RVIZ_CONFIG=""
MONITOR_STREAMS="true"
ALLOW_NO_GPU="${REALSENSE_RVIZ_ALLOW_NO_GPU:-0}"
EXTRA_LAUNCH_ARGS=()

usage() {
  cat <<'EOF'
Usage: monitor_realsense_rviz.sh [options] [-- extra_ros_launch_args...]

Run the preconfigured RealSense bridge + stream monitor + RViz launch inside
the already-running voice_robot-dev container.

Options:
  --config-file PATH   Override bridge config yaml path. Host repo paths are mapped into Docker.
  --rviz-config PATH   Override the packaged split4 RViz preset.
  --no-monitor         Disable image resolution/FPS stream monitor.
  -h, --help           Show this help.

Default launch inside Docker:
  ros2 launch realsense_bringup monitor_realsense_rviz.launch.py

Start the container first with:
  ./scripts/docker/run_ros2_container.sh
EOF
}

resolve_path() {
  python3 - "$1" <<'PY'
from pathlib import Path
import sys

print(Path(sys.argv[1]).expanduser().resolve(strict=False))
PY
}

container_path_for() {
  local path="$1"
  local resolved
  local relative_path

  case "$path" in
    "$DOCKER_MOUNT_ROOT"|"$DOCKER_MOUNT_ROOT"/*)
      echo "$path"
      return 0
      ;;
  esac

  resolved="$(resolve_path "$path")"
  if [[ "$resolved" == "$REPO_ROOT" ]]; then
    echo "$DOCKER_MOUNT_ROOT"
    return 0
  fi
  if [[ "$resolved" == "$REPO_ROOT/"* ]]; then
    relative_path="${resolved#$REPO_ROOT/}"
    echo "$DOCKER_MOUNT_ROOT/$relative_path"
    return 0
  fi

  echo "$resolved"
}

docker_container_running() {
  [[ "$(docker inspect -f '{{.State.Running}}' "$CONTAINER_NAME" 2>/dev/null || true)" == "true" ]]
}

host_nvidia_gpu_available() {
  command -v nvidia-smi >/dev/null 2>&1 && nvidia-smi -L >/dev/null 2>&1
}

docker_nvidia_runtime_available() {
  docker info --format '{{json .Runtimes}}' 2>/dev/null | grep -q '"nvidia"'
}

container_has_nvidia_gpu() {
  docker exec "$CONTAINER_NAME" test -e /dev/nvidia0 >/dev/null 2>&1
}

stop_if_container_missing_nvidia_gpu() {
  case "$ALLOW_NO_GPU" in
    1|true|yes|on)
      return 0
      ;;
  esac

  if host_nvidia_gpu_available && docker_nvidia_runtime_available && ! container_has_nvidia_gpu; then
    echo "[realsense-rviz] existing '$CONTAINER_NAME' has no NVIDIA GPU devices; rviz2 will likely fail with GLX." >&2
    echo "[realsense-rviz] restart it with: docker stop $CONTAINER_NAME && ./scripts/docker/run_ros2_container.sh" >&2
    echo "[realsense-rviz] set REALSENSE_RVIZ_ALLOW_NO_GPU=1 only if you intentionally want to try without NVIDIA GPU access." >&2
    exit 1
  fi
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --config-file)
      [[ $# -ge 2 ]] || { echo "[realsense-rviz] missing value for --config-file" >&2; exit 2; }
      CONFIG_FILE="$(container_path_for "$2")"
      shift 2
      ;;
    --rviz-config)
      [[ $# -ge 2 ]] || { echo "[realsense-rviz] missing value for --rviz-config" >&2; exit 2; }
      RVIZ_CONFIG="$(container_path_for "$2")"
      shift 2
      ;;
    --no-monitor)
      MONITOR_STREAMS="false"
      shift
      ;;
    --)
      shift
      EXTRA_LAUNCH_ARGS+=("$@")
      break
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      EXTRA_LAUNCH_ARGS+=("$1")
      shift
      ;;
  esac
done

if ! command -v docker >/dev/null 2>&1; then
  echo "[realsense-rviz] docker command not found." >&2
  exit 1
fi

if ! docker_container_running; then
  echo "[realsense-rviz] Docker container '$CONTAINER_NAME' is not running."
  echo "[realsense-rviz] start it first with: ./scripts/docker/run_ros2_container.sh"
  exit 1
fi
stop_if_container_missing_nvidia_gpu

LAUNCH_ARGS=(
  realsense_bringup
  monitor_realsense_rviz.launch.py
  "monitor_streams:=$MONITOR_STREAMS"
)
if [[ -n "$CONFIG_FILE" ]]; then
  LAUNCH_ARGS+=("config_file:=$CONFIG_FILE")
fi
if [[ -n "$RVIZ_CONFIG" ]]; then
  LAUNCH_ARGS+=("rviz_config:=$RVIZ_CONFIG")
fi
LAUNCH_ARGS+=("${EXTRA_LAUNCH_ARGS[@]}")

DOCKER_EXEC_ARGS=(exec)
if [[ -t 0 && -t 1 ]]; then
  DOCKER_EXEC_ARGS+=(-it)
fi

exec docker "${DOCKER_EXEC_ARGS[@]}" "$CONTAINER_NAME" bash -lc '
set -e

workspace=/workspace/omni_kit

source_setup_file() {
  local setup_file="$1"
  local restore_nounset=0

  case $- in
    *u*)
      restore_nounset=1
      set +u
      ;;
  esac
  # shellcheck disable=SC1090
  source "$setup_file"
  if [[ "$restore_nounset" -eq 1 ]]; then
    set -u
  fi
}

source_workspace_setup() {
  if [[ -f "$workspace/install/setup.bash" ]]; then
    source_setup_file "$workspace/install/setup.bash"
  elif [[ -f "$workspace/install/local_setup.bash" ]]; then
    source_setup_file "$workspace/install/local_setup.bash"
  else
    echo "[realsense-rviz] built workspace setup not found under $workspace/install."
  fi
}

ensure_realsense_bringup() {
  if ros2 pkg prefix realsense_bringup >/dev/null 2>&1; then
    return 0
  fi
  if [[ ! -f "$workspace/src/vision/realsense_bringup/package.xml" ]]; then
    echo "[realsense-rviz] realsense_bringup source package not found under $workspace/src/vision." >&2
    return 1
  fi

  echo "[realsense-rviz] realsense_bringup is not installed; building it now."
  cd "$workspace"
  colcon build --symlink-install --packages-select realsense_bringup
  source_workspace_setup
  ros2 pkg prefix realsense_bringup >/dev/null
}

source_setup_file /opt/ros/humble/setup.bash
source_workspace_setup
ensure_realsense_bringup
exec ros2 launch "$@"
' bash "${LAUNCH_ARGS[@]}"
