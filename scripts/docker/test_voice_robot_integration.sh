#!/usr/bin/env bash
set -uo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd -- "$SCRIPT_DIR/../.." && pwd)"

EXPECT_BRANCH=""
CANDIDATE_TAG="voice_robot:clean-candidate"
DEV_TAG="voice_robot:dev"
COMPOSE_FILE="docker-compose.voice.yml"
SERVICE_NAME="voice_robot"

OK_COUNT=0
WARN_COUNT=0
FAIL_COUNT=0
STDOUT_IS_TTY=0
STATUS_COLOR="${STATUS_COLOR:-always}"
[[ -t 1 ]] && STDOUT_IS_TTY=1

color_enabled() {
  case "$STATUS_COLOR" in
    never|no|false|0)
      return 1
      ;;
    auto)
      [[ "$STDOUT_IS_TTY" == "1" || -n "${FORCE_COLOR:-}" ]]
      ;;
    *)
      return 0
      ;;
  esac
}

status_label() {
  local status="$1"

  if ! color_enabled; then
    printf '%s' "$status"
    return
  fi

  case "$status" in
    OK)
      printf '\033[1;34mOK\033[0m'
      ;;
    WARN)
      printf '\033[1;38;5;208mWARN\033[0m'
      ;;
    FAIL)
      printf '\033[1;31mFAIL\033[0m'
      ;;
    *)
      printf '%s' "$status"
      ;;
  esac
}

