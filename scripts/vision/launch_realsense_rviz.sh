#!/usr/bin/env bash
#
# RealSense DDS client + RViz wrapper.
#
# 기본 실행:
#   ./scripts/vision/launch_realsense_rviz.sh
#
# 자주 쓰는 실행:
#   ./scripts/vision/launch_realsense_rviz.sh --skip-probe
#   ./scripts/vision/launch_realsense_rviz.sh --no-rviz
#   ./scripts/vision/launch_realsense_rviz.sh --rviz-config /path/to/custom.rviz
#   REALSENSE_RVIZ_USE_DOCKER=0 ./scripts/vision/launch_realsense_rviz.sh
#
# 동작 요약:
# - 기본 RViz preset은 중앙 시각화 영역을 4분할처럼 쓰는
#   realsense_client_split4.rviz 이다.
# - --rviz-config PATH를 주면 기본 preset 대신 해당 RViz preset을 사용한다.
# - Docker 바깥에서 실행하면 voice_robot:dev 컨테이너를 띄워 같은
#   wrapper를 재호출한다. repo 내부 PATH는 /workspace 아래의
#   컨테이너 경로로 변환하고, repo 외부 PATH는 부모 디렉터리를 read-only로
#   추가 mount한 뒤 같은 절대경로로 전달한다.
# - --help는 사용 가능한 옵션과 환경변수를 출력한다.
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd -- "$SCRIPT_DIR/../.." && pwd)"
ROS_WS="$REPO_ROOT/omni_kit"
DEFAULT_CONFIG_FILE="$REPO_ROOT/omni_kit/config/network/realsense_bridge.yaml"
DEFAULT_RVIZ_CONFIG="$REPO_ROOT/omni_kit/src/vision/realsense_bringup/config/realsense_client_split4.rviz"

ORIGINAL_ARGS=("$@")
CONFIG_FILE="${REALSENSE_BRIDGE_CONFIG:-$DEFAULT_CONFIG_FILE}"
RVIZ_CONFIG="$DEFAULT_RVIZ_CONFIG"
RUN_PROBE=1
LAUNCH_RVIZ=true
MONITOR_STREAMS=true
USE_DOCKER="${REALSENSE_RVIZ_USE_DOCKER:-auto}"
DOCKER_IMAGE="${REALSENSE_RVIZ_DOCKER_IMAGE:-voice_robot:dev}"
DOCKER_MOUNT_ROOT="${REALSENSE_RVIZ_DOCKER_MOUNT_ROOT:-/workspace}"
DOCKER_NETWORK="${REALSENSE_RVIZ_DOCKER_NETWORK:-host}"
DOCKER_GPUS="${REALSENSE_RVIZ_DOCKER_GPUS:-auto}"
USB_CHECK="${REALSENSE_RVIZ_USB_CHECK:-1}"
USB_SSH_TIMEOUT_S="${REALSENSE_RVIZ_USB_SSH_TIMEOUT_S:-2}"
CONTAINER_ARGS=()
EXTRA_DOCKER_MOUNTS=()

usage() {
  cat <<'EOF'
Usage: launch_realsense_rviz.sh [options]

RealSense DDS client를 direct probe 후 RViz와 함께 실행한다.
Docker 바깥에서 실행하면 기본적으로 voice_robot:dev 컨테이너를 띄워 같은 wrapper를 재호출한다.
기본 RViz preset은 depth colorized, color image, depth raw, pointcloud를 한 창에서 4분할로 보여준다.

Options:
  --config-file PATH   Bridge config yaml path
  --rviz-config PATH   Override the default split4 RViz preset path
  --skip-probe         Skip verify_dds_device probe
  --no-rviz            Launch client bridge without rviz2
  --no-monitor         Disable image resolution/FPS stream monitor
  -h, --help           Show this help

Environment:
  REALSENSE_RVIZ_USE_DOCKER=auto|1|0        Use Docker from host shell (default: auto)
  REALSENSE_RVIZ_DOCKER_IMAGE=IMAGE         Docker image to run (default: voice_robot:dev)
  REALSENSE_RVIZ_DOCKER_MOUNT_ROOT=PATH     Repo mount path inside Docker (default: /workspace)
  REALSENSE_RVIZ_DOCKER_NETWORK=NETWORK     Docker network mode (default: host)
  REALSENSE_RVIZ_DOCKER_GPUS=auto|all|none  GPU access for Docker (default: auto)
  REALSENSE_RVIZ_USB_CHECK=1|0              Print Jetson RealSense USB2/USB3 status (default: 1)
  REALSENSE_RVIZ_USB_SSH_USER=USER          SSH user for USB status check (default: current user)

Docker path mapping:
  --config-file and --rviz-config paths inside this repo are rewritten under REALSENSE_RVIZ_DOCKER_MOUNT_ROOT.
  Existing paths outside the repo get their parent directory mounted read-only and keep the same absolute path.
EOF
}

