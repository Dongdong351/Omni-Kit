#!/usr/bin/env bash
#
# Start the vision waypoint hardware test stack in one tmux window in the
# current tmux session.
#
# This script intentionally keeps each operator-visible process in a separate
# tmux pane so logs are not interleaved. A pane may still invoke a package
# launch file when that launch file is the package's backend selector.
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd -- "$SCRIPT_DIR/../.." && pwd)"

CONTAINER_NAME="voice_robot-dev"
DOCKER_MOUNT_ROOT="/workspace"
WORKSPACE="$DOCKER_MOUNT_ROOT/omni_kit"
DEFAULT_READY_TIMEOUT_S=60

WINDOW_NAME="command_center"
ROBOT_IP="192.168.1.11"
GRIPPER_IP="192.168.1.1"
REALSENSE_CONFIG="$REPO_ROOT/omni_kit/config/network/realsense_bridge.yaml"
HAND_EYE_CONFIG="$REPO_ROOT/omni_kit/private/hand_eye/field_002/verified_sample/hand_eye_calibration.yaml"
DETECTOR_CONFIG="$REPO_ROOT/omni_kit/src/vision/object_detector/config/vision_picking.yaml"
DETECTOR_BACKEND="python"
PNP_CORRECTION_ENABLED="auto"
RVIZ_CONFIG="$REPO_ROOT/omni_kit/src/vision/realsense_bringup/config/realsense_client_split4.rviz"
RUN_XHOST=1
SWITCH_WINDOW=1
MONITOR_DEBUG_GRID=false
MONITOR_GRID_COLS=8
MONITOR_GRID_ROWS=6
MONITOR_GRID_LABELS=true
ENABLE_VOICE_PTT=1
ENABLE_WEB_BRIDGE=1
WEB_BRIDGE_BROKER_HOST="k14s303.p.ssafy.io"
WEB_BRIDGE_BROKER_PORT="443"
WEB_BRIDGE_MQTT_USERNAME="omnikit"
WEB_BRIDGE_MQTT_TRANSPORT="websockets"
WEB_BRIDGE_MQTT_WS_PATH="/mqtt"
WEB_BRIDGE_ROBOT_ID="2019350996"

usage() {
  cat <<'EOF'
Usage: vision_waypoint_test_tmux.sh [options]

Start the full vision waypoint test stack in a single tmux window in the
current tmux session. If the target window already exists in the current
session, it is killed before the new window is created. Run this launcher from
a different tmux window than the target window.

Options:
  --window NAME               tmux window name (default: command_center)
  --session NAME              Deprecated alias for --window
  --robot-ip IP               UR robot IP (default: 192.168.1.11)
  --gripper-ip IP             OnRobot Compute Box IP (default: 192.168.1.1)
  --realsense-config PATH     RealSense bridge YAML in this repo
  --hand-eye-config PATH      hand-eye calibration YAML in this repo
  --detector-config PATH      RGB-D detector YAML in this repo
  --detector-backend BACKEND   Detector backend: python or pcl (default: python)
  --disable-pnp-correction    Disable Python detector solvePnPRansac correction
  --monitor-debug-grid        Draw dashed grid in the RGB-D monitor pane
  --monitor-grid-cols N       RGB-D monitor grid columns (default: 8)
  --monitor-grid-rows N       RGB-D monitor grid rows (default: 6)
  --no-monitor-grid-labels    Hide col,row labels in grid cells
  --voice-ptt                 Add real voice stack and push-to-talk mic pane (default)
  --no-voice-ptt              Do not add real voice stack and push-to-talk mic pane
  --web-bridge                Add web_bridge MQTT pane (default)
  --no-web-bridge             Do not add web_bridge MQTT pane
  --broker-host HOST          web_bridge MQTT broker host (default: k14s303.p.ssafy.io)
  --broker-port PORT          web_bridge MQTT broker port (default: 443)
  --mqtt-username USER        web_bridge MQTT username (default: omnikit)
  --mqtt-transport MODE       web_bridge MQTT transport: tcp or websockets (default: websockets)
  --mqtt-ws-path PATH         web_bridge MQTT websocket path (default: /mqtt)
  --robot-id ID               web_bridge MQTT robot_id (default: 2019350996)
  --voice-mapping-test        Deprecated alias for --voice-ptt
  --voice-mapping-timeout S   Deprecated; accepted for compatibility and ignored
  --no-xhost                  Do not run xhost +si:localuser:root
  --no-switch                 Create the tmux window without switching to it
  --no-attach                 Deprecated alias for --no-switch
  -h, --help                  Show this help

Each execution pane auto-runs once. The recover pane calls /ur5/ext/recover
after ext_control is ready. If a command stops, run it again with Up+Enter,
rerun, or r. The launcher never calls /ur5/ext/move_to_waypoint or
/ur5/ext/run_program automatically. web_bridge reads MQTT_PASSWORD only from
the Docker container environment; no password CLI option is provided.
EOF
}

resolve_path() {
  python3 - "$1" <<'PY'
from pathlib import Path
import sys

print(Path(sys.argv[1]).expanduser().resolve(strict=False))
PY
}

shell_quote() {
  printf "%q" "$1"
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

  echo ""
}