usage() {
  cat <<'EOF'
Usage: test_voice_robot_integration.sh [options]

Audit docs/DOCKER_INTEGRATION.md sections ##1 through ##6 without deleting files,
building images, promoting tags, starting compose services, or running colcon build.

Options:
  --expect-branch NAME   Fail if the current git branch is not NAME
  --candidate-tag TAG    Candidate image tag to inspect (default: voice_robot:clean-candidate)
  --dev-tag TAG          Runtime image tag to inspect (default: voice_robot:dev)
  -h, --help             Show this help

Output:
  Each check starts with bold colored OK, WARN, or FAIL.
  Set STATUS_COLOR=auto to color only terminal output or STATUS_COLOR=never to disable color.
  WARN/FAIL lines are followed by:
    solution: <recommended command or action>
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --expect-branch)
      [[ $# -ge 2 ]] || {
        printf '%s missing value for --expect-branch\n' "$(status_label FAIL)"
        printf '  solution: pass --expect-branch <branch-name>\n'
        exit 2
      }
      EXPECT_BRANCH="$2"
      shift 2
      ;;
    --candidate-tag)
      [[ $# -ge 2 ]] || {
        printf '%s missing value for --candidate-tag\n' "$(status_label FAIL)"
        printf '  solution: pass --candidate-tag <image-tag>\n'
        exit 2
      }
      CANDIDATE_TAG="$2"
      shift 2
      ;;
    --dev-tag)
      [[ $# -ge 2 ]] || {
        printf '%s missing value for --dev-tag\n' "$(status_label FAIL)"
        printf '  solution: pass --dev-tag <image-tag>\n'
        exit 2
      }
      DEV_TAG="$2"
      shift 2
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      printf '%s unknown option: %s\n' "$(status_label FAIL)" "$1"
      printf '  solution: run %s --help\n' "$0"
      exit 2
      ;;
  esac
done

cd "$REPO_ROOT"

section() {
  printf '\n## %s\n' "$1"
}

ok() {
  printf '%s %s\n' "$(status_label OK)" "$1"
  OK_COUNT=$((OK_COUNT + 1))
}

warn() {
  printf '%s %s\n' "$(status_label WARN)" "$1"
  printf '  solution: %s\n' "$2"
  WARN_COUNT=$((WARN_COUNT + 1))
}

fail() {
  printf '%s %s\n' "$(status_label FAIL)" "$1"
  printf '  solution: %s\n' "$2"
  FAIL_COUNT=$((FAIL_COUNT + 1))
}

have_cmd() {
  command -v "$1" >/dev/null 2>&1
}

image_exists() {
  docker image inspect "$1" >/dev/null 2>&1
}

container_running() {
  docker inspect -f '{{.State.Running}}' "$1" 2>/dev/null | grep -qx true
}

env_value() {
  local key="$1"
  local file="${2:-.env}"
  grep -m1 "^${key}=" "$file" 2>/dev/null | sed "s/^${key}=//"
}

check_git_state() {
  local branch
  local status_line
  local upstream
  local ahead
  local behind

  section "1. Pull 상태 확인"

  if ! have_cmd git; then
    fail "git command not found" "install git, then run this script from the repository root"
    return
  fi

  branch="$(git branch --show-current 2>/dev/null || true)"
  if [[ -n "$branch" ]]; then
    ok "current git branch: $branch"
  else
    fail "current git branch cannot be resolved" "run this script inside a normal branch checkout"
  fi

  if [[ -n "$EXPECT_BRANCH" ]]; then
    if [[ "$branch" == "$EXPECT_BRANCH" ]]; then
      ok "current branch matches --expect-branch"
    else
      fail "current branch is not $EXPECT_BRANCH" "run \`git fetch origin && git checkout $EXPECT_BRANCH && git pull --ff-only origin $EXPECT_BRANCH\`"
    fi
  fi

  status_line="$(git status --short --branch 2>/dev/null | sed -n '1p')"
  if [[ "$status_line" == *"[behind "* ]]; then
    fail "current branch is behind upstream" "run \`git pull --ff-only\` before integration testing"
  elif [[ "$status_line" == *"[ahead "* ]]; then
    warn "current branch has unpushed commits" "push the branch or test from a branch already available to teammates"
  else
    ok "current branch is not behind upstream"
  fi

  if [[ -n "$(git status --short 2>/dev/null | sed -n '1p')" ]]; then
    warn "working tree has local modifications" "commit, stash, or intentionally review local changes before treating this as a shared integration result"
  else
    ok "tracked working tree is clean"
  fi

  upstream="$(git rev-parse --abbrev-ref --symbolic-full-name '@{u}' 2>/dev/null || true)"
  if [[ -n "$upstream" ]]; then
    read -r ahead behind < <(git rev-list --left-right --count HEAD..."$upstream" 2>/dev/null || printf '0 0\n')
    if [[ "${behind:-0}" != "0" ]]; then
      fail "upstream has ${behind} commit(s) not in this branch" "run \`git pull --ff-only\`"
    elif [[ "${ahead:-0}" != "0" ]]; then
      warn "branch has ${ahead} local commit(s) not in upstream" "push the branch before asking teammates to pull it"
    else
      ok "branch is synchronized with upstream"
    fi
  else
    warn "branch has no upstream" "set upstream with \`git push -u origin $branch\` or pass an explicit branch to teammates"
  fi

  if [[ -f omni_kit/requirements.txt ]] \
    && grep -qx 'faster-whisper==1.2.1' omni_kit/requirements.txt \
    && grep -qx 'ctranslate2==4.7.1' omni_kit/requirements.txt; then
    ok "STT CUDA package pins are present"
  else
    fail "STT CUDA package pins are missing or changed" "restore \`faster-whisper==1.2.1\` and \`ctranslate2==4.7.1\` in omni_kit/requirements.txt"
  fi

  if [[ -f "$COMPOSE_FILE" ]] && grep -Fq 'VOICE_ROBOT_PROFILE: ${VOICE_ROBOT_PROFILE:-jjy}' "$COMPOSE_FILE"; then
    ok "compose profile fallback syntax is present"
  else
    fail "compose profile fallback syntax is missing" "restore \`VOICE_ROBOT_PROFILE: \${VOICE_ROBOT_PROFILE:-jjy}\` in $COMPOSE_FILE"
  fi

  if [[ -f docs/DOCKER_INTEGRATION.md ]]; then
    ok "docs/DOCKER_INTEGRATION.md exists"
  else
    fail "docs/DOCKER_INTEGRATION.md is missing" "pull the branch containing the Docker integration guide"
  fi
}

check_env_and_profile() {
  local gms_key
  local resolved_profile

  section "2. .env와 profile"

  if [[ -f .env ]]; then
    ok ".env exists"
  else
    fail ".env is missing" "run \`cp .env.example .env\`, then fill GMS_KEY with the shared secret"
    return
  fi

  gms_key="$(env_value GMS_KEY)"
  case "$gms_key" in
    ""|"your_gms_key_here"|"실제_공유받은_키"|"CHANGE_ME"|"changeme")
      fail "GMS_KEY is missing or still a placeholder" "fill GMS_KEY in .env with the shared value; do not paste the value into logs or docs"
      ;;
    *)
      ok "GMS_KEY is set without printing the secret"
      ;;
  esac

  ok "GMS_BASE_URL and GMS_MODEL are not enforced by this audit"

  if grep -q '^VOICE_ROBOT_PROFILE=' .env; then
    fail ".env has VOICE_ROBOT_PROFILE" "remove VOICE_ROBOT_PROFILE from .env for jjy-default integration testing"
  else
    ok ".env does not override VOICE_ROBOT_PROFILE"
  fi

  if [[ -n "${VOICE_ROBOT_PROFILE+x}" ]]; then
    fail "shell has VOICE_ROBOT_PROFILE set" "run \`unset VOICE_ROBOT_PROFILE\` before this integration test"
  else
    ok "shell does not override VOICE_ROBOT_PROFILE"
  fi

  if ! have_cmd docker; then
    fail "docker command not found; compose profile cannot be resolved" "install Docker and Docker Compose plugin"
    return
  fi

  if docker compose -f "$COMPOSE_FILE" config --quiet >/dev/null 2>&1; then
    ok "docker compose config is valid"
  else
    fail "docker compose config --quiet failed" "check .env, $COMPOSE_FILE syntax, and XDG_RUNTIME_DIR"
    return
  fi

  resolved_profile="$(docker compose -f "$COMPOSE_FILE" config 2>/dev/null | awk '/VOICE_ROBOT_PROFILE:/ {print $2; exit}')"
  if [[ "$resolved_profile" == "jjy" ]]; then
    ok "compose resolves VOICE_ROBOT_PROFILE to jjy"
  else
    fail "compose resolves VOICE_ROBOT_PROFILE to ${resolved_profile:-empty}" "remove VOICE_ROBOT_PROFILE overrides from .env and shell, then rerun \`docker compose -f $COMPOSE_FILE config\`"
  fi
}

