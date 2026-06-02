# Docker Integration 실행 및 테스트 가이드

이 문서는 다른 팀원 PC에서 원격 브랜치를 pull한 뒤 `voice_robot:dev`를 clean build하고, ROS2 시연 기능이 현재 동작 환경과 동일하게 재현되는지 확인하는 절차다.

상단 `## 0`은 실제 사용자가 실행해야 하는 절차다. 하단 `## 1`~`## 6`은 `scripts/docker/test_voice_robot_integration.sh`가 audit-only로 확인할 수 있는 테스트 영역이고, `## 7`은 사람이 확인하는 하드웨어 acceptance다.

범위는 ROS2 시연용 단일 컨테이너(`docker-compose.voice.yml`, `voice_robot:dev`)로 한정한다. 루트 `docker-compose.yml` 웹 스택과 `web/sensevoice` 서버 컨테이너는 이 검증 범위에서 제외한다.

## 0. 실제 사용자 실행 절차

아래 명령은 팀원 PC에서 실제 상태를 변경하거나 시연을 실행하는 절차다. 조회, audit, 통과 기준은 `## 1` 이후 테스트 영역에서 확인한다.

### 0.1 브랜치와 `.env`

테스트 대상 브랜치를 최신 상태로 맞춘다.

```bash
git fetch origin
git checkout <test-branch>
git pull --ff-only origin <test-branch>
```

`.env.example`은 Git에 올라가는 템플릿이고, `.env`는 각 PC에서 직접 만드는 로컬 파일이다. `.env`는 Git에 올리지 않는다.

```bash
cp .env.example .env
```

`.env`에는 아래 값을 채운다.

```env
GMS_KEY=실제_공유받은_키
GMS_BASE_URL=https://gms.ssafy.io/gmsapi/api.anthropic.com
GMS_MODEL=claude-sonnet-4-5-20250929
```

`GMS_KEY`는 `llm_agent`가 GMS API에 연결할 때 쓰는 secret이다. 이 값이 없으면 Docker build는 통과할 수 있지만, voice stack의 LLM 기능은 정상 동작하지 않는다. 실제 값은 문서나 Git에 남기지 않고 팀 승인 채널로만 공유한다.

compose 기본 profile은 `jjy`로 사용한다. `.env`에는 `VOICE_ROBOT_PROFILE`을 쓰지 않는다. 현재 shell에 값이 남아 있을 수 있으므로 실행 전에 비운다.

```bash
unset VOICE_ROBOT_PROFILE
```

### 0.2 Clean build

첫 진입 또는 팀 공유 기준 검증에서는 기존 host ROS build 산출물을 제거한다.

```bash
rm -rf omni_kit/build omni_kit/install omni_kit/log
```

기존 `voice_robot:dev`가 있으면 백업 태그를 남긴다.

```bash
if docker image inspect voice_robot:dev >/dev/null 2>&1; then
  docker tag voice_robot:dev "voice_robot:dev-before-cleanbuild-$(date +%Y%m%d-%H%M%S)"
fi
```

후보 이미지는 바로 `voice_robot:dev`로 덮지 않고 별도 태그로 build한다.

```bash
docker build --no-cache -t voice_robot:clean-candidate .
```

하단 `## 5. Candidate smoke 테스트`를 통과한 후보만 compose 실행용 태그로 승격한다.

```bash
docker tag voice_robot:clean-candidate voice_robot:dev
```

### 0.3 Compose와 ROS workspace build

compose 컨테이너를 띄운다.

```bash
docker compose -f docker-compose.voice.yml up -d
```

컨테이너 안에서 ROS workspace를 build한다.

```bash
docker compose -f docker-compose.voice.yml exec voice_robot bash -lc '
set -e
cd /workspace/omni_kit
source /opt/ros/humble/setup.bash
source /opt/voice_robot_ws/omni_kit/install/setup.bash
rm -rf build install log
colcon build --symlink-install
source install/setup.bash
'
```

RViz 또는 MoveIt GUI 확인이 필요한 경우에만 X11 접근을 허용한다.

```bash
xhost +local:docker
```

### 0.4 실제 launch와 마이크 실행

로봇 시연은 `## 7. Hardware acceptance 테스트`의 하드웨어 조건을 만족한 상태에서 실행한다. launch 후 펜던트에서 Play를 누른다.

