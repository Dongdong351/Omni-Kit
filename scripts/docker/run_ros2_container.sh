#!/usr/bin/env bash
#
# RealSense ROS2 Docker shell launcher.
#
# 기본 실행:
#   ./scripts/docker/run_ros2_container.sh
#
# 사전 구성된 RViz monitor 실행:
#   ./scripts/vision/monitor_realsense_rviz.sh
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd -- "$SCRIPT_DIR/../.." && pwd)"

CONTAINER_NAME="voice_robot-dev"
DOCKER_IMAGE="${REALSENSE_RVIZ_DOCKER_IMAGE:-voice_robot:dev}"
DOCKER_MOUNT_ROOT="/workspace"
DOCKER_NETWORK="${REALSENSE_RVIZ_DOCKER_NETWORK:-host}"
DOCKER_GPUS="${REALSENSE_RVIZ_DOCKER_GPUS:-auto}"
DOCKER_AUDIO="${REALSENSE_RVIZ_DOCKER_AUDIO:-auto}"
DEFAULT_CONFIG_FILE="$REPO_ROOT/omni_kit/config/network/realsense_bridge.yaml"
CONFIG_FILE="${REALSENSE_BRIDGE_CONFIG:-$DEFAULT_CONFIG_FILE}"
USB_CHECK="${REALSENSE_RVIZ_USB_CHECK:-1}"
USB_SSH_TIMEOUT_S="${REALSENSE_RVIZ_USB_SSH_TIMEOUT_S:-2}"
EXTRA_DOCKER_MOUNTS=()
DOCKER_RUN_ARGS=()

usage() {
  cat <<'EOF'
Usage: run_ros2_container.sh [options]

Start the voice_robot ROS2 Docker shell for RealSense/RViz work.
The container name is always voice_robot-dev. If voice_robot-dev is already running,
this script opens a ROS2-ready bash shell inside it.

Options:
  --config-file PATH   Bridge config yaml path used for USB status and ROS_DOMAIN_ID
  -h, --help           Show this help

Environment:
  REALSENSE_RVIZ_DOCKER_IMAGE=IMAGE      Docker image to run (default: voice_robot:dev)
  REALSENSE_RVIZ_DOCKER_NETWORK=NETWORK  Docker network mode (default: host)
  REALSENSE_RVIZ_DOCKER_GPUS=auto|all|none
                                           GPU access for Docker (default: auto)
  REALSENSE_RVIZ_DOCKER_AUDIO=auto|none    PulseAudio passthrough (default: auto)
  REALSENSE_RVIZ_USB_CHECK=1|0           Print Jetson RealSense USB2/USB3 status (default: 1)
  REALSENSE_RVIZ_USB_SSH_USER=USER       SSH user for USB status check (default: current user)
  MQTT_USERNAME=USER                     Forward MQTT username into the container if set
  MQTT_PASSWORD=PASSWORD                 Forward MQTT password into the container if set
                                           If unset, .env is used as fallback for MQTT_* only
  GMS_KEY=KEY                            Forward Claude/GMS API key into the container if set
  GMS_BASE_URL=URL                       Forward Claude/GMS API base URL into the container if set
  GMS_MODEL=MODEL                        Forward Claude/GMS model into the container if set
                                           If unset, .env is used as fallback for GMS_* values

After the shell opens, ros2 and rviz2 are ready to run.
To launch the preconfigured RealSense RViz monitor from the host:

  ./scripts/vision/monitor_realsense_rviz.sh
EOF
}

resolve_path() {
  python3 - "$1" <<'PY'
from pathlib import Path
import sys

print(Path(sys.argv[1]).expanduser().resolve(strict=False))
PY
}

blue_log() {
  printf '\033[34;1m%s\033[0m\n' "$*"
}

config_edge_ip() {
  python3 - "$1" <<'PY'
import ipaddress
from pathlib import Path
import re
import sys

path = Path(sys.argv[1])
section = ""
try:
    lines = path.read_text(encoding="utf-8").splitlines()
except OSError:
    print("")
    raise SystemExit(0)

for raw_line in lines:
    content = raw_line.split("#", 1)[0].rstrip()
    if not content.strip():
        continue
    indent = len(raw_line) - len(raw_line.lstrip(" "))
    stripped = content.strip()
    if indent == 0 and stripped.endswith(":"):
        section = stripped[:-1]
        continue
    if section == "edge_device" and indent >= 2:
        match = re.match(r"ip_cidr:\s*['\"]?([^'\"\s]+)", stripped)
        if match:
            print(ipaddress.ip_interface(match.group(1)).ip)
            raise SystemExit(0)

print("")
PY
}