resolve_path() {
  python3 - "$1" <<'PY'
from pathlib import Path
import sys

print(Path(sys.argv[1]).expanduser().resolve(strict=False))
PY
}

source_setup() {
  local setup_file="$1"

  set +u
  # shellcheck disable=SC1090
  source "$setup_file"
  set -u
}

red_log() {
  printf '\033[31;1m%s\033[0m\n' "$*"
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
      red_log "[realsense-rviz] USB status: unknown (invalid REALSENSE_RVIZ_USB_CHECK=$USB_CHECK)"
      return 0
      ;;
  esac

  if [[ -n "${REALSENSE_RVIZ_USB_LOGGED:-}" ]]; then
    return 0
  fi
  if ! command -v ssh >/dev/null 2>&1; then
    red_log "[realsense-rviz] USB status: unknown (ssh command not found)"
    return 0
  fi

  resolved_config="$(resolve_path "$config_path")"
  edge_ip="$(config_edge_ip "$resolved_config")"
  if [[ -z "$edge_ip" ]]; then
    red_log "[realsense-rviz] USB status: unknown (edge_device.ip_cidr not found in $resolved_config)"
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
    red_log "[realsense-rviz] USB status: unknown (SSH probe failed: $ssh_target)"
    return 0
  }

  first_line="$(printf '%s\n' "$remote_output" | sed -n '1p')"
  if [[ -z "$first_line" ]]; then
    red_log "[realsense-rviz] USB status: unknown (RealSense USB device not found on $ssh_target)"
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

  red_log "[realsense-rviz] USB connection: $usb_label (${speed:-unknown}M, idProduct=${id_product:-unknown}) - ${product:-RealSense} on $ssh_target"
}

running_in_docker() {
  [[ -n "${REALSENSE_RVIZ_IN_DOCKER:-}" ]] && return 0
  [[ -f /.dockerenv ]] && return 0
  if [[ -r /proc/1/cgroup ]] && grep -qaE '(docker|containerd|kubepods|libpod)' /proc/1/cgroup; then
    return 0
  fi
  return 1
}

should_use_docker() {
  if running_in_docker; then
    return 1
  fi

  case "$USE_DOCKER" in
    auto|"")
      return 0
      ;;
    1|true|yes|on)
      return 0
      ;;
    0|false|no|off)
      return 1
      ;;
    *)
      echo "[realsense-rviz] invalid REALSENSE_RVIZ_USE_DOCKER value: $USE_DOCKER" >&2
      echo "[realsense-rviz] expected one of: auto, 1, 0" >&2
      exit 2
      ;;
  esac
}

add_extra_mount_for_path() {
  local resolved="$1"
  local mount_path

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

  resolved="$(resolve_path "$host_path")"
  add_extra_mount_for_path "$resolved"
}