check_host_preflight() {
  section "3. Host preflight"

  if have_cmd docker; then
    ok "docker command exists"
    if docker version >/dev/null 2>&1; then
      ok "Docker daemon is reachable"
    else
      fail "Docker daemon is not reachable" "start Docker or add the current user to the docker group, then reopen the shell"
    fi
    if docker compose version >/dev/null 2>&1; then
      ok "Docker Compose plugin is available"
    else
      fail "Docker Compose plugin is not available" "install the Docker Compose plugin and verify \`docker compose version\`"
    fi
    if docker ps >/dev/null 2>&1; then
      ok "docker ps succeeds"
    else
      fail "docker ps failed" "fix Docker daemon permissions before running integration checks"
    fi
    if docker info --format '{{json .Runtimes}}' 2>/dev/null | grep -q nvidia; then
      ok "Docker nvidia runtime is registered"
    else
      fail "Docker nvidia runtime is missing" "install/configure nvidia-container-toolkit, then restart Docker"
    fi
  else
    fail "docker command not found" "install Docker Engine and the Compose plugin"
  fi

  if have_cmd nvidia-smi && nvidia-smi >/dev/null 2>&1; then
    ok "nvidia-smi succeeds"
  else
    fail "nvidia-smi failed" "check NVIDIA driver installation before STT CUDA smoke testing"
  fi

  if [[ -n "${XDG_RUNTIME_DIR:-}" ]]; then
    ok "XDG_RUNTIME_DIR is set"
    if [[ -S "$XDG_RUNTIME_DIR/pulse/native" ]]; then
      ok "PulseAudio native socket exists"
    else
      fail "PulseAudio native socket is missing" "start PulseAudio/PipeWire pulse or set XDG_RUNTIME_DIR for the active desktop session"
    fi
  else
    fail "XDG_RUNTIME_DIR is not set" "export \`XDG_RUNTIME_DIR=/run/user/$(id -u)\` from the active desktop login session"
  fi

  if [[ -f "$HOME/.config/pulse/cookie" ]]; then
    ok "PulseAudio cookie exists"
  else
    fail "PulseAudio cookie is missing" "create or refresh PulseAudio config, then verify \`$HOME/.config/pulse/cookie\`"
  fi

  if have_cmd pactl && pactl info >/dev/null 2>&1; then
    ok "pactl info succeeds"
  else
    fail "pactl info failed" "install PulseAudio client tools and verify host audio access"
  fi

  if [[ -n "${DISPLAY:-}" ]]; then
    ok "DISPLAY is set for optional GUI checks"
  else
    warn "DISPLAY is not set for optional GUI checks" "set DISPLAY only if RViz/MoveIt GUI validation is required"
  fi

  if [[ -d /tmp/.X11-unix ]]; then
    ok "/tmp/.X11-unix exists for optional GUI checks"
  else
    warn "/tmp/.X11-unix is missing for optional GUI checks" "start an X11 session only if RViz/MoveIt GUI validation is required"
  fi
}