config_dds_domain() {
  python3 - "$1" <<'PY'
from pathlib import Path
import re
import sys

path = Path(sys.argv[1])
section = ""
try:
    lines = path.read_text(encoding="utf-8").splitlines()
except OSError:
    print("")
    raise SystemExit(0)

for raw_line in lines:
    content = raw_line.split("#", 1)[0].rstrip()
    if not content.strip():
        continue
    indent = len(raw_line) - len(raw_line.lstrip(" "))
    stripped = content.strip()
    if indent == 0 and stripped.endswith(":"):
        section = stripped[:-1]
        continue
    if section == "dds" and indent >= 2:
        match = re.match(r"domain_id:\s*['\"]?([0-9]+)", stripped)
        if match:
            print(match.group(1))
            raise SystemExit(0)

print("")
PY
}

maybe_log_usb_link_status() {
  local config_path="$1"
  local resolved_config
  local edge_ip
  local ssh_user
  local ssh_target
  local remote_output
  local first_line
  local speed
  local id_product
  local product
  local speed_int
  local usb_label

  case "$USB_CHECK" in
    1|true|yes|on)
      ;;
    0|false|no|off)
      return 0
      ;;
    *)
      blue_log "[realsense-rviz] USB status: unknown (invalid REALSENSE_RVIZ_USB_CHECK=$USB_CHECK)"
      return 0
      ;;
  esac

  if ! command -v ssh >/dev/null 2>&1; then
    blue_log "[realsense-rviz] USB status: unknown (ssh command not found)"
    return 0
  fi

  resolved_config="$(resolve_path "$config_path")"
  edge_ip="$(config_edge_ip "$resolved_config")"
  if [[ -z "$edge_ip" ]]; then
    blue_log "[realsense-rviz] USB status: unknown (edge_device.ip_cidr not found in $resolved_config)"
    return 0
  fi

  ssh_user="${REALSENSE_RVIZ_USB_SSH_USER:-${SUDO_USER:-${USER:-ssafy}}}"
  ssh_target="$ssh_user@$edge_ip"
  remote_output="$(
    ssh \
      -o BatchMode=yes \
      -o ConnectTimeout="$USB_SSH_TIMEOUT_S" \
      -o StrictHostKeyChecking=accept-new \
      "$ssh_target" \
      'for d in /sys/bus/usb/devices/*; do
         [ -r "$d/idVendor" ] || continue
         [ "$(cat "$d/idVendor" 2>/dev/null)" = "8086" ] || continue
         product="$(cat "$d/product" 2>/dev/null || true)"
         case "$product" in
           *RealSense*|*Depth\ Camera*)
             printf "%s\t%s\t%s\n" "$(cat "$d/speed" 2>/dev/null || true)" "$(cat "$d/idProduct" 2>/dev/null || true)" "$product"
             exit 0
             ;;
         esac
       done' 2>/dev/null
  )" || {
    blue_log "[realsense-rviz] USB status: unknown (SSH probe failed: $ssh_target)"
    return 0
  }

  first_line="$(printf '%s\n' "$remote_output" | sed -n '1p')"
  if [[ -z "$first_line" ]]; then
    blue_log "[realsense-rviz] USB status: unknown (RealSense USB device not found on $ssh_target)"
    return 0
  fi

  IFS=$'\t' read -r speed id_product product <<<"$first_line"
  speed_int="${speed%%.*}"
  if [[ "$speed_int" =~ ^[0-9]+$ && "$speed_int" -ge 5000 ]]; then
    usb_label="USB3"
  elif [[ "$speed_int" =~ ^[0-9]+$ && "$speed_int" -le 480 ]]; then
    usb_label="USB2"
  else
    usb_label="unknown USB speed"
  fi

  blue_log "[realsense-rviz] USB connection: $usb_label (${speed:-unknown}M, idProduct=${id_product:-unknown}) - ${product:-RealSense} on $ssh_target"
}