```bash
docker compose -f docker-compose.voice.yml exec voice_robot bash
cd /workspace/omni_kit
source install/setup.bash
ros2 launch ur5_voice_app phase1_mvp.launch.py
```

별도 터미널에서 마이크를 실행한다.

```bash
docker compose -f docker-compose.voice.yml exec voice_robot bash
cd /workspace/omni_kit
source install/setup.bash
ros2 run stt_node audio_stub --mic
```

## 1. Pull 상태 테스트

`## 1`~`## 6`은 audit-only 스크립트로 현재 상태를 점검할 수 있다. 스크립트는 파일 삭제, Docker build, tag 승격, compose up, colcon build를 직접 실행하지 않고 <span style="color:#2563eb"><strong>OK</strong></span>, <span style="color:#f97316"><strong>WARN</strong></span>, <span style="color:#dc2626"><strong>FAIL</strong></span>을 출력한다.

```bash
./scripts/docker/test_voice_robot_integration.sh
./scripts/docker/test_voice_robot_integration.sh --expect-branch feature/vision_based_picking_integration
```

스크립트가 확인하는 항목:

- 현재 branch를 확인한다.
- `--expect-branch`가 주어지면 branch 이름이 일치해야 한다.
- upstream보다 behind 상태면 실패한다.
- unpushed commit 또는 local modification은 경고한다.
- `omni_kit/requirements.txt`에 `faster-whisper==1.2.1`, `ctranslate2==4.7.1` pin이 있어야 한다.
- `docker-compose.voice.yml`에 `VOICE_ROBOT_PROFILE: ${VOICE_ROBOT_PROFILE:-jjy}` fallback 문법이 있어야 한다.
- `docs/DOCKER_INTEGRATION.md`가 있어야 한다.

수동으로 같은 기준을 확인할 때는 아래 명령을 사용한다.

```bash
git branch --show-current
git status --short --branch
git rev-parse --abbrev-ref --symbolic-full-name '@{u}'
rg -n 'faster-whisper==1.2.1|ctranslate2==4.7.1' omni_kit/requirements.txt
rg -n 'VOICE_ROBOT_PROFILE: \$\{VOICE_ROBOT_PROFILE:-jjy\}' docker-compose.voice.yml
test -f docs/DOCKER_INTEGRATION.md
```

## 2. `.env`와 profile 테스트

compose 검증 기준은 기본 profile `jjy`다. 어떤 팀원 PC에서 실행하더라도 테스트는 `omni_kit/config/network/jjy.yaml` 기준으로 맞춘다.

```yaml
VOICE_ROBOT_PROFILE: ${VOICE_ROBOT_PROFILE:-jjy}
```

`docker-compose.voice.yml`은 fallback 문법을 쓰므로, `.env`나 현재 shell에 `VOICE_ROBOT_PROFILE`이 있으면 다른 profile로 바뀔 수 있다.

| PC | compose profile | 선택 yaml |
|---|---|---|
| 정지용 | `jjy` | `jjy.yaml` |
| 손동완 | `jjy` | `jjy.yaml` |
| 김경한 | `jjy` | `jjy.yaml` |

스크립트가 확인하는 항목:

- `.env`가 있어야 한다.
- `GMS_KEY`가 비어 있거나 placeholder 값이면 실패한다.
- `GMS_BASE_URL`과 `GMS_MODEL` 문자열은 audit 실패 조건으로 보지 않는다.
- `.env`와 shell에 `VOICE_ROBOT_PROFILE` override가 없어야 한다.
- `docker compose -f docker-compose.voice.yml config --quiet`가 통과해야 한다.
- compose 결과의 `VOICE_ROBOT_PROFILE`이 `jjy`로 resolve되어야 한다.

비밀값 출력 방지를 위해 전체 compose config를 공유하지 않는다. profile만 확인한다.

```bash
test -f .env
grep -q '^GMS_KEY=' .env
if grep -q '^VOICE_ROBOT_PROFILE=' .env; then
  echo "FAIL: remove VOICE_ROBOT_PROFILE from .env for jjy-default integration test"
  exit 1
fi
test -z "${VOICE_ROBOT_PROFILE+x}"
docker compose -f docker-compose.voice.yml config --quiet
docker compose -f docker-compose.voice.yml config | grep VOICE_ROBOT_PROFILE
```