check_clean_build_inputs() {
  local stale_dirs=()

  section "4. Clean build"

  for dir in omni_kit/build omni_kit/install omni_kit/log; do
    if [[ -e "$dir" ]]; then
      stale_dirs+=("$dir")
    fi
  done

  if [[ ${#stale_dirs[@]} -eq 0 ]]; then
    ok "host ROS build artifacts are absent"
  else
    fail "host ROS build artifacts exist: ${stale_dirs[*]}" "run \`rm -rf omni_kit/build omni_kit/install omni_kit/log\` before clean build validation"
  fi

  if have_cmd docker && image_exists "$DEV_TAG"; then
    warn "$DEV_TAG image exists and should be backed up before clean rebuild" "run \`docker tag $DEV_TAG \"$DEV_TAG-before-cleanbuild-\$(date +%Y%m%d-%H%M%S)\"\` before rebuilding"
  elif have_cmd docker; then
    ok "$DEV_TAG image is absent; no backup tag is needed"
  else
    fail "docker command not found; image state cannot be inspected" "install Docker before clean build validation"
    return
  fi

  if image_exists "$CANDIDATE_TAG"; then
    ok "$CANDIDATE_TAG image exists"
    if docker inspect --format '{{json .Config.Env}}' "$CANDIDATE_TAG" 2>/dev/null | grep -E 'GMS_KEY|TOKEN|PASSWORD|SECRET' >/dev/null; then
      fail "$CANDIDATE_TAG image env contains a secret-like key" "rebuild from Dockerfile/compose without baking runtime secrets into ENV"
    else
      ok "$CANDIDATE_TAG image env has no secret-like key"
    fi
  else
    fail "$CANDIDATE_TAG image is missing" "run \`docker build --no-cache -t $CANDIDATE_TAG .\`"
  fi
}

check_candidate_smoke() {
  section "5. Candidate smoke"

  if ! have_cmd docker; then
    fail "docker command not found; candidate smoke cannot run" "install Docker before candidate smoke validation"
    return
  fi

  if ! image_exists "$CANDIDATE_TAG"; then
    fail "$CANDIDATE_TAG image is missing; candidate smoke skipped" "run \`docker build --no-cache -t $CANDIDATE_TAG .\`"
    return
  fi

  if docker run --rm --gpus all --entrypoint bash \
    -v "$PWD:/workspace" \
    -v "$HOME/.cache/huggingface:/root/.cache/huggingface" \
    -w /workspace/omni_kit \
    "$CANDIDATE_TAG" -lc '
set -e
source /opt/ros/humble/setup.bash
python3 - <<'"'"'PY'"'"'
import sys
import cv2, numpy, pyrealsense2, sounddevice, faster_whisper, ctranslate2, rclpy
expected = {
    "numpy": ("1.26.4", numpy.__version__),
    "faster_whisper": ("1.2.1", faster_whisper.__version__),
    "ctranslate2": ("4.7.1", ctranslate2.__version__),
}
for name, (want, got) in expected.items():
    if got != want:
        raise SystemExit(f"{name} version mismatch: expected {want}, got {got}")
print("cv2", cv2.__version__)
print("numpy", numpy.__version__)
print("faster_whisper", faster_whisper.__version__)
print("ctranslate2", ctranslate2.__version__)
PY
python3 /workspace/scripts/stt_eval/check_env.py --device cuda --compute_type float16
' >/dev/null 2>&1; then
    ok "$CANDIDATE_TAG candidate smoke passed"
    warn "$CANDIDATE_TAG is not promoted automatically by this audit script" "after reviewing smoke results, run \`docker tag $CANDIDATE_TAG $DEV_TAG\` manually"
  else
    fail "$CANDIDATE_TAG candidate smoke failed" "run the Candidate smoke command from docs/DOCKER_INTEGRATION.md ##5 manually to see full CUDA/STT logs"
  fi
}

check_container_state() {
  section "6. Container build"

  if ! have_cmd docker; then
    fail "docker command not found; container state cannot be inspected" "install Docker before container validation"
    return
  fi

  if image_exists "$DEV_TAG"; then
    ok "$DEV_TAG image exists"
  else
    fail "$DEV_TAG image is missing" "after candidate smoke passes, run \`docker tag $CANDIDATE_TAG $DEV_TAG\`"
  fi

  if docker compose -f "$COMPOSE_FILE" config --quiet >/dev/null 2>&1; then
    ok "compose config is valid for container checks"
  else
    fail "compose config failed for container checks" "fix .env, $COMPOSE_FILE, and host PulseAudio paths before running compose"
    return
  fi

  if docker compose -f "$COMPOSE_FILE" config 2>/dev/null | grep -q 'VOICE_ROBOT_PROFILE: jjy'; then
    ok "compose config resolves runtime profile to jjy"
  else
    fail "compose config does not resolve runtime profile to jjy" "remove VOICE_ROBOT_PROFILE overrides and rerun \`docker compose -f $COMPOSE_FILE config\`"
  fi

  if ! container_running "$SERVICE_NAME"; then
    fail "$SERVICE_NAME container is not running" "run \`docker compose -f $COMPOSE_FILE up -d\`, then run container colcon build from docs/DOCKER_INTEGRATION.md ##6"
    return
  fi

  ok "$SERVICE_NAME container is running"

  if docker compose -f "$COMPOSE_FILE" exec -T "$SERVICE_NAME" bash -lc 'test "$VOICE_ROBOT_PROFILE" = jjy' >/dev/null 2>&1; then
    ok "container VOICE_ROBOT_PROFILE is jjy"
  else
    fail "container VOICE_ROBOT_PROFILE is not jjy" "recreate the container after removing VOICE_ROBOT_PROFILE overrides"
  fi

  if docker compose -f "$COMPOSE_FILE" exec -T "$SERVICE_NAME" bash -lc '
set -e
cd /workspace/omni_kit
source /opt/ros/humble/setup.bash
source /opt/voice_robot_ws/omni_kit/install/setup.bash
test -f install/setup.bash
source install/setup.bash
ros2 pkg prefix stt_node >/dev/null
ros2 pkg prefix tts_node >/dev/null
ros2 pkg prefix llm_agent >/dev/null
ros2 pkg prefix ur5_voice_app >/dev/null
ros2 launch ur5_voice_app phase1_mvp.launch.py --show-args >/dev/null
' >/dev/null 2>&1; then
    ok "container ROS workspace packages and launch args are available"
  else
    fail "container ROS workspace packages or launch args are not ready" "inside the container, run \`cd /workspace/omni_kit && source /opt/ros/humble/setup.bash && source /opt/voice_robot_ws/omni_kit/install/setup.bash && rm -rf build install log && colcon build --symlink-install\`"
  fi

  if docker compose -f "$COMPOSE_FILE" exec -T "$SERVICE_NAME" pactl info >/dev/null 2>&1; then
    ok "container pactl info succeeds"
  else
    fail "container pactl info failed" "verify host PulseAudio socket/cookie mounts and recreate the compose container"
  fi

  if docker compose -f "$COMPOSE_FILE" exec -T "$SERVICE_NAME" bash -lc '
python3 - <<'"'"'PY'"'"'
import sounddevice as sd
devices = sd.query_devices()
if len(devices) == 0:
    raise SystemExit("no sounddevice devices found")
PY
' >/dev/null 2>&1; then
    ok "container sounddevice query succeeds"
  else
    fail "container sounddevice query failed" "verify /dev/snd, PulseAudio, and audio group access before voice testing"
  fi
}

check_git_state
check_env_and_profile
check_host_preflight
check_clean_build_inputs
check_candidate_smoke
check_container_state

printf '\nSummary: %s=%d %s=%d %s=%d\n' \
  "$(status_label OK)" "$OK_COUNT" \
  "$(status_label WARN)" "$WARN_COUNT" \
  "$(status_label FAIL)" "$FAIL_COUNT"

if [[ "$FAIL_COUNT" -gt 0 ]]; then
  exit 1
fi

exit 0