container_path_for() {
  local host_path="$1"
  local resolved
  local relative_path

  resolved="$(resolve_path "$host_path")"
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

register_extra_mount_for() {
  local host_path="$1"
  local resolved
  local mount_path

  resolved="$(resolve_path "$host_path")"
  if [[ "$resolved" == "$REPO_ROOT" || "$resolved" == "$REPO_ROOT/"* ]]; then
    return 0
  fi
  [[ -e "$resolved" ]] || return 0

  if [[ -d "$resolved" ]]; then
    mount_path="$resolved"
  else
    mount_path="$(dirname -- "$resolved")"
  fi
  EXTRA_DOCKER_MOUNTS+=(-v "$mount_path:$mount_path:ro")
}

append_env_if_set() {
  local env_name="$1"
  local env_value="${!env_name:-}"
  [[ -n "$env_value" ]] || return 0
  DOCKER_RUN_ARGS+=(-e "$env_name=$env_value")
}

dotenv_value() {
  local env_name="$1"
  local env_file="$REPO_ROOT/.env"

  [[ -f "$env_file" ]] || return 1
  python3 - "$env_name" "$env_file" <<'PY'
from pathlib import Path
import sys

key = sys.argv[1]
path = Path(sys.argv[2])

for raw_line in path.read_text(encoding="utf-8").splitlines():
    line = raw_line.strip()
    if not line or line.startswith("#") or "=" not in line:
        continue
    name, value = line.split("=", 1)
    if name.strip() != key:
        continue
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        value = value[1:-1]
    print(value)
    raise SystemExit(0)

raise SystemExit(1)
PY
}

append_env_or_dotenv_if_set() {
  local env_name="$1"
  local env_value="${!env_name:-}"

  if [[ -z "$env_value" ]]; then
    env_value="$(dotenv_value "$env_name" 2>/dev/null || true)"
  fi
  [[ -n "$env_value" ]] || return 0
  DOCKER_RUN_ARGS+=(-e "$env_name=$env_value")
}

host_nvidia_gpu_available() {
  command -v nvidia-smi >/dev/null 2>&1 && nvidia-smi -L >/dev/null 2>&1
}

docker_nvidia_runtime_available() {
  docker info --format '{{json .Runtimes}}' 2>/dev/null | grep -q '"nvidia"'
}

append_gpu_args_if_available() {
  case "$DOCKER_GPUS" in
    ""|none|0|false|off)
      return 0
      ;;
    auto)
      if host_nvidia_gpu_available && docker_nvidia_runtime_available; then
        blue_log "[realsense-rviz] GPU: enabling NVIDIA runtime (--gpus all)"
        DOCKER_RUN_ARGS+=(--gpus all)
      fi
      ;;
    *)
      DOCKER_RUN_ARGS+=(--gpus "$DOCKER_GPUS")
      ;;
  esac
}

host_pulse_socket() {
  local runtime_dir="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
  printf '%s/pulse/native\n' "$runtime_dir"
}

append_audio_args_if_available() {
  local pulse_socket
  local pulse_cookie="$HOME/.config/pulse/cookie"

  case "$DOCKER_AUDIO" in
    ""|none|0|false|off)
      return 0
      ;;
  esac

  if [[ -e /dev/snd ]]; then
    DOCKER_RUN_ARGS+=(--device /dev/snd --group-add audio)
  fi

  pulse_socket="$(host_pulse_socket)"
  if [[ -S "$pulse_socket" ]]; then
    DOCKER_RUN_ARGS+=(
      -e PULSE_SERVER=unix:/tmp/pulse/native
      -v "$pulse_socket:/tmp/pulse/native"
    )
    if [[ -f "$pulse_cookie" ]]; then
      DOCKER_RUN_ARGS+=(-v "$pulse_cookie:/root/.config/pulse/cookie:ro")
    else
      echo "[realsense-rviz] warning: PulseAudio cookie not found: $pulse_cookie" >&2
    fi
  else
    echo "[realsense-rviz] warning: PulseAudio socket not found: $pulse_socket" >&2
    echo "[realsense-rviz] audio PTT will not work in this container." >&2
  fi
}

container_has_nvidia_gpu() {
  local container_id="$1"
  docker exec "$container_id" test -e /dev/nvidia0 >/dev/null 2>&1
}