## 3. Host preflight 테스트

팀원 PC에서 Docker, GPU, PulseAudio, optional X11 기본 조건을 확인한다.

스크립트가 확인하는 항목:

- Docker CLI와 Docker daemon에 접근할 수 있어야 한다.
- Docker Compose plugin이 있어야 한다.
- Docker NVIDIA runtime이 등록되어 있어야 한다.
- `nvidia-smi`가 성공해야 한다.
- `XDG_RUNTIME_DIR`, PulseAudio socket, PulseAudio cookie, `pactl info`가 정상이어야 한다.
- GUI 검증이 필요한 경우 `DISPLAY`와 `/tmp/.X11-unix` 상태를 확인한다.

수동 확인 명령:

```bash
docker version
docker compose version
docker ps

nvidia-smi
docker info --format '{{json .Runtimes}}' | grep nvidia

echo "$XDG_RUNTIME_DIR"
test -S "$XDG_RUNTIME_DIR/pulse/native"
test -f "$HOME/.config/pulse/cookie"
pactl info
```

RViz 또는 MoveIt GUI 확인까지 할 경우:

```bash
echo "$DISPLAY"
test -d /tmp/.X11-unix
```

## 4. Clean build 입력 테스트

이 섹션은 clean build를 실행하기 전후 상태가 기대한 입력 조건과 맞는지 확인한다. Docker build, tag 승격, 파일 삭제는 `## 0` 실행 절차에서만 수행한다.

스크립트가 확인하는 항목:

- `omni_kit/build`, `omni_kit/install`, `omni_kit/log`가 없어야 한다.
- 기존 `voice_robot:dev`가 있으면 백업 대상이라고 경고한다.
- `voice_robot:clean-candidate` 이미지가 있어야 한다.
- 후보 이미지 환경에 `GMS_KEY`, `TOKEN`, `PASSWORD`, `SECRET` 같은 secret-like key가 없어야 한다.

수동 확인 명령:

```bash
test ! -e omni_kit/build
test ! -e omni_kit/install
test ! -e omni_kit/log

docker image inspect voice_robot:dev >/dev/null 2>&1 && echo "WARN: backup voice_robot:dev before clean rebuild"
docker image inspect voice_robot:clean-candidate

if docker inspect --format '{{json .Config.Env}}' voice_robot:clean-candidate \
  | grep -E 'GMS_KEY|TOKEN|PASSWORD|SECRET'; then
  echo "FAIL: image env contains secret-like key"
  exit 1
else
  echo "OK: no secret-like key in image env"
fi
```

## 5. Candidate smoke 테스트

후보 이미지에서 Python, ROS2, STT/CUDA 환경을 확인한다.

스크립트가 확인하는 항목:

- `voice_robot:clean-candidate` 이미지가 있어야 한다.
- candidate container에서 `cv2`, `numpy`, `pyrealsense2`, `sounddevice`, `faster_whisper`, `ctranslate2`, `rclpy` import가 성공해야 한다.
- `numpy 1.26.4`, `faster_whisper 1.2.1`, `ctranslate2 4.7.1`이어야 한다.
- `scripts/stt_eval/check_env.py --device cuda --compute_type float16`이 exit code 0이어야 한다.

수동 smoke 명령:

```bash
docker run --rm --gpus all --entrypoint bash \
  -v "$PWD:/workspace" \
  -v "$HOME/.cache/huggingface:/root/.cache/huggingface" \
  -w /workspace/omni_kit \
  voice_robot:clean-candidate -lc '
set -e
source /opt/ros/humble/setup.bash
python3 - <<'"'"'PY'"'"'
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
'
```

## 6. Container 상태 테스트

compose 컨테이너와 ROS workspace 결과를 확인한다. compose up과 colcon build는 `## 0` 실행 절차에서 수행한다.

스크립트가 확인하는 항목:

- `voice_robot:dev` 이미지가 있어야 한다.
- compose config가 유효하고 runtime profile이 `jjy`로 resolve되어야 한다.
- `voice_robot` 컨테이너가 실행 중이어야 한다.
- 컨테이너 내부 `VOICE_ROBOT_PROFILE`이 `jjy`여야 한다.
- `stt_node`, `tts_node`, `llm_agent`, `ur5_voice_app` package prefix가 확인되어야 한다.
- `ros2 launch ur5_voice_app phase1_mvp.launch.py --show-args`가 성공해야 한다.
- 컨테이너 안에서 `pactl info`와 `sounddevice.query_devices()`가 성공해야 한다.

수동 확인 명령:

```bash
docker image inspect voice_robot:dev
docker compose -f docker-compose.voice.yml config --quiet
docker compose -f docker-compose.voice.yml config | grep 'VOICE_ROBOT_PROFILE: jjy'
docker compose -f docker-compose.voice.yml ps voice_robot
docker compose -f docker-compose.voice.yml exec voice_robot bash -lc 'test "$VOICE_ROBOT_PROFILE" = jjy'
```

컨테이너 안에서 ROS workspace와 launch args를 확인한다.

```bash
docker compose -f docker-compose.voice.yml exec voice_robot bash -lc '
set -e
cd /workspace/omni_kit
source /opt/ros/humble/setup.bash
test -f install/setup.bash
source install/setup.bash
ros2 pkg prefix stt_node
ros2 pkg prefix tts_node
ros2 pkg prefix llm_agent
ros2 pkg prefix ur5_voice_app
ros2 launch ur5_voice_app phase1_mvp.launch.py --show-args >/tmp/phase1_mvp_show_args.txt
'
```

오디오 장치를 확인한다.

```bash
docker compose -f docker-compose.voice.yml exec voice_robot pactl info
docker compose -f docker-compose.voice.yml exec voice_robot bash -lc '
python3 - <<'"'"'PY'"'"'
import sounddevice as sd
devices = sd.query_devices()
if len(devices) == 0:
    raise SystemExit("no sounddevice devices found")
print(devices)
PY
'
```

## 7. Hardware acceptance 테스트

아래 단계는 완전 자동화 대상이 아니다. 로봇, 그리퍼, 펜던트, 마이크, 스피커 상태를 사람이 확인한다.

네트워크 확인:

```bash
hostname -I
ping -c 3 192.168.1.11
ping -c 3 192.168.1.1
```

펜던트 확인:

1. PolyScope에서 External Control program이 로드되어 있어야 한다.
2. External Control Host IP가 팀원 PC의 `192.168.1.x` IP와 같아야 한다.
3. launch 후 펜던트에서 Play를 누르면 `Robot connected to reverse interface. Ready to receive control commands.`가 보여야 한다.

기대 로그:

- `[network] config:`가 기대한 yaml을 가리킨다.
- UR driver fatal이 없다.
- OnRobot 연결 오류가 없다.
- sentinel이 펜던트 Play 후 종료된다.
- voice stack이 기동되고 greeting TTS가 출력된다.

최소 발화 시나리오:

1. "안녕하세요"
2. "1번에서 5번으로 옮겨줘"
3. "그렇게 해줘"

통과 기준:

- STT transcript가 `/voice/transcript`로 publish된다.
- LLM이 confirm 흐름에 진입한다.
- 확인 발화 후 실제 `/ur5_command` 또는 대응 실행 흐름이 발생한다.
- TTS 응답이 들린다.

## 8. 실패 분류

| 실패 지점 | 우선 확인 |
|---|---|
| `docker compose config --quiet` 실패 | `.env`, compose syntax, `${XDG_RUNTIME_DIR}` |
| `unknown runtime: nvidia` | nvidia-container-toolkit, Docker daemon restart |
| clean build 실패 | apt/pip/vcs 네트워크, `omni_kit/requirements.txt` pin |
| secret inspect 실패 | `docker commit` 유래 이미지 또는 Dockerfile ENV 오염 |
| STT CUDA 실패 | `nvidia-smi`, `--gpus all`, `faster-whisper/ctranslate2` 버전 |
| `colcon build` 실패 | stale `build/install/log`, host에서 colcon 실행한 잔재 |
| UR driver timeout | 펜던트 External Control Host IP, Play 상태 |
| OnRobot 연결 실패 | `gripper.compute_box_ip`, Compute Box ping |
| LLM 실패 | `.env`의 `GMS_KEY`, GMS network |