require_repo_visible_file() {
  local label="$1"
  local path="$2"
  local resolved

  case "$path" in
    "$DOCKER_MOUNT_ROOT"|"$DOCKER_MOUNT_ROOT"/*)
      return 0
      ;;
  esac

  resolved="$(resolve_path "$path")"
  if [[ ! -f "$resolved" ]]; then
    echo "[vision-tmux] $label not found: $resolved" >&2
    exit 1
  fi
  if [[ "$resolved" != "$REPO_ROOT" && "$resolved" != "$REPO_ROOT/"* ]]; then
    echo "[vision-tmux] $label must be inside this repo so it is visible in Docker: $resolved" >&2
    exit 1
  fi
}

docker_container_running() {
  [[ "$(docker inspect -f '{{.State.Running}}' "$CONTAINER_NAME" 2>/dev/null || true)" == "true" ]]
}

docker_container_exists() {
  [[ -n "$(docker ps -aq --filter "name=^/${CONTAINER_NAME}$")" ]]
}

choose_log_base_host() {
  local preferred="$REPO_ROOT/omni_kit/log/vision_waypoint_tmux"
  local probe_dir

  if mkdir -p "$preferred" 2>/dev/null; then
    probe_dir="$(mktemp -d "$preferred/.write-test.XXXXXX" 2>/dev/null || true)"
    if [[ -n "$probe_dir" ]]; then
      rmdir "$probe_dir" 2>/dev/null || true
      echo "$preferred"
      return 0
    fi
  fi

  if docker_container_running; then
    docker exec "$CONTAINER_NAME" bash -lc \
      'mkdir -p /workspace/omni_kit/log/vision_waypoint_tmux && chmod -R a+rwX /workspace/omni_kit/log' \
      >/dev/null 2>&1 || true
    if mkdir -p "$preferred" 2>/dev/null; then
      probe_dir="$(mktemp -d "$preferred/.write-test.XXXXXX" 2>/dev/null || true)"
      if [[ -n "$probe_dir" ]]; then
        rmdir "$probe_dir" 2>/dev/null || true
        echo "$preferred"
        return 0
      fi
    fi
  fi

  echo "[vision-tmux] cannot write log directory: $preferred" >&2
  echo "[vision-tmux] fix host permissions, for example:" >&2
  echo "  sudo chown -R \$USER:\$USER $(shell_quote "$REPO_ROOT/omni_kit/log")" >&2
  exit 1
}

prepare_host_log_file() {
  local log_file="$1"
  local log_dir

  log_dir="$(dirname -- "$log_file")"
  mkdir -p "$log_dir"
  touch "$log_file"
  chmod a+rwX "$log_dir" "$log_file" 2>/dev/null || true
}

pipe_ready_marker_for() {
  local pane_name="$1"
  echo "$LOG_ROOT_HOST/.pipe_ready_$pane_name"
}

pane_log_host_for() {
  local pane_name="$1"

  case "$pane_name" in
    build|container_shell)
      echo "$LOG_ROOT_HOST/setup/$pane_name.log"
      ;;
    ur_driver|moveit_pilz|ext_control|recover|onrobot_node|gripper_service)
      echo "$LOG_ROOT_HOST/robot/$pane_name.log"
      ;;
    voice_stack|audio_ptt)
      echo "$LOG_ROOT_HOST/voice/$pane_name.log"
      ;;
    web_bridge)
      echo "$LOG_ROOT_HOST/web/$pane_name.log"
      ;;
    *)
      echo "$LOG_ROOT_HOST/vision/$pane_name.log"
      ;;
  esac
}

pane_command() {
  local pane_name="$1"
  printf 'bash %q' "$PANE_COMMAND_DIR/$pane_name.host.sh"
}

write_host_launcher_header() {
  local output="$1"
  local pane_name="$2"
  local pane_log="$3"
  local pipe_ready_marker="$LOG_ROOT_HOST/.pipe_ready_$pane_name"

  prepare_host_log_file "$pane_log"
  cat > "$output" <<EOF
#!/usr/bin/env bash
set +e

PANE_NAME=$(shell_quote "$pane_name")
PANE_LOG=$(shell_quote "$pane_log")
CONTAINER_NAME=$(shell_quote "$CONTAINER_NAME")
PIPE_READY_MARKER=$(shell_quote "$pipe_ready_marker")

red() {
  printf '\\033[31;1m%s\\033[0m\\n' "\$*"
}

info() {
  printf '[%s] %s\\n' "\$PANE_NAME" "\$*"
}

error() {
  local message="[ERROR] [\$PANE_NAME] \$*"
  red "\$message"
  mkdir -p "\$(dirname -- "\$PANE_LOG")"
  printf '%s\\n' "\$message" >> "\$PANE_LOG"
}

wait_for_pipe() {
  info "waiting for tmux log pipe..."
  until [[ -f "\$PIPE_READY_MARKER" ]]; do
    sleep 0.1
  done
  info "tmux log pipe is ready: \$PANE_LOG"
}

wait_for_container() {
  info "waiting for Docker container \$CONTAINER_NAME..."
  until [[ "\$(docker inspect -f '{{.State.Running}}' "\$CONTAINER_NAME" 2>/dev/null || true)" == "true" ]]; do
    sleep 1
  done
  info "Docker container \$CONTAINER_NAME is running."
}
EOF
}

write_container_rcfile_header() {
  local output="$1"
  local pane_name="$2"
  local pane_log="$3"
  local ros_log_dir="$4"

  cat > "$output" <<EOF
# Generated by vision_waypoint_test_tmux.sh.
set +e

PANE_NAME=$(shell_quote "$pane_name")
PANE_LOG=$(shell_quote "$pane_log")
WORKSPACE=$(shell_quote "$WORKSPACE")
ROS_LOG_DIR_VALUE=$(shell_quote "$ros_log_dir")
BUILD_SUCCESS_MARKER=$(shell_quote "$BUILD_SUCCESS_CONTAINER")
BUILD_FAIL_MARKER=$(shell_quote "$BUILD_FAIL_CONTAINER")
DEFAULT_READY_TIMEOUT_S=$DEFAULT_READY_TIMEOUT_S

red() {
  printf '\\033[31;1m%s\\033[0m\\n' "\$*"
}

info() {
  printf '[%s] %s\\n' "\$PANE_NAME" "\$*"
}

error() {
  local message="[ERROR] [\$PANE_NAME] \$*"
  red "\$message"
  mkdir -p "\$(dirname -- "\$PANE_LOG")"
  printf '%s\\n' "\$message" >> "\$PANE_LOG"
}

source_setup_file() {
  local setup_file="\$1"
  local restore_nounset=0

  case \$- in
    *u*)
      restore_nounset=1
      set +u
      ;;
  esac
  # shellcheck disable=SC1090
  source "\$setup_file"
  local status=\$?
  if [[ "\$restore_nounset" -eq 1 ]]; then
    set -u
  fi
  return "\$status"
}

prepare_pane_runtime() {
  mkdir -p "\$(dirname -- "\$PANE_LOG")" "\$ROS_LOG_DIR_VALUE"
  chmod a+rwX "\$(dirname -- "\$PANE_LOG")" "\$ROS_LOG_DIR_VALUE" 2>/dev/null || true
  export ROS_LOG_DIR="\$ROS_LOG_DIR_VALUE"
  cd "\$WORKSPACE" 2>/dev/null || {
    error "workspace not found: \$WORKSPACE"
    return 1
  }
}

source_ros_environment() {
  local require_workspace_setup="\${1:-1}"
  local use_workspace_setup="\${2:-1}"

  source_setup_file /opt/ros/humble/setup.bash || {
    error "ROS setup not found: /opt/ros/humble/setup.bash"
    return 1
  }

  if [[ -f /opt/voice_robot_ws/omni_kit/install/setup.bash ]]; then
    source_setup_file /opt/voice_robot_ws/omni_kit/install/setup.bash || return 1
  else
    error "image underlay setup not found under /opt/voice_robot_ws/omni_kit/install"
    return 1
  fi

  if [[ "\$use_workspace_setup" != "1" ]]; then
    return 0
  fi

  if [[ -f "\$WORKSPACE/install/setup.bash" ]]; then
    source_setup_file "\$WORKSPACE/install/setup.bash" || return 1
  elif [[ -f "\$WORKSPACE/install/local_setup.bash" ]]; then
    source_setup_file "\$WORKSPACE/install/local_setup.bash" || return 1
  elif [[ "\$require_workspace_setup" == "1" ]]; then
    error "workspace setup not found under \$WORKSPACE/install"
    return 1
  else
    info "workspace setup not found under \$WORKSPACE/install; build pane will create it."
  fi
}

ros2() {
  if [[ "\$#" -ge 2 ]]; then
    case "\$1 \$2" in
      "topic list"|"topic info"|"topic echo"|"node list"|"service list")
        local arg
        for arg in "\$@"; do
          if [[ "\$arg" == "--no-daemon" ]]; then
            command ros2 "\$@"
            return
          fi
        done
        command ros2 "\$1" "\$2" --no-daemon "\${@:3}"
        return
        ;;
    esac
  fi
  command ros2 "\$@"
}

wait_for_marker() {
  local marker="\$1"
  local label="\$2"
  local timeout_s="\${3:-\$DEFAULT_READY_TIMEOUT_S}"
  local waited=0

  info "waiting for \$label..."
  until [[ -f "\$marker" ]]; do
    if [[ "\$waited" -ge "\$timeout_s" ]]; then
      error "timeout waiting for \$label"
      return 1
    fi
    sleep 1
    waited=\$((waited + 1))
  done
  info "\$label is ready."
  return 0
}

wait_for_build() {
  info "waiting for colcon build..."
  until [[ -f "\$BUILD_SUCCESS_MARKER" || -f "\$BUILD_FAIL_MARKER" ]]; do
    sleep 1
  done
  if [[ -f "\$BUILD_FAIL_MARKER" ]]; then
    error "colcon build failed. Check the build pane and build log."
    return 1
  fi
  info "colcon build succeeded."
  return 0
}

ros_check() {
  local label="\$1"
  local timeout_s="\$2"
  local command="\$3"
  local deadline
  local now
  local remaining_s
  local attempt_timeout_s

  info "waiting for \$label..."
  deadline=\$(( \$(date +%s) + timeout_s ))
  while true; do
    now=\$(date +%s)
    if [[ "\$now" -ge "\$deadline" ]]; then
      break
    fi

    remaining_s=\$((deadline - now))
    attempt_timeout_s="\$remaining_s"
    if [[ "\$attempt_timeout_s" -gt 5 ]]; then
      attempt_timeout_s=5
    fi

    if timeout "\$attempt_timeout_s" bash -c "\$command" >/dev/null 2>&1; then
      info "\$label is ready."
      return 0
    fi
    sleep 1
  done

  error "timeout waiting for \$label"
  return 1
}
EOF
}

write_container_exec_launcher() {
  local pane_name="$1"
  local runner="$2"
  local rcfile_container="$3"
  local log_file="$4"

  write_host_launcher_header "$runner" "$pane_name" "$log_file"
  cat >> "$runner" <<EOF

wait_for_pipe
wait_for_container
info "opening ROS2-ready Docker pane"
docker exec -it "\$CONTAINER_NAME" bash --rcfile $(shell_quote "$rcfile_container") -i
status=\$?
if [[ "\$status" -ne 0 ]]; then
  error "docker pane exited with status \$status"
else
  info "docker pane exited with status 0"
fi
exec bash -i
EOF
  chmod +x "$runner"
}

write_build_runner() {
  local runner="$PANE_COMMAND_DIR/build.host.sh"
  local rcfile="$PANE_COMMAND_DIR/build.container.bashrc"
  local rcfile_container="$LOG_ROOT_CONTAINER/pane_commands/build.container.bashrc"
  local log_file="$LOG_ROOT_HOST/setup/build.log"
  local log_file_container="$LOG_ROOT_CONTAINER/setup/build.log"
  local ros_log_container="$ROS_LOG_ROOT_CONTAINER/build"
  local latest_container="$LOG_ROOT_BASE_CONTAINER/latest"
  local detector_build_packages=""
  local voice_build_packages=""
  local web_bridge_build_packages=""
  local pcl_dependency_check_enabled=0
  local web_bridge_dependency_check_enabled=0

  if [[ "$DETECTOR_BACKEND" == "pcl" ]]; then
    detector_build_packages=$' \\\n    pcl_object_detector'
    pcl_dependency_check_enabled=1
  fi
  if [[ "$ENABLE_VOICE_PTT" -eq 1 ]]; then
    voice_build_packages=$' \\\n    ur5_voice_app'
  fi
  if [[ "$ENABLE_WEB_BRIDGE" -eq 1 ]]; then
    web_bridge_build_packages=$' \\\n    web_bridge'
    web_bridge_dependency_check_enabled=1
  fi

  write_container_rcfile_header "$rcfile" "build" "$log_file_container" "$ros_log_container"
  cat >> "$rcfile" <<EOF

vision_build() {
  prepare_pane_runtime || return 1
  source_ros_environment 0 0 || return 1
  ln -sfn $(shell_quote "$LOG_ROOT_CONTAINER") $(shell_quote "$latest_container")
  rm -f $(shell_quote "$BUILD_SUCCESS_CONTAINER") $(shell_quote "$BUILD_FAIL_CONTAINER")

  missing_underlay=0
  for package_name in onrobot_driver onrobot_msgs ur_robot_driver; do
    ros2 pkg prefix "\$package_name" || missing_underlay=1
  done
  if [[ "\$missing_underlay" -ne 0 ]]; then
    echo "[ERROR] [build] voice_robot:dev does not contain required external ROS packages." >&2
    echo "[ERROR] [build] rebuild voice_robot:dev using docs/DOCKER_INTEGRATION.md:" >&2
    echo "  docker build --no-cache -t voice_robot:clean-candidate ." >&2
    echo "  docker tag voice_robot:clean-candidate voice_robot:dev" >&2
    echo "  docker compose -f docker-compose.voice.yml up -d --force-recreate" >&2
    touch $(shell_quote "$BUILD_FAIL_CONTAINER")
    return 1
  fi

  if [[ "$web_bridge_dependency_check_enabled" -eq 1 ]]; then
    if ! python3 -c 'import paho.mqtt.client' >/dev/null 2>&1; then
      echo "[ERROR] [build] missing Python dependency: paho.mqtt.client" >&2
      echo "[ERROR] [build] web_bridge requires paho-mqtt in voice_robot:dev." >&2
      echo "[ERROR] [build] this launcher does not pip install into the running container." >&2
      echo "[ERROR] [build] rebuild voice_robot:dev using docs/DOCKER_INTEGRATION.md, then restart the container." >&2
      touch $(shell_quote "$BUILD_FAIL_CONTAINER")
      return 1
    fi
  fi

  if [[ "$pcl_dependency_check_enabled" -eq 1 ]]; then
    missing_pcl_deps=0
    for deb_package in ros-humble-pcl-conversions ros-humble-pcl-ros libpcl-dev libyaml-cpp-dev; do
      if ! dpkg-query -W -f='\${Status}' "\$deb_package" 2>/dev/null | grep -q "install ok installed"; then
        echo "[ERROR] [build] missing PCL dependency: \$deb_package" >&2
        missing_pcl_deps=1
      fi
    done
    if [[ "\$missing_pcl_deps" -ne 0 ]]; then
      echo "[ERROR] [build] --detector-backend pcl requires PCL packages in voice_robot-dev." >&2
      if [[ "\$(id -u)" -ne 0 ]]; then
        echo "[ERROR] [build] cannot auto-install PCL deps because this container user is not root." >&2
        echo "[ERROR] [build] run from a host terminal:" >&2
        echo "  docker exec $(shell_quote "$CONTAINER_NAME") bash -lc 'apt-get update && apt-get install -y --no-install-recommends ros-humble-pcl-conversions ros-humble-pcl-ros libpcl-dev libyaml-cpp-dev'" >&2
        echo "[ERROR] [build] persistent fix: rebuild voice_robot:dev from the current Dockerfile." >&2
        touch $(shell_quote "$BUILD_FAIL_CONTAINER")
        return 1
      fi

      echo "[build] installing missing PCL deps in this running container..." >&2
      export DEBIAN_FRONTEND=noninteractive
      if ! apt-get update || ! apt-get install -y --no-install-recommends ros-humble-pcl-conversions ros-humble-pcl-ros libpcl-dev libyaml-cpp-dev; then
        echo "[ERROR] [build] auto-install of PCL deps failed." >&2
        echo "[ERROR] [build] persistent fix: rebuild voice_robot:dev from the current Dockerfile." >&2
        touch $(shell_quote "$BUILD_FAIL_CONTAINER")
        return 1
      fi

      missing_pcl_deps=0
      for deb_package in ros-humble-pcl-conversions ros-humble-pcl-ros libpcl-dev libyaml-cpp-dev; do
        if ! dpkg-query -W -f='\${Status}' "\$deb_package" 2>/dev/null | grep -q "install ok installed"; then
          echo "[ERROR] [build] PCL dependency still missing after install: \$deb_package" >&2
          missing_pcl_deps=1
        fi
      done
      if [[ "\$missing_pcl_deps" -ne 0 ]]; then
        touch $(shell_quote "$BUILD_FAIL_CONTAINER")
        return 1
      fi
      echo "[build] PCL deps installed. Persistent fix: rebuild voice_robot:dev from the current Dockerfile." >&2
    fi
  fi

  colcon build --symlink-install --packages-up-to \
    voice_robot_interfaces \
    ur5_ext_control \
    onrobot_gripper_service \
    realsense_bringup \
    object_detector$detector_build_packages$voice_build_packages$web_bridge_build_packages
  local status=\$?
  if [[ "\$status" -eq 0 ]]; then
    touch $(shell_quote "$BUILD_SUCCESS_CONTAINER")
    info "success marker: $(shell_quote "$BUILD_SUCCESS_CONTAINER")"
  else
    touch $(shell_quote "$BUILD_FAIL_CONTAINER")
    error "fail marker: $(shell_quote "$BUILD_FAIL_CONTAINER")"
  fi
  return "\$status"
}

rerun() {
  history -s vision_build
  vision_build
}

r() {
  history -s vision_build
  vision_build
}

history -s vision_build

if [[ "\${VISION_TMUX_AUTORAN_build:-0}" != "1" ]]; then
  export VISION_TMUX_AUTORAN_build=1
  vision_build
fi
EOF
  write_container_exec_launcher "build" "$runner" "$rcfile_container" "$log_file"
}

write_container_runner() {
  local runner="$PANE_COMMAND_DIR/container_shell.host.sh"
  local log_file="$LOG_ROOT_HOST/setup/container_shell.log"

  write_host_launcher_header "$runner" "container_shell" "$log_file"
  cat >> "$runner" <<EOF

wait_for_pipe
info "opening ROS2-ready Docker shell"
$(shell_quote "$REPO_ROOT/scripts/docker/run_ros2_container.sh") --config-file $(shell_quote "$REALSENSE_CONFIG")
status=\$?
if [[ "\$status" -ne 0 ]]; then
  error "container shell exited with status \$status"
else
  info "container shell exited with status 0"
fi
exec bash -i
EOF
  chmod +x "$runner"
}

write_node_runner() {
  local category="$1"
  local pane_name="$2"
  local container_command="$3"
  local precheck="$4"
  local runner="$PANE_COMMAND_DIR/$pane_name.host.sh"
  local rcfile="$PANE_COMMAND_DIR/$pane_name.container.bashrc"
  local rcfile_container="$LOG_ROOT_CONTAINER/pane_commands/$pane_name.container.bashrc"
  local log_file="$LOG_ROOT_HOST/$category/$pane_name.log"
  local log_file_container="$LOG_ROOT_CONTAINER/$category/$pane_name.log"
  local ros_log_container="$ROS_LOG_ROOT_CONTAINER/$pane_name"
  local start_marker_container="$LOG_ROOT_CONTAINER/.started_$pane_name"

  write_container_rcfile_header "$rcfile" "$pane_name" "$log_file_container" "$ros_log_container"
  cat >> "$rcfile" <<EOF

VISION_TMUX_COMMAND=$(shell_quote "$container_command")
START_MARKER=$(shell_quote "$start_marker_container")

run_command_only() {
  info "log file: \$PANE_LOG"
  info "command: \$VISION_TMUX_COMMAND"
  history -s "\$VISION_TMUX_COMMAND"
  eval "\$VISION_TMUX_COMMAND"
  local status=\$?
  if [[ "\$status" -ne 0 ]]; then
    error "command exited with status \$status"
  else
    info "command exited with status 0"
  fi
  return "\$status"
}

auto_run_pane() {
  prepare_pane_runtime || return 1
  wait_for_build || return 1
  source_ros_environment 1 || return 1

$precheck

  touch "\$START_MARKER"
  run_command_only
}

rerun() {
  run_command_only
}

r() {
  run_command_only
}

if [[ "\${VISION_TMUX_AUTORAN_$pane_name:-0}" != "1" ]]; then
  export VISION_TMUX_AUTORAN_$pane_name=1
  auto_run_pane
fi
EOF
  write_container_exec_launcher "$pane_name" "$runner" "$rcfile_container" "$log_file"
}

write_recover_runner() {
  local category="$1"
  local pane_name="$2"
  local precheck="$3"
  local runner="$PANE_COMMAND_DIR/$pane_name.host.sh"
  local rcfile="$PANE_COMMAND_DIR/$pane_name.container.bashrc"
  local rcfile_container="$LOG_ROOT_CONTAINER/pane_commands/$pane_name.container.bashrc"
  local log_file="$LOG_ROOT_HOST/$category/$pane_name.log"
  local log_file_container="$LOG_ROOT_CONTAINER/$category/$pane_name.log"
  local ros_log_container="$ROS_LOG_ROOT_CONTAINER/$pane_name"
  local start_marker_container="$LOG_ROOT_CONTAINER/.started_$pane_name"

  write_container_rcfile_header "$rcfile" "$pane_name" "$log_file_container" "$ros_log_container"
  cat >> "$rcfile" <<EOF

START_MARKER=$(shell_quote "$start_marker_container")

vision_recover() {
  local tmp
  local status

  tmp="\$(mktemp)"
  ros2 service call /ur5/ext/recover std_srvs/srv/Trigger "{}" 2>&1 | tee "\$tmp"
  status=\${PIPESTATUS[0]}
  if [[ "\$status" -ne 0 ]]; then
    rm -f "\$tmp"
    error "recover service call exited with status \$status"
    return "\$status"
  fi
  if grep -Eq "success[=:][[:space:]]*[Tt]rue" "\$tmp"; then
    rm -f "\$tmp"
    info "recover response reported success=true"
    return 0
  fi
  rm -f "\$tmp"
  error "recover response did not report success=true"
  return 1
}

auto_run_pane() {
  prepare_pane_runtime || return 1
  wait_for_build || return 1
  source_ros_environment 1 || return 1

$precheck

  touch "\$START_MARKER"
  info "log file: \$PANE_LOG"
  info "command: vision_recover"
  history -s vision_recover
  vision_recover
}

rerun() {
  info "log file: \$PANE_LOG"
  info "command: vision_recover"
  history -s vision_recover
  vision_recover
}

r() {
  info "log file: \$PANE_LOG"
  info "command: vision_recover"
  history -s vision_recover
  vision_recover
}

if [[ "\${VISION_TMUX_AUTORAN_$pane_name:-0}" != "1" ]]; then
  export VISION_TMUX_AUTORAN_$pane_name=1
  auto_run_pane
fi
EOF
  write_container_exec_launcher "$pane_name" "$runner" "$rcfile_container" "$log_file"
}

write_audio_ptt_runner() {
  local category="voice"
  local pane_name="audio_ptt"
  local runner="$PANE_COMMAND_DIR/$pane_name.host.sh"
  local rcfile="$PANE_COMMAND_DIR/$pane_name.container.bashrc"
  local rcfile_container="$LOG_ROOT_CONTAINER/pane_commands/$pane_name.container.bashrc"
  local log_file="$LOG_ROOT_HOST/$category/$pane_name.log"
  local log_file_container="$LOG_ROOT_CONTAINER/$category/$pane_name.log"
  local ros_log_container="$ROS_LOG_ROOT_CONTAINER/$pane_name"
  local start_marker_container="$LOG_ROOT_CONTAINER/.started_$pane_name"

  write_container_rcfile_header "$rcfile" "$pane_name" "$log_file_container" "$ros_log_container"
  cat >> "$rcfile" <<EOF

START_MARKER=$(shell_quote "$start_marker_container")

check_audio_passthrough() {
  if [[ ! -S /tmp/pulse/native ]]; then
    error "PulseAudio socket is not mounted at /tmp/pulse/native; audio PTT cannot record."
    error "restart container: docker stop $CONTAINER_NAME && ./scripts/docker/run_ros2_container.sh"
    return 1
  fi
  if ! pactl info >/dev/null 2>&1; then
    error "PulseAudio connection failed inside container; audio PTT cannot record."
    error "restart container: docker stop $CONTAINER_NAME && ./scripts/docker/run_ros2_container.sh"
    return 1
  fi
}

audio_ptt_loop() {
  local status

  prepare_pane_runtime || return 1
  wait_for_build || return 1
  source_ros_environment 1 || return 1
  check_audio_passthrough || return 1

  wait_for_marker $(shell_quote "$LOG_ROOT_CONTAINER/.started_voice_stack") "voice_stack start marker" || return 1
  ros_check "/stt_node node" 120 "ros2 node list --no-daemon | grep -x /stt_node" || return 1
  ros_check "/audio/utterance subscriber" 600 "ros2 topic info /audio/utterance --no-daemon | grep -Eq 'Subscription count:[[:space:]]*[1-9]'" || return 1

  touch "\$START_MARKER"
  info "log file: \$PANE_LOG"
  info "real PTT mode: Enter starts recording, Enter stops and publishes /audio/utterance"
  info "first STT model load can take several minutes before this prompt appears"
  info "voice_stack uses real tool clients; confirmed motion commands can move the robot"

  while true; do
    info "starting one push-to-talk utterance..."
    ros2 run stt_node audio_stub --mic
    status=\$?
    if [[ "\$status" -eq 2 ]]; then
      error "audio_stub captured 0 samples; nothing was published. Check PulseAudio/mic input and retry."
      continue
    fi
    if [[ "\$status" -ne 0 ]]; then
      error "audio_stub --mic exited with status \$status"
      return "\$status"
    fi
    info "utterance published. Press Enter again when audio_stub prompts for the next recording."
  done
}

rerun() {
  history -s audio_ptt_loop
  audio_ptt_loop
}

r() {
  history -s audio_ptt_loop
  audio_ptt_loop
}

history -s audio_ptt_loop

if [[ "\${VISION_TMUX_AUTORAN_$pane_name:-0}" != "1" ]]; then
  export VISION_TMUX_AUTORAN_$pane_name=1
  audio_ptt_loop
fi
EOF
  write_container_exec_launcher "$pane_name" "$runner" "$rcfile_container" "$log_file"
}

precheck_wait_marker() {
  local pane_name="$1"
  local label="$2"
  cat <<EOF
  wait_for_marker $(shell_quote "$LOG_ROOT_CONTAINER/.started_$pane_name") $(shell_quote "$label") || return 1
EOF
}

precheck_ros_check() {
  local label="$1"
  local command="$2"
  local timeout_s="${3:-$DEFAULT_READY_TIMEOUT_S}"
  cat <<EOF
  ros_check $(shell_quote "$label") $timeout_s $(shell_quote "$command") || return 1
EOF
}

make_tmux_command() {
  local pane_name="$1"
  pane_command "$pane_name"
}

set_pane_title() {
  local pane_id="$1"
  local title="$2"
  tmux select-pane -t "$pane_id" -T "$title"
}

attach_pane_pipe() {
  local pane_id="$1"
  local pane_name="$2"
  local log_file
  local ready_marker

  log_file="$(pane_log_host_for "$pane_name")"
  ready_marker="$(pipe_ready_marker_for "$pane_name")"
  prepare_host_log_file "$log_file"
  tmux pipe-pane -o -t "$pane_id" "cat >> $(shell_quote "$log_file")"
  touch "$ready_marker"
}

split_row_into_four() {
  local pane1="$1"
  local name2="$2"
  local name3="$3"
  local name4="$4"
  local pane2
  local pane3
  local pane4

  pane2="$(tmux split-window -h -p 75 -t "$pane1" -d -P -F '#{pane_id}' "$(make_tmux_command "$name2")")"
  set_pane_title "$pane2" "$name2"
  attach_pane_pipe "$pane2" "$name2"
  pane3="$(tmux split-window -h -p 66 -t "$pane2" -d -P -F '#{pane_id}' "$(make_tmux_command "$name3")")"
  set_pane_title "$pane3" "$name3"
  attach_pane_pipe "$pane3" "$name3"
  pane4="$(tmux split-window -h -p 50 -t "$pane3" -d -P -F '#{pane_id}' "$(make_tmux_command "$name4")")"
  set_pane_title "$pane4" "$name4"
  attach_pane_pipe "$pane4" "$name4"
}

split_row_into_three() {
  local pane1="$1"
  local name2="$2"
  local name3="$3"
  local pane2
  local pane3

  pane2="$(tmux split-window -h -p 66 -t "$pane1" -d -P -F '#{pane_id}' "$(make_tmux_command "$name2")")"
  set_pane_title "$pane2" "$name2"
  attach_pane_pipe "$pane2" "$name2"
  pane3="$(tmux split-window -h -p 50 -t "$pane2" -d -P -F '#{pane_id}' "$(make_tmux_command "$name3")")"
  set_pane_title "$pane3" "$name3"
  attach_pane_pipe "$pane3" "$name3"
}

split_row_into_two() {
  local pane1="$1"
  local name2="$2"
  local pane2

  pane2="$(tmux split-window -h -p 50 -t "$pane1" -d -P -F '#{pane_id}' "$(make_tmux_command "$name2")")"
  set_pane_title "$pane2" "$name2"
  attach_pane_pipe "$pane2" "$name2"
}

kill_existing_target_windows() {
  local session_name="$1"
  local window_name="$2"
  local window_id
  local existing_name
  local killed=0

  while IFS=$'\t' read -r window_id existing_name; do
    if [[ "$existing_name" == "$window_name" ]]; then
      tmux kill-window -t "$window_id"
      killed=1
    fi
  done < <(tmux list-windows -t "$session_name" -F '#{window_id}	#{window_name}')

  if [[ "$killed" -eq 1 ]]; then
    echo "[vision-tmux] killed existing tmux window(s): $window_name"
  fi
}

cleanup_existing_container_stack() {
  if ! docker_container_running; then
    return 0
  fi

  echo "[vision-tmux] cleaning stale processes in Docker container: $CONTAINER_NAME"
  docker exec "$CONTAINER_NAME" bash -s -- \
    "$ROBOT_IP" \
    "$GRIPPER_IP" \
    "$REALSENSE_CONFIG_CONTAINER" \
    "$HAND_EYE_CONFIG_CONTAINER" \
    "$DETECTOR_CONFIG_CONTAINER" \
    "$RVIZ_CONFIG_CONTAINER" <<'CLEANUP'
set +e

robot_ip="$1"
gripper_ip="$2"
realsense_config="$3"
hand_eye_config="$4"
detector_config="$5"
rviz_config="$6"

patterns=(
  "ros2 launch ur_robot_driver ur_control.launch.py ur_type:=ur5 robot_ip:=${robot_ip}"
  "ros2 launch ur5_ext_control moveit_pilz.launch.py ur_type:=ur5"
  "ros2 run ur5_ext_control ext_control_node"
  "ros2 run onrobot_driver onrobot_node --ros-args -p robot_ip:=${gripper_ip}"
  "ros2 run onrobot_gripper_service gripper_service_node --ros-args -p service_name:=/ur5/set_gripper"
  "ros2 run realsense_bringup rs_client_bridge --config-file ${realsense_config}"
  "ros2 run object_detector publish_hand_eye_tf --config-file ${hand_eye_config}"
  "ros2 run realsense_bringup monitor_image_streams --config-file ${realsense_config}"
  "rviz2 -d ${rviz_config}"
  "ros2 launch object_detector rgbd_box_detector.launch.py config_file:=${detector_config}"
  "ros2 run object_detector rgbd_box_monitor --ros-args -p config_file:=${detector_config}"
  "ros2 launch ur5_voice_app voice_stack.launch.py"
  "ros2 run stt_node audio_stub --mic"
  "ros2 launch web_bridge web_bridge.launch.py"
  "web_bridge_node"
  "pcl_box_detector --ros-args -r __node:=pcl_box_detector"
  "rgbd_box_detector --ros-args -r __node:=rgbd_box_detector"
  "rgbd_box_monitor --ros-args -p config_file:=${detector_config}"
)

kill_patterns() {
  local signal="$1"
  local pattern
  local pids

  for pattern in "${patterns[@]}"; do
    pids="$(pgrep -f -- "$pattern" || true)"
    if [[ -z "$pids" ]]; then
      continue
    fi
    echo "[vision-tmux] ${signal} stale process pattern: ${pattern}"
    pkill "-${signal}" -f -- "$pattern" >/dev/null 2>&1 || true
  done
}

kill_patterns TERM
sleep 1
kill_patterns KILL
CLEANUP
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --window)
      [[ $# -ge 2 ]] || { echo "[vision-tmux] missing value for --window" >&2; exit 2; }
      WINDOW_NAME="$2"
      shift 2
      ;;
    --session)
      [[ $# -ge 2 ]] || { echo "[vision-tmux] missing value for --session" >&2; exit 2; }
      echo "[vision-tmux] warning: --session is deprecated; using value as --window" >&2
      WINDOW_NAME="$2"
      shift 2
      ;;
    --robot-ip)
      [[ $# -ge 2 ]] || { echo "[vision-tmux] missing value for --robot-ip" >&2; exit 2; }
      ROBOT_IP="$2"
      shift 2
      ;;
    --gripper-ip)
      [[ $# -ge 2 ]] || { echo "[vision-tmux] missing value for --gripper-ip" >&2; exit 2; }
      GRIPPER_IP="$2"
      shift 2
      ;;
    --realsense-config)
      [[ $# -ge 2 ]] || { echo "[vision-tmux] missing value for --realsense-config" >&2; exit 2; }
      REALSENSE_CONFIG="$2"
      shift 2
      ;;
    --hand-eye-config)
      [[ $# -ge 2 ]] || { echo "[vision-tmux] missing value for --hand-eye-config" >&2; exit 2; }
      HAND_EYE_CONFIG="$2"
      shift 2
      ;;
    --detector-config)
      [[ $# -ge 2 ]] || { echo "[vision-tmux] missing value for --detector-config" >&2; exit 2; }
      DETECTOR_CONFIG="$2"
      shift 2
      ;;
    --detector-backend)
      [[ $# -ge 2 ]] || { echo "[vision-tmux] missing value for --detector-backend" >&2; exit 2; }
      DETECTOR_BACKEND="$2"
      shift 2
      ;;
    --disable-pnp-correction)
      PNP_CORRECTION_ENABLED=false
      shift
      ;;
    --monitor-debug-grid)
      MONITOR_DEBUG_GRID=true
      shift
      ;;
    --monitor-grid-cols)
      [[ $# -ge 2 ]] || { echo "[vision-tmux] missing value for --monitor-grid-cols" >&2; exit 2; }
      MONITOR_GRID_COLS="$2"
      shift 2
      ;;
    --monitor-grid-rows)
      [[ $# -ge 2 ]] || { echo "[vision-tmux] missing value for --monitor-grid-rows" >&2; exit 2; }
      MONITOR_GRID_ROWS="$2"
      shift 2
      ;;
    --no-monitor-grid-labels)
      MONITOR_GRID_LABELS=false
      shift
      ;;
    --voice-ptt)
      ENABLE_VOICE_PTT=1
      shift
      ;;
    --no-voice-ptt)
      ENABLE_VOICE_PTT=0
      shift
      ;;
    --web-bridge)
      ENABLE_WEB_BRIDGE=1
      shift
      ;;
    --no-web-bridge)
      ENABLE_WEB_BRIDGE=0
      shift
      ;;
    --broker-host)
      [[ $# -ge 2 ]] || { echo "[vision-tmux] missing value for --broker-host" >&2; exit 2; }
      WEB_BRIDGE_BROKER_HOST="$2"
      shift 2
      ;;
    --broker-port)
      [[ $# -ge 2 ]] || { echo "[vision-tmux] missing value for --broker-port" >&2; exit 2; }
      WEB_BRIDGE_BROKER_PORT="$2"
      shift 2
      ;;
    --mqtt-username)
      [[ $# -ge 2 ]] || { echo "[vision-tmux] missing value for --mqtt-username" >&2; exit 2; }
      WEB_BRIDGE_MQTT_USERNAME="$2"
      shift 2
      ;;
    --mqtt-transport)
      [[ $# -ge 2 ]] || { echo "[vision-tmux] missing value for --mqtt-transport" >&2; exit 2; }
      WEB_BRIDGE_MQTT_TRANSPORT="$2"
      shift 2
      ;;
    --mqtt-ws-path)
      [[ $# -ge 2 ]] || { echo "[vision-tmux] missing value for --mqtt-ws-path" >&2; exit 2; }
      WEB_BRIDGE_MQTT_WS_PATH="$2"
      shift 2
      ;;
    --robot-id)
      [[ $# -ge 2 ]] || { echo "[vision-tmux] missing value for --robot-id" >&2; exit 2; }
      WEB_BRIDGE_ROBOT_ID="$2"
      shift 2
      ;;
    --voice-mapping-test)
      echo "[vision-tmux] warning: --voice-mapping-test is deprecated; using --voice-ptt" >&2
      ENABLE_VOICE_PTT=1
      shift
      ;;
    --voice-mapping-timeout)
      [[ $# -ge 2 ]] || { echo "[vision-tmux] missing value for --voice-mapping-timeout" >&2; exit 2; }
      echo "[vision-tmux] warning: --voice-mapping-timeout is deprecated and ignored" >&2
      shift 2
      ;;
    --no-xhost)
      RUN_XHOST=0
      shift
      ;;
    --no-switch)
      SWITCH_WINDOW=0
      shift
      ;;
    --no-attach)
      echo "[vision-tmux] warning: --no-attach is deprecated; use --no-switch" >&2
      SWITCH_WINDOW=0
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "[vision-tmux] unknown argument: $1" >&2
      usage >&2
      exit 2
      ;;
  esac
done

if [[ -z "$WINDOW_NAME" ]]; then
  echo "[vision-tmux] --window must not be empty" >&2
  exit 2
fi
case "$DETECTOR_BACKEND" in
  python|pcl)
    ;;
  *)
    echo "[vision-tmux] --detector-backend must be one of: python, pcl" >&2
    exit 2
    ;;
esac
case "$WEB_BRIDGE_MQTT_TRANSPORT" in
  tcp|websockets)
    ;;
  *)
    echo "[vision-tmux] --mqtt-transport must be one of: tcp, websockets" >&2
    exit 2
    ;;
esac
if ! [[ "$MONITOR_GRID_COLS" =~ ^[0-9]+$ ]] || [[ "$MONITOR_GRID_COLS" -lt 2 ]]; then
  echo "[vision-tmux] --monitor-grid-cols must be an integer >= 2" >&2
  exit 2
fi
if ! [[ "$MONITOR_GRID_ROWS" =~ ^[0-9]+$ ]] || [[ "$MONITOR_GRID_ROWS" -lt 2 ]]; then
  echo "[vision-tmux] --monitor-grid-rows must be an integer >= 2" >&2
  exit 2
fi
if [[ "$ENABLE_WEB_BRIDGE" -eq 1 ]]; then
  if [[ -z "$WEB_BRIDGE_BROKER_HOST" ]]; then
    echo "[vision-tmux] --broker-host must not be empty when web_bridge is enabled" >&2
    exit 2
  fi
  if ! [[ "$WEB_BRIDGE_BROKER_PORT" =~ ^[0-9]+$ ]] || [[ "$WEB_BRIDGE_BROKER_PORT" -lt 1 || "$WEB_BRIDGE_BROKER_PORT" -gt 65535 ]]; then
    echo "[vision-tmux] --broker-port must be an integer from 1 to 65535" >&2
    exit 2
  fi
  if [[ -z "$WEB_BRIDGE_MQTT_WS_PATH" ]]; then
    echo "[vision-tmux] --mqtt-ws-path must not be empty when web_bridge is enabled" >&2
    exit 2
  fi
  if [[ -z "$WEB_BRIDGE_ROBOT_ID" ]]; then
    echo "[vision-tmux] --robot-id must not be empty when web_bridge is enabled" >&2
    exit 2
  fi
fi
for command_name in tmux docker python3 timeout; do
  if ! command -v "$command_name" >/dev/null 2>&1; then
    echo "[vision-tmux] required command not found: $command_name" >&2
    exit 1
  fi
done

if [[ -z "${TMUX:-}" ]]; then
  echo "[vision-tmux] this launcher must be run inside an existing tmux session" >&2
  exit 1
fi

CURRENT_SESSION="$(tmux display-message -p '#S')"
CURRENT_SESSION_ID="$(tmux display-message -p '#{session_id}')"
CURRENT_WINDOW_NAME="$(tmux display-message -p '#W')"

if [[ "$CURRENT_WINDOW_NAME" == "$WINDOW_NAME" ]]; then
  echo "[vision-tmux] current window is $WINDOW_NAME; run this launcher from another tmux window" >&2
  exit 1
fi

if [[ -z "${DISPLAY:-}" ]]; then
  echo "[vision-tmux] DISPLAY is empty. X11 is required for RViz and RGB-D monitor panes." >&2
  exit 1
fi

REALSENSE_CONFIG="$(resolve_path "$REALSENSE_CONFIG")"
HAND_EYE_CONFIG="$(resolve_path "$HAND_EYE_CONFIG")"
DETECTOR_CONFIG="$(resolve_path "$DETECTOR_CONFIG")"
RVIZ_CONFIG="$(resolve_path "$RVIZ_CONFIG")"

require_repo_visible_file "--realsense-config" "$REALSENSE_CONFIG"
require_repo_visible_file "--hand-eye-config" "$HAND_EYE_CONFIG"
require_repo_visible_file "--detector-config" "$DETECTOR_CONFIG"
require_repo_visible_file "RViz config" "$RVIZ_CONFIG"

REALSENSE_CONFIG_CONTAINER="$(container_path_for "$REALSENSE_CONFIG")"
HAND_EYE_CONFIG_CONTAINER="$(container_path_for "$HAND_EYE_CONFIG")"
DETECTOR_CONFIG_CONTAINER="$(container_path_for "$DETECTOR_CONFIG")"
RVIZ_CONFIG_CONTAINER="$(container_path_for "$RVIZ_CONFIG")"

if [[ -z "$REALSENSE_CONFIG_CONTAINER" || -z "$HAND_EYE_CONFIG_CONTAINER" || -z "$DETECTOR_CONFIG_CONTAINER" || -z "$RVIZ_CONFIG_CONTAINER" ]]; then
  echo "[vision-tmux] all config paths must be visible inside $DOCKER_MOUNT_ROOT" >&2
  exit 1
fi

if docker_container_exists && ! docker_container_running; then
  echo "[vision-tmux] Docker container '$CONTAINER_NAME' exists but is stopped." >&2
  echo "[vision-tmux] Remove or start it before using this launcher." >&2
  exit 1
fi

if [[ "$RUN_XHOST" -eq 1 ]]; then
  xhost +si:localuser:root >/dev/null 2>&1 || {
    echo "[vision-tmux] warning: xhost +si:localuser:root failed; RViz/monitor may not open." >&2
  }
fi

RUN_ID="$(date +%Y%m%d_%H%M%S)"
LOG_ROOT_BASE_HOST="$(choose_log_base_host)"
LOG_ROOT_BASE_CONTAINER="$(container_path_for "$LOG_ROOT_BASE_HOST")"
if [[ -z "$LOG_ROOT_BASE_CONTAINER" ]]; then
  echo "[vision-tmux] log root must be visible inside $DOCKER_MOUNT_ROOT: $LOG_ROOT_BASE_HOST" >&2
  exit 1
fi
LOG_ROOT_HOST="$LOG_ROOT_BASE_HOST/$RUN_ID"
LOG_ROOT_CONTAINER="$LOG_ROOT_BASE_CONTAINER/$RUN_ID"
ROS_LOG_ROOT_CONTAINER="$LOG_ROOT_CONTAINER/ros"
BUILD_SUCCESS_HOST="$LOG_ROOT_HOST/.build_success"
BUILD_FAIL_HOST="$LOG_ROOT_HOST/.build_failed"
BUILD_SUCCESS_CONTAINER="$LOG_ROOT_CONTAINER/.build_success"
BUILD_FAIL_CONTAINER="$LOG_ROOT_CONTAINER/.build_failed"
PANE_COMMAND_DIR="$LOG_ROOT_HOST/pane_commands"

mkdir -p \
  "$PANE_COMMAND_DIR" \
  "$LOG_ROOT_HOST/setup" \
  "$LOG_ROOT_HOST/robot" \
  "$LOG_ROOT_HOST/vision" \
  "$LOG_ROOT_HOST/web" \
  "$LOG_ROOT_HOST/voice" \
  "$LOG_ROOT_HOST/ros"
chmod -R a+rwX "$LOG_ROOT_HOST" 2>/dev/null || true
ln -sfn "$LOG_ROOT_HOST" "$LOG_ROOT_BASE_HOST/latest"

write_build_runner
write_container_runner

write_node_runner "robot" "ur_driver" \
  "ros2 launch ur_robot_driver ur_control.launch.py ur_type:=ur5 robot_ip:=$ROBOT_IP use_fake_hardware:=false launch_rviz:=false launch_dashboard_client:=true initial_joint_controller:=scaled_joint_trajectory_controller activate_joint_controller:=true" \
  ""

write_node_runner "robot" "moveit_pilz" \
  "ros2 launch ur5_ext_control moveit_pilz.launch.py ur_type:=ur5 launch_rviz:=false moveit_joint_limits_file:=joint_limits_tight.yaml" \
  "$(precheck_wait_marker "ur_driver" "ur_driver start marker")
$(precheck_ros_check "/joint_states" "ros2 topic echo /joint_states --once --no-daemon" 90)"

write_node_runner "robot" "ext_control" \
  "ros2 run ur5_ext_control ext_control_node --ros-args --params-file $WORKSPACE/src/robots/ur5/ur5_ext_control/config/ext_control_params.yaml" \
  "$(precheck_wait_marker "moveit_pilz" "moveit_pilz start marker")
$(precheck_ros_check "/move_group node" "ros2 node list --no-daemon | grep -x /move_group" 90)"

write_recover_runner "robot" "recover" \
  "$(precheck_wait_marker "ext_control" "ext_control start marker")
$(precheck_ros_check "/ur5/ext/recover service" "until ros2 service list --no-daemon | grep -x /ur5/ext/recover; do sleep 1; done" 90)"

write_node_runner "robot" "onrobot_node" \
  "ros2 run onrobot_driver onrobot_node --ros-args -p robot_ip:=$GRIPPER_IP -p robot_port:=502 -p device_address:=65 -p gripper_type:=2fg7 -p update_rate:=50" \
  ""

write_node_runner "robot" "gripper_service" \
  "ros2 run onrobot_gripper_service gripper_service_node --ros-args -p service_name:=/ur5/set_gripper -p max_force_n:=140.0 -p min_force_n:=20.0 -p grip_timeout_sec:=5.0" \
  "$(precheck_wait_marker "onrobot_node" "onrobot_node start marker")"

write_node_runner "vision" "rs_bridge" \
  "ros2 run realsense_bringup rs_client_bridge --config-file $REALSENSE_CONFIG_CONTAINER" \
  ""

write_node_runner "vision" "hand_eye_tf" \
  "ros2 run object_detector publish_hand_eye_tf --config-file $HAND_EYE_CONFIG_CONTAINER" \
  ""

write_node_runner "vision" "stream_monitor" \
  "ros2 run realsense_bringup monitor_image_streams --config-file $REALSENSE_CONFIG_CONTAINER" \
  "$(precheck_wait_marker "rs_bridge" "rs_bridge start marker")"

write_node_runner "vision" "realsense_rviz" \
  "rviz2 -d $RVIZ_CONFIG_CONTAINER" \
  "$(precheck_wait_marker "rs_bridge" "rs_bridge start marker")"

write_node_runner "vision" "rgbd_detector" \
  "ros2 launch object_detector rgbd_box_detector.launch.py config_file:=$DETECTOR_CONFIG_CONTAINER detector_backend:=$DETECTOR_BACKEND pnp_correction_enabled:=$PNP_CORRECTION_ENABLED launch_monitor:=false" \
  "$(precheck_wait_marker "rs_bridge" "rs_bridge start marker")
$(precheck_wait_marker "hand_eye_tf" "hand_eye_tf start marker")
$(precheck_ros_check "/camera/depth/color/points" "ros2 topic echo /camera/depth/color/points --once --no-daemon --qos-reliability best_effort" 90)"

write_node_runner "vision" "rgbd_monitor" \
  "ros2 run object_detector rgbd_box_monitor --ros-args -p config_file:=$DETECTOR_CONFIG_CONTAINER -p pnp_correction_enabled:=$PNP_CORRECTION_ENABLED -p debug_grid_enabled:=$MONITOR_DEBUG_GRID -p debug_grid_cols:=$MONITOR_GRID_COLS -p debug_grid_rows:=$MONITOR_GRID_ROWS -p debug_grid_labels_enabled:=$MONITOR_GRID_LABELS" \
  "$(precheck_ros_check "/camera/color/image_raw" "ros2 topic echo /camera/color/image_raw --once --no-daemon --qos-reliability best_effort" 90)
$(precheck_ros_check "/camera/color/camera_info" "ros2 topic echo /camera/color/camera_info --once --no-daemon --qos-reliability best_effort" 90)"

if [[ "$ENABLE_WEB_BRIDGE" -eq 1 ]]; then
  write_node_runner "web" "web_bridge" \
    "ros2 launch web_bridge web_bridge.launch.py $(shell_quote "broker_host:=$WEB_BRIDGE_BROKER_HOST") $(shell_quote "broker_port:=$WEB_BRIDGE_BROKER_PORT") $(shell_quote "mqtt_username:=$WEB_BRIDGE_MQTT_USERNAME") $(shell_quote "mqtt_transport:=$WEB_BRIDGE_MQTT_TRANSPORT") $(shell_quote "mqtt_ws_path:=$WEB_BRIDGE_MQTT_WS_PATH") $(shell_quote "robot_id:=$WEB_BRIDGE_ROBOT_ID")" \
    "$(precheck_wait_marker "ext_control" "ext_control start marker")
$(precheck_wait_marker "gripper_service" "gripper_service start marker")
$(precheck_ros_check "/ur5/ext/recover service" "until ros2 service list --no-daemon | grep -x /ur5/ext/recover; do sleep 1; done" 120)
$(precheck_ros_check "/ur5/ext/run_program service" "until ros2 service list --no-daemon | grep -x /ur5/ext/run_program; do sleep 1; done" 120)
$(precheck_ros_check "/ur5/set_gripper service" "until ros2 service list --no-daemon | grep -x /ur5/set_gripper; do sleep 1; done" 120)
$(precheck_ros_check "/ur5/move_to_pose action" "ros2 action list | grep -x /ur5/move_to_pose" 120)
$(precheck_ros_check "/joint_states" "ros2 topic echo /joint_states --once --no-daemon" 90)"
fi

if [[ "$ENABLE_VOICE_PTT" -eq 1 ]]; then
  write_node_runner "voice" "voice_stack" \
    "env LLM_AGENT_MOCK_DRIVER=false ros2 launch ur5_voice_app voice_stack.launch.py use_stt:=true use_audio_gateway:=false log_level:=info" \
    "$(precheck_wait_marker "ext_control" "ext_control start marker")
$(precheck_wait_marker "gripper_service" "gripper_service start marker")
$(precheck_ros_check "/ur5/ext/run_program service" "until ros2 service list --no-daemon | grep -x /ur5/ext/run_program; do sleep 1; done" 120)
$(precheck_ros_check "/ur5/set_gripper service" "until ros2 service list --no-daemon | grep -x /ur5/set_gripper; do sleep 1; done" 120)"
  write_audio_ptt_runner
fi

kill_existing_target_windows "$CURRENT_SESSION_ID" "$WINDOW_NAME"
cleanup_existing_container_stack

target_window="$(tmux new-window -d -P -F '#{window_id}' -t "$CURRENT_SESSION_ID:" -n "$WINDOW_NAME" "$(make_tmux_command "build")")"
build_pane="$(tmux list-panes -t "$target_window" -F '#{pane_id}' | sed -n '1p')"
set_pane_title "$build_pane" "build"
attach_pane_pipe "$build_pane" "build"

tmux set-window-option -t "$target_window" pane-border-status top >/dev/null
tmux set-window-option -t "$target_window" pane-border-format '#{pane_index}: #{pane_title}' >/dev/null

container_pane="$(tmux split-window -v -p 20 -t "$build_pane" -d -P -F '#{pane_id}' "$(make_tmux_command "container_shell")")"
set_pane_title "$container_pane" "container_shell"
attach_pane_pipe "$container_pane" "container_shell"

row2_col1="$(tmux split-window -v -p 75 -t "$build_pane" -d -P -F '#{pane_id}' "$(make_tmux_command "recover")")"
set_pane_title "$row2_col1" "recover"
attach_pane_pipe "$row2_col1" "recover"
row3_col1="$(tmux split-window -v -p 66 -t "$row2_col1" -d -P -F '#{pane_id}' "$(make_tmux_command "hand_eye_tf")")"
set_pane_title "$row3_col1" "hand_eye_tf"
attach_pane_pipe "$row3_col1" "hand_eye_tf"
if [[ "$ENABLE_WEB_BRIDGE" -eq 1 ]]; then
  row4_col1="$(tmux split-window -v -p 50 -t "$row3_col1" -d -P -F '#{pane_id}' "$(make_tmux_command "web_bridge")")"
  set_pane_title "$row4_col1" "web_bridge"
  attach_pane_pipe "$row4_col1" "web_bridge"
else
  row4_col1="$(tmux split-window -v -p 50 -t "$row3_col1" -d -P -F '#{pane_id}' "$(make_tmux_command "rgbd_monitor")")"
  set_pane_title "$row4_col1" "rgbd_monitor"
  attach_pane_pipe "$row4_col1" "rgbd_monitor"
fi

split_row_into_four "$build_pane" "ur_driver" "moveit_pilz" "ext_control"
split_row_into_four "$row2_col1" "onrobot_node" "gripper_service" "rs_bridge"
split_row_into_four "$row3_col1" "stream_monitor" "realsense_rviz" "rgbd_detector"
if [[ "$ENABLE_WEB_BRIDGE" -eq 1 && "$ENABLE_VOICE_PTT" -eq 1 ]]; then
  split_row_into_four "$row4_col1" "rgbd_monitor" "voice_stack" "audio_ptt"
elif [[ "$ENABLE_WEB_BRIDGE" -eq 1 ]]; then
  split_row_into_two "$row4_col1" "rgbd_monitor"
elif [[ "$ENABLE_VOICE_PTT" -eq 1 ]]; then
  split_row_into_three "$row4_col1" "voice_stack" "audio_ptt"
fi

tmux select-pane -t "$container_pane" >/dev/null

echo "[vision-tmux] session: $CURRENT_SESSION"
echo "[vision-tmux] window: $WINDOW_NAME"
echo "[vision-tmux] logs: $LOG_ROOT_HOST"
echo "[vision-tmux] bottom pane: container_shell"
echo "[vision-tmux] rerun a pane with Up+Enter, rerun, or r."

if [[ "$SWITCH_WINDOW" -eq 1 ]]; then
  tmux select-window -t "$target_window" >/dev/null
fi