build_container_args() {
  local mapped_path

  CONTAINER_ARGS=()
  while [[ $# -gt 0 ]]; do
    case "$1" in
      --config-file|--rviz-config)
        [[ $# -ge 2 ]] || { echo "[realsense-rviz] missing value for $1" >&2; exit 2; }
        mapped_path="$(container_path_for "$2")"
        register_extra_mount_for "$2"
        CONTAINER_ARGS+=("$1" "$mapped_path")
        shift 2
        ;;
      *)
        CONTAINER_ARGS+=("$1")
        shift
        ;;
    esac
  done
}

append_env_if_set() {
  local env_name="$1"
  local env_value="${!env_name:-}"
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
        echo "[realsense-rviz] GPU: enabling NVIDIA runtime (--gpus all)"
        DOCKER_RUN_ARGS+=(--gpus all)
      fi
      ;;
    *)
      DOCKER_RUN_ARGS+=(--gpus "$DOCKER_GPUS")
      ;;
  esac
}

launch_in_docker() {
  local host_cwd
  local container_cwd
  local mapped_bridge_config
  local dds_domain
  local docker_script="$DOCKER_MOUNT_ROOT/scripts/vision/launch_realsense_rviz.sh"

  maybe_log_usb_link_status "$CONFIG_FILE"

  if ! command -v docker >/dev/null 2>&1; then
    echo "[realsense-rviz] docker command not found. Install Docker or run with REALSENSE_RVIZ_USE_DOCKER=0 in a sourced ROS shell." >&2
    exit 1
  fi
  if ! docker image inspect "$DOCKER_IMAGE" >/dev/null 2>&1; then
    echo "[realsense-rviz] Docker image not found: $DOCKER_IMAGE" >&2
    echo "[realsense-rviz] Build the unified image first: docker compose -f docker-compose.voice.yml build" >&2
    echo "[realsense-rviz] See scripts/docker/README.md for the Docker flow." >&2
    exit 1
  fi
  if [[ "$LAUNCH_RVIZ" == true && -z "${DISPLAY:-}" ]]; then
    echo "[realsense-rviz] DISPLAY is empty. Follow scripts/docker/README.md X11 steps before launching RViz." >&2
    exit 1
  fi

  build_container_args "${ORIGINAL_ARGS[@]}"

  host_cwd="$(pwd -P)"
  if [[ "$host_cwd" == "$REPO_ROOT" ]]; then
    container_cwd="$DOCKER_MOUNT_ROOT"
  elif [[ "$host_cwd" == "$REPO_ROOT/"* ]]; then
    container_cwd="$DOCKER_MOUNT_ROOT/${host_cwd#$REPO_ROOT/}"
  else
    container_cwd="$DOCKER_MOUNT_ROOT"
  fi

  DOCKER_RUN_ARGS=(run --rm)
  if [[ -t 0 && -t 1 ]]; then
    DOCKER_RUN_ARGS+=(-it)
  fi
  if [[ -n "$DOCKER_NETWORK" ]]; then
    DOCKER_RUN_ARGS+=(--network "$DOCKER_NETWORK")
  fi
  if [[ "$LAUNCH_RVIZ" == true ]]; then
    append_gpu_args_if_available
  fi
  DOCKER_RUN_ARGS+=(
    -e REALSENSE_RVIZ_IN_DOCKER=1
    -e REALSENSE_RVIZ_USB_LOGGED=1
    -e "QT_X11_NO_MITSHM=${QT_X11_NO_MITSHM:-1}"
    -v "$REPO_ROOT:$DOCKER_MOUNT_ROOT"
    -w "$container_cwd"
  )

  if [[ "$LAUNCH_RVIZ" == true && -n "${DISPLAY:-}" ]]; then
    DOCKER_RUN_ARGS+=(-e "DISPLAY=$DISPLAY")
  fi
  if [[ "$LAUNCH_RVIZ" == true && -d /tmp/.X11-unix ]]; then
    DOCKER_RUN_ARGS+=(-v /tmp/.X11-unix:/tmp/.X11-unix)
  fi
  if [[ "$LAUNCH_RVIZ" == true && -n "${XAUTHORITY:-}" && -f "$XAUTHORITY" ]]; then
    DOCKER_RUN_ARGS+=(-e XAUTHORITY=/root/.docker.xauth -v "$XAUTHORITY:/root/.docker.xauth:ro")
  fi
  if [[ "$LAUNCH_RVIZ" == true && -d /dev/dri ]]; then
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
  if [[ -n "${REALSENSE_BRIDGE_CONFIG:-}" ]]; then
    mapped_bridge_config="$(container_path_for "$REALSENSE_BRIDGE_CONFIG")"
    register_extra_mount_for "$REALSENSE_BRIDGE_CONFIG"
    DOCKER_RUN_ARGS+=(-e "REALSENSE_BRIDGE_CONFIG=$mapped_bridge_config")
  fi
  DOCKER_RUN_ARGS+=("${EXTRA_DOCKER_MOUNTS[@]}")

  echo "[realsense-rviz] launching Docker image: $DOCKER_IMAGE"
  echo "[realsense-rviz] repo mount: $REPO_ROOT -> $DOCKER_MOUNT_ROOT"
  exec docker "${DOCKER_RUN_ARGS[@]}" "$DOCKER_IMAGE" bash "$docker_script" "${CONTAINER_ARGS[@]}"
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --config-file)
      [[ $# -ge 2 ]] || { echo "[realsense-rviz] missing value for --config-file" >&2; exit 2; }
      CONFIG_FILE="$2"
      shift 2
      ;;
    --rviz-config)
      [[ $# -ge 2 ]] || { echo "[realsense-rviz] missing value for --rviz-config" >&2; exit 2; }
      RVIZ_CONFIG="$2"
      shift 2
      ;;
    --skip-probe)
      RUN_PROBE=0
      shift
      ;;
    --no-rviz)
      LAUNCH_RVIZ=false
      shift
      ;;
    --no-monitor)
      MONITOR_STREAMS=false
      shift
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

if should_use_docker; then
  launch_in_docker
fi

if [[ -f /opt/ros/humble/setup.bash ]]; then
  source_setup /opt/ros/humble/setup.bash
fi

if ! command -v ros2 >/dev/null 2>&1; then
  echo "[realsense-rviz] ros2 command not found. Run inside the ROS2 container, use the default Docker wrapper, or source a ROS shell with REALSENSE_RVIZ_USE_DOCKER=0." >&2
  exit 1
fi

CONFIG_FILE="$(resolve_path "$CONFIG_FILE")"
if [[ ! -f "$CONFIG_FILE" ]]; then
  echo "[realsense-rviz] config file not found: $CONFIG_FILE" >&2
  exit 1
fi

if [[ -f "$ROS_WS/install/setup.bash" ]]; then
  source_setup "$ROS_WS/install/setup.bash"
elif [[ -f "$ROS_WS/install/local_setup.bash" ]]; then
  source_setup "$ROS_WS/install/local_setup.bash"
else
  echo "[realsense-rviz] built workspace setup not found under $ROS_WS/install. Run colcon build first." >&2
  exit 1
fi

if [[ "$LAUNCH_RVIZ" == true && -z "${DISPLAY:-}" ]]; then
  echo "[realsense-rviz] DISPLAY is empty. Follow scripts/docker/README.md X11 steps before launching RViz." >&2
  exit 1
fi

echo "[realsense-rviz] config: $CONFIG_FILE"
maybe_log_usb_link_status "$CONFIG_FILE"

if [[ -z "${ROS_DOMAIN_ID:-}" ]]; then
  dds_domain="$(config_dds_domain "$CONFIG_FILE")"
  if [[ -n "$dds_domain" ]]; then
    export ROS_DOMAIN_ID="$dds_domain"
  fi
fi
if [[ -n "${ROS_DOMAIN_ID:-}" ]]; then
  echo "[realsense-rviz] ROS_DOMAIN_ID: $ROS_DOMAIN_ID"
fi

if [[ "$RUN_PROBE" -eq 1 ]]; then
  echo "[realsense-rviz] running direct probe"
  ros2 run realsense_bringup verify_dds_device --config-file "$CONFIG_FILE"
fi

LAUNCH_ARGS=(
  realsense_bringup
  rs_client.launch.py
  "config_file:=$CONFIG_FILE"
  "launch_rviz:=$LAUNCH_RVIZ"
  "monitor_streams:=$MONITOR_STREAMS"
)

if [[ -n "$RVIZ_CONFIG" ]]; then
  RVIZ_CONFIG="$(resolve_path "$RVIZ_CONFIG")"
  if [[ ! -f "$RVIZ_CONFIG" ]]; then
    echo "[realsense-rviz] rviz config not found: $RVIZ_CONFIG" >&2
    exit 1
  fi
  echo "[realsense-rviz] rviz config: $RVIZ_CONFIG"
  LAUNCH_ARGS+=("rviz_config:=$RVIZ_CONFIG")
fi

echo "[realsense-rviz] launching rs_client.launch.py"
exec ros2 launch "${LAUNCH_ARGS[@]}"