warn_if_container_missing_nvidia_gpu() {
  local container_id="$1"

  case "$DOCKER_GPUS" in
    ""|none|0|false|off)
      return 0
      ;;
  esac

  if host_nvidia_gpu_available && docker_nvidia_runtime_available && ! container_has_nvidia_gpu "$container_id"; then
    echo "[realsense-rviz] warning: existing '$CONTAINER_NAME' has no NVIDIA GPU devices; rviz2 may fail with GLX."
    echo "[realsense-rviz] restart it with: docker stop $CONTAINER_NAME && ./scripts/docker/run_ros2_container.sh"
  fi
}

warn_if_container_missing_pulseaudio() {
  local container_id="$1"

  case "$DOCKER_AUDIO" in
    ""|none|0|false|off)
      return 0
      ;;
  esac

  if ! docker exec "$container_id" test -S /tmp/pulse/native >/dev/null 2>&1; then
    echo "[realsense-rviz] warning: existing '$CONTAINER_NAME' has no PulseAudio socket mount; audio PTT will fail."
    echo "[realsense-rviz] restart it with: docker stop $CONTAINER_NAME && ./scripts/docker/run_ros2_container.sh"
  fi
}

docker_container_id() {
  docker ps -aq --filter "name=^/${CONTAINER_NAME}$"
}

docker_container_running() {
  local container_id="$1"
  [[ "$(docker inspect -f '{{.State.Running}}' "$container_id" 2>/dev/null || true)" == "true" ]]
}

open_ros_shell_in_container() {
  local container_id="$1"
  local exec_args=(exec)

  if [[ -t 0 && -t 1 ]]; then
    exec_args+=(-it)
  fi

  echo "[realsense-rviz] Docker container '$CONTAINER_NAME' is already running. Opening ROS2 shell."
  warn_if_container_missing_nvidia_gpu "$container_id"
  warn_if_container_missing_pulseaudio "$container_id"
  exec docker "${exec_args[@]}" "$container_id" bash -lc '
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

ros2() {
  if [[ "$#" -ge 2 ]]; then
    case "$1 $2" in
      "topic list"|"topic info"|"topic echo"|"node list"|"service list")
        local arg
        for arg in "$@"; do
          if [[ "$arg" == "--no-daemon" ]]; then
            command ros2 "$@"
            return
          fi
        done
        command ros2 "$1" "$2" --no-daemon "${@:3}"
        return
        ;;
    esac
  fi
  command ros2 "$@"
}

source_setup_file /opt/ros/humble/setup.bash
source_workspace_setup
ensure_realsense_bringup
cd /workspace/omni_kit 2>/dev/null || cd /workspace
export -f ros2
echo "[realsense-rviz] ROS2 shell ready. Try: ros2 launch realsense_bringup monitor_realsense_rviz.launch.py"
exec bash -i
'
}

container_workdir() {
  local host_cwd

  host_cwd="$(pwd -P)"
  if [[ "$host_cwd" == "$REPO_ROOT" ]]; then
    echo "$DOCKER_MOUNT_ROOT"
  elif [[ "$host_cwd" == "$REPO_ROOT/"* ]]; then
    echo "$DOCKER_MOUNT_ROOT/${host_cwd#$REPO_ROOT/}"
  else
    echo "$DOCKER_MOUNT_ROOT/omni_kit"
  fi
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --config-file)
      [[ $# -ge 2 ]] || { echo "[realsense-rviz] missing value for --config-file" >&2; exit 2; }
      CONFIG_FILE="$2"
      shift 2
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "[realsense-rviz] unknown argument: $1" >&2
      usage >&2
      exit 2
      ;;
  esac
done

if ! command -v docker >/dev/null 2>&1; then
  echo "[realsense-rviz] docker command not found." >&2
  exit 1
fi

existing_container_id="$(docker_container_id)"
if [[ -n "$existing_container_id" ]]; then
  if docker_container_running "$existing_container_id"; then
    open_ros_shell_in_container "$existing_container_id"
  fi
  echo "[realsense-rviz] Docker container '$CONTAINER_NAME' already exists but is stopped. Remove it before starting a new one." >&2
  exit 1
fi

if ! docker image inspect "$DOCKER_IMAGE" >/dev/null 2>&1; then
  echo "[realsense-rviz] Docker image not found: $DOCKER_IMAGE" >&2
  echo "[realsense-rviz] Build the unified image first: docker compose -f docker-compose.voice.yml build" >&2
  echo "[realsense-rviz] See scripts/docker/README.md for the Docker flow." >&2
  exit 1
fi

if [[ -z "${DISPLAY:-}" ]]; then
  echo "[realsense-rviz] DISPLAY is empty. Follow scripts/docker/README.md X11 steps before launching the RViz-capable container." >&2
  exit 1
fi

CONFIG_FILE="$(resolve_path "$CONFIG_FILE")"
maybe_log_usb_link_status "$CONFIG_FILE"

DOCKER_RUN_ARGS=(run --rm --name "$CONTAINER_NAME")
if [[ -t 0 && -t 1 ]]; then
  DOCKER_RUN_ARGS+=(-it)
fi
if [[ -n "$DOCKER_NETWORK" ]]; then
  DOCKER_RUN_ARGS+=(--network "$DOCKER_NETWORK")
fi
append_gpu_args_if_available
append_audio_args_if_available

DOCKER_RUN_ARGS+=(
  -e "DISPLAY=$DISPLAY"
  -e "QT_X11_NO_MITSHM=${QT_X11_NO_MITSHM:-1}"
  -v "$REPO_ROOT:$DOCKER_MOUNT_ROOT"
  -w "$(container_workdir)"
)

if [[ -d /tmp/.X11-unix ]]; then
  DOCKER_RUN_ARGS+=(-v /tmp/.X11-unix:/tmp/.X11-unix)
fi
if [[ -n "${XAUTHORITY:-}" && -f "$XAUTHORITY" ]]; then
  DOCKER_RUN_ARGS+=(-e XAUTHORITY=/root/.docker.xauth -v "$XAUTHORITY:/root/.docker.xauth:ro")
fi
if [[ -d /dev/dri ]]; then
  DOCKER_RUN_ARGS+=(--device /dev/dri)
fi

if [[ -z "${ROS_DOMAIN_ID:-}" ]]; then
  dds_domain="$(config_dds_domain "$CONFIG_FILE")"
  if [[ -n "$dds_domain" ]]; then
    export ROS_DOMAIN_ID="$dds_domain"
  fi
fi

append_env_if_set ROS_DOMAIN_ID
append_env_if_set RMW_IMPLEMENTATION
append_env_if_set CYCLONEDDS_URI
append_env_if_set FASTRTPS_DEFAULT_PROFILES_FILE
append_env_or_dotenv_if_set MQTT_USERNAME
append_env_or_dotenv_if_set MQTT_PASSWORD
append_env_or_dotenv_if_set GMS_KEY
append_env_or_dotenv_if_set GMS_BASE_URL
append_env_or_dotenv_if_set GMS_MODEL

container_config_file="$(container_path_for "$CONFIG_FILE")"
register_extra_mount_for "$CONFIG_FILE"
DOCKER_RUN_ARGS+=(-e "REALSENSE_BRIDGE_CONFIG=$container_config_file")
DOCKER_RUN_ARGS+=("${EXTRA_DOCKER_MOUNTS[@]}")

echo "[realsense-rviz] launching Docker image: $DOCKER_IMAGE"
echo "[realsense-rviz] container name: $CONTAINER_NAME"
echo "[realsense-rviz] repo mount: $REPO_ROOT -> $DOCKER_MOUNT_ROOT"

exec docker "${DOCKER_RUN_ARGS[@]}" "$DOCKER_IMAGE" bash -lc '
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

ros2() {
  if [[ "$#" -ge 2 ]]; then
    case "$1 $2" in
      "topic list"|"topic info"|"topic echo"|"node list"|"service list")
        local arg
        for arg in "$@"; do
          if [[ "$arg" == "--no-daemon" ]]; then
            command ros2 "$@"
            return
          fi
        done
        command ros2 "$1" "$2" --no-daemon "${@:3}"
        return
        ;;
    esac
  fi
  command ros2 "$@"
}

source_setup_file /opt/ros/humble/setup.bash
source_workspace_setup
ensure_realsense_bringup
export -f ros2
echo "[realsense-rviz] ROS2 shell ready. Try: ros2 launch realsense_bringup monitor_realsense_rviz.launch.py"
exec bash -i
'
