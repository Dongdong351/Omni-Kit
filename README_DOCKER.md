# Phase 1.5-β Docker 시연 가이드

동료 PC에서 git pull 후 환경 의존성 함정 회피 — 단일 컨테이너 진입으로 Phase 1 MVP 시연 흐름 재현.

> **범위**: Phase 1.5-β 단일 컨테이너 (`docker-compose.voice.yml`) 한정. 기존 웹 트랙 (`docker-compose.yml` — postgres / redis / mosquitto / backend / ai-agent / sensevoice / nginx)은 무관 (D-19 영역 자율성). Phase 1.5+ docker-compose 멀티 컨테이너 진화 + sensevoice 백엔드 도입 (D-28)은 별 트랙.

다른 팀원 PC에서 pull 후 clean build 재현성을 검증할 때는 [Docker Integration 테스트 가이드](docs/DOCKER_INTEGRATION.md)를 따른다.

---

## 1. 사전 셋업 (한 번만)

### 1.1 호스트 OS / 드라이버

- Ubuntu 22.04 (lab 표준 — 다른 배포판은 검증 X)
- NVIDIA Driver 설치 + `nvidia-smi` 통과 검증
- nvidia-container-toolkit 설치 + Docker daemon 재시작
  ```bash
  sudo apt install -y nvidia-container-toolkit
  sudo nvidia-ctk runtime configure --runtime=docker
  sudo systemctl restart docker
  ```
- Docker Compose plugin 기반 `docker compose` 명령 사용 가능
  ```bash
  docker version
  docker compose version
  docker compose -f docker-compose.voice.yml config --quiet
  ```
  검증 기준 환경: Docker 29.4.0 + Docker Compose v5.1.1. 정확한 버전 숫자보다 위 기능 체크 통과를 우선한다.
- 본인 user를 `docker` group 추가 (sudo 없이 docker 박을 흐름):
  ```bash
  sudo usermod -aG docker $USER
  newgrp docker
  ```

### 1.2 저장소 clone + .env 박는 거

```bash
git clone <gitlab-url> ~/workspaces/voice_robot
cd ~/workspaces/voice_robot
git checkout develop && git pull

cp .env.example .env
# .env 박힌 본문에서 GMS_KEY 채움 — 정지용이 별도 공유.
# GMS_BASE_URL / GMS_MODEL은 기본값 권장. audit script는 두 값 정합성을 실패 조건으로 보지 않음.
```

### 1.3 네트워크 profile 선택 (D-29 yaml-driven launch 4-tier)

```bash
hostname -I            # 본인 PC IP 확인 (192.168.1.x)
ls omni_kit/config/network/    # 박힌 yaml 목록
```

| PC | IP | 매칭 yaml | 비고 |
|---|---|---|---|
| 정지용 | `192.168.1.101` | `jjy.yaml` | compose 기본 profile |
| 손동완 | `192.168.1.100` | `sdw.yaml` | `.env` override 필요 |
| 김경한 | `192.168.1.102` | `kkh.yaml` | `.env` override 필요 |

`docker-compose.voice.yml` 실행 기본 profile은 `jjy`다. 따라서 compose 흐름은 별도 override가 없으면 `jjy.yaml`을 우선 사용한다. 다른 팀원 PC에서는 `.env`에 본인 profile을 명시한다.

```bash
# 예: 손동완 PC
VOICE_ROBOT_PROFILE=sdw

# 예: 김경한 PC
VOICE_ROBOT_PROFILE=kkh
```

`phase1_mvp.launch.py`의 profile 선택 우선순위는 다음이다.

1. CLI `config_profile:=<name>`
2. 환경 변수 `VOICE_ROBOT_PROFILE=<name>`
3. PC IP 자동 감지: `hostname -I` 결과와 `network/*.yaml`의 `pc.ip_cidr` 매칭
4. `sample.yaml` fallback

즉 IP 자동 감지는 `VOICE_ROBOT_PROFILE`이 비어 있거나 잘못된 profile을 가리킬 때만 fallback으로 동작한다. `pc.ip_cidr`는 profile 선택용이고, 실제 로봇 연결은 선택된 yaml의 `robot_controller.ip`, `gripper.compute_box_ip` 값을 사용한다.

### 1.4 펜던트 (UR PolyScope) External Control 갱신

- 펜던트 PolyScope External Control program 진입
- Host IP = **본인 PC IP** (예: `192.168.1.101`) 박는 거 + Program 저장
- ping 검증 (UR5 + Compute Box 둘 다 0% loss):
  ```bash
  ping -c 3 192.168.1.11    # UR5
  ping -c 3 192.168.1.1     # OnRobot Compute Box
  ```

### 1.5 host PulseAudio 검증 (마이크 / 스피커 흐름)

```bash
echo $XDG_RUNTIME_DIR     # /run/user/1000 (또는 본인 uid) 박혀있어야 정합
ls $XDG_RUNTIME_DIR/pulse/native    # socket 박혀있는지 검증
ls ~/.config/pulse/cookie           # cookie 박혀있는지 검증
pactl info                          # `Server Protocol Version 35` + `Is Local: yes` 박혀있어야 정합
```

함정 인지: 헤드리스 SSH 진입 흐름은 `XDG_RUNTIME_DIR` 박지 마 박힘 — 본인이 박음 (`export XDG_RUNTIME_DIR=/run/user/$(id -u)`). 일반 desktop login session은 자동 박힘.

### 1.6 (다른 PC에서 첫 진입 시) stale build cache 정리

다른 PC에서 git clone 직후 또는 호스트 shell에서 직전에 `colcon build`를 시도한 잔재가 있으면, 컨테이너 안 빌드와 절대경로 mismatch가 발생합니다 (T-27).

```bash
# 호스트 shell (컨테이너 진입 전, 첫 진입 시점만)
cd ~/workspaces/voice_robot
rm -rf omni_kit/build omni_kit/install omni_kit/log
```

> ⚠️ **호스트 shell에서 `colcon build` 직접 실행 금지**. 본 컨테이너는 환경 의존성 0이 의도이며, 빌드는 반드시 §2.3 흐름(컨테이너 안 진입 후)으로만 실행해야 절대경로가 `/workspace/omni_kit/...` 로 정합합니다. 호스트 `~/.bashrc`에 옛 ROS workspace(`tesla_ws`, `gae_ws` 등) source가 박혀있으면 호스트 shell에서 not found 메시지가 노출되지만, 컨테이너 안 ~/.bashrc는 영향 없음 (이미지 leak 무관).

### 1.7 빌드 통과 검증 (Python `PackageNotFoundError` 회피)

§2.3 컨테이너 안 `colcon build` 박은 후 마지막 line 검증:

```
Summary: 26 packages finished [Xm Ys]
```

`Failed` / `Aborted` 박힌 시점 = launch 박지 마. 부분 빌드(특히 빌드 도중 `Ctrl+C` 박은 시점)가 박힌 시점 Python ament 패키지(`stt_node` / `tts_node` / `llm_agent` / `ur5_voice_app` / `ur5_waypoint_controller`)의 `setup.py develop` 흐름 통과 X = egg-link metadata(`<pkg>.egg-link`) 누락 → launch 진입 시 `PackageNotFoundError: No package metadata was found for <pkg>` 함정 (T-27 cluster 함정 2).

검증 (컨테이너 안 — egg-link 직접 박힘 검증):
```bash
ls /workspace/omni_kit/install/stt_node/lib/python3.10/site-packages/stt-node.egg-link
# 박혀있어야 정합 — 빌드 통과 시점 박힘
cat /workspace/omni_kit/install/stt_node/lib/python3.10/site-packages/stt-node.egg-link
# /workspace/omni_kit/build/stt_node 박혀있어야 정합 (컨테이너 안 절대경로)
```

### 1.8 펜던트 사전 검증 (UR Driver RTDE configuration timeout 회피)

§2.4 launch 박기 직전 펜던트 PolyScope 박은 거 검증:

1. **External Control 프로그램**이 PolyScope에 박혀있는 거 (Program 탭에서 Add → URCaps → External Control 박은 거)
2. **External Control 프로그램 안 Host IP** = 본인 PC IP (`hostname -I` 박힌 IP — 예: `192.168.1.100`)
3. **▶ Play 박은 후** PolyScope 화면에 `Robot connected to reverse interface. Ready to receive control commands.` 박힌 거

박지 마 박힌 시점 launch 박힌 후:
```
[ur_ros2_control_node-1] [FATAL] Could not get configuration package within timeout, 
                                  are you connected to the robot?(Configured timeout: 1 sec)
```

함정 인지: Dashboard(29999) 진입은 펜던트 ▶ Play 박지 마 박힌 시점도 통과(robot connect 로그 박힘) 단 RTDE(30004) 진입은 External Control program이 active(▶ Play 박힘) 박혀야만 통과. Dashboard 통과 = External Control 통과 X — 별 검증 필요.

---

## 2. 시연 흐름 (반복 박는 거)

### 2.1 image build (한 번만)

일반 개발/시연 진입:

```bash
cd ~/workspaces/voice_robot
docker compose -f docker-compose.voice.yml build
```

최종 개발 이미지는 `voice_robot:dev` 하나를 사용한다. voice/RealSense/RViz 흐름 모두 repo를 컨테이너 안 `/workspace`에 mount하고 ROS workspace는 `/workspace/omni_kit`로 맞춘다.

견적:
- Layer 1 (apt: ROS2 Humble + RViz + ffmpeg + 빌드 도구) — ~5~7분
- Layer 2 (pip: faster-whisper + edge-tts + anthropic 등) — ~2~3분
- Layer 2b (RealSense DDS-enabled pyrealsense2 + debug tools) — 장비/네트워크 상태에 따라 수분 이상
- Layer 3 (vcs import + post_vcs_import.sh + rosdep) — ~3~5분
- Layer 4 (외부 패키지 colcon build — UR Driver / OnRobot 등) — ~3~5분

팀 공유용 image를 만들거나 기존 `voice_robot:dev` tag가 오염됐다고 의심되면 clean build + 후보 검증 후 승격한다.

```bash
# 1. 현재 정상 동작 image 보존
docker tag voice_robot:dev "voice_robot:dev-before-cleanbuild-$(date +%Y%m%d-%H%M%S)"

# 2. 후보 image를 별도 tag로 no-cache build
docker build --no-cache -t voice_robot:clean-candidate .

# 3. image config에 runtime secret이 박히지 않았는지 확인
if docker inspect --format '{{json .Config.Env}}' voice_robot:clean-candidate \
  | grep -E 'GMS_KEY|TOKEN|PASSWORD|SECRET'; then
  echo "FAIL: image env contains a secret-like key"
  exit 1
else
  echo "OK: no secret-like key in image env"
fi

# 4. 후보 smoke 통과 후에만 dev tag로 승격
docker tag voice_robot:clean-candidate voice_robot:dev
```

`docker commit`으로 만든 image는 공유하지 않는다. `.env`, GMS key, 개인 runtime 환경이 image config에 남을 수 있다.

후보 image 기본 smoke:

```bash
docker run --rm --entrypoint bash voice_robot:clean-candidate -lc '
source /opt/ros/humble/setup.bash
python3 - <<'"'"'PY'"'"'
import cv2, numpy, pyrealsense2, sounddevice, faster_whisper, ctranslate2, rclpy
print("cv2", cv2.__version__)
print("numpy", numpy.__version__)
print("faster_whisper", faster_whisper.__version__)
print("ctranslate2", ctranslate2.__version__)
PY
'
```

### 2.2 컨테이너 진입

```bash
docker compose -f docker-compose.voice.yml up -d
docker compose -f docker-compose.voice.yml exec voice_robot bash
```

`exec bash` 박은 시점 `~/.bashrc` 자동 source 박힘 (3-layer overlay):
- `/opt/ros/humble/setup.bash`
- `/opt/voice_robot_ws/omni_kit/install/setup.bash` (image-baked 외부 패키지)
- `/workspace/omni_kit/install/setup.bash` (host bind-mount 우리 패키지 — 첫 진입 시점 박지 마 박힘)
- cwd `/workspace/omni_kit` 자동 진입

### 2.3 우리 패키지 colcon build (컨테이너 안 — 첫 진입 또는 코드 변경 시)

```bash
cd /workspace/omni_kit
rm -rf build install log    # host volume mount = host 산출물 동시 삭제 정합 (T-09)
colcon build --symlink-install     # ~3~5분 (26 packages)
source install/setup.bash
```

함정 인지: `--symlink-install` = host 코드 박은 시점 컨테이너 안 install dir 자동 반영 = live dev 정합. 단 setup.py·CMake 변경 시점 재빌드 필수.

### 2.4 phase1_mvp.launch.py 진입

```bash
ros2 launch ur5_voice_app phase1_mvp.launch.py
```

진입 흐름 (Session 8a 정합):
- compose 기본값 기준 `VOICE_ROBOT_PROFILE=jjy` → `jjy.yaml` 로드
- 다른 팀원은 `.env`의 `VOICE_ROBOT_PROFILE` 또는 launch `config_profile:=<name>`으로 본인 yaml 선택
- ur_control + onrobot + ur_moveit + slot_runner + sentinel 진입
- sentinel `/io_and_status_controller/robot_program_running` wait 박힘

### 2.5 펜던트 ▶ Play (5분 안 — T-17 idle timeout 회피)

- 펜던트 PolyScope External Control program ▶ Play 박음
- sentinel exit + voice_stack chain 진입 + Greeting 발화 ("안녕하세요. UR5 로봇 팔 준비 되었습니다.")
- LLM warm-up 박힘 (~1160ms — Session 8a 정합)

### 2.6 마이크 진입 (별 터미널)

```bash
docker compose -f docker-compose.voice.yml exec voice_robot bash
ros2 run stt_node audio_stub --mic
```

### 2.7 시연 흐름 박을 거

12 발화 시연 흐름 (Session 7 정합) — 본인 페이스 박을 거:
1. "안녕하세요" — warm-up 통과 검증
2. "1번에서 5번으로 옮겨줘" — confirm_with_user 진입
3. "그렇게 해줘" — 자연 응답 yes 매칭 + 실기 픽플
4. (이후 multi-turn / 역픽플 / ask_clarification / 회상 / 종료 인사)

### 2.8 종료

```bash
# 호스트 shell
docker compose -f docker-compose.voice.yml down
```

### 2.9 CPU 배포 (GPU 없는 환경 — EC2 / 동료 PC)

GPU 없는 환경 (EC2 또는 GPU 미장착 동료 PC) 에서는 별도 compose 파일 + base image build-arg 흐름으로 진입한다. 본 path 는 `stt_node` 의 STT_* env override 레이어 (`omni_kit/src/voice/stt_node/stt_node/stt_node.py:48-66`) 를 활용 — 코드 변경 0건으로 device=cpu + compute_type=int8 + 지연 튜닝 옵션 4가지가 한꺼번에 박힌다.

```bash
# 호스트 shell — 첫 진입
cd ~/workspaces/voice_robot

# 1. .env 박는 거 (GPU 흐름과 동일 — GMS_KEY 채움)
cp .env.example .env  # 이미 있으면 skip
${EDITOR:-nano} .env

# 2. 이미지 build (BASE_IMAGE = ubuntu:22.04 로 CUDA base 우회)
docker compose -f docker-compose.voice.cpu.yml build

# 3. 컨테이너 진입
docker compose -f docker-compose.voice.cpu.yml up -d
docker compose -f docker-compose.voice.cpu.yml exec voice_robot bash

# 4. (컨테이너 안) 우리 패키지 build
cd /workspace/omni_kit && colcon build --symlink-install
source install/setup.bash

# 5. voice_stack launch — STT 측 device=cpu / compute_type=int8 등은
#    compose env (STT_DEVICE / STT_COMPUTE_TYPE / STT_BEAM_SIZE /
#    STT_CONDITION_ON_PREVIOUS_TEXT / STT_WITHOUT_TIMESTAMPS /
#    STT_CPU_THREADS) 가 declare-time override 처리.
ros2 launch ur5_voice_app voice_stack.launch.py use_stt:=true use_audio_gateway:=false log_level:=info

# 6. (별 터미널, 컨테이너 안) 마이크 진입
ros2 run stt_node audio_stub --mic
```

CPU 변형 측 STT env override 본문 (compose 안 `environment:` 블록):

| env var | 값 | 효과 |
|---|---|---|
| `STT_DEVICE` | `cpu` | WhisperModel(device=cpu) |
| `STT_COMPUTE_TYPE` | `int8` | CT2 int8 quantization |
| `STT_BEAM_SIZE` | `1` | greedy decoding (대비 default=5) |
| `STT_CONDITION_ON_PREVIOUS_TEXT` | `false` | utterance 간 컨텍스트 격리 |
| `STT_WITHOUT_TIMESTAMPS` | `true` | segment timestamp skip (~5-10% speedup) |
| `STT_CPU_THREADS` | `4` | CT2 cpu_threads 명시 (EC2 vCPU 수에 맞춰 조정) |

종료는 GPU 흐름과 동일: `docker compose -f docker-compose.voice.cpu.yml down`.

지연 측정은 `scripts/stt_eval/check_env.py --device cpu --compute_type int8 --trials 10 --wavs scripts/stt_eval/samples` 흐름이 정합 — 한국어 wav 측 측정용 디렉토리 `scripts/stt_eval/samples/` 가 박혀 있다 (사용자 직접 wav 박는 자리, `.gitignore` 처리됨).

---

## 3. 함정 인지

### T-17 — UR External Control idle timeout

slot_runner Pick Ready 박힌 후 idle 5분 넘기면 펜던트 자체 stop. 5분 안 첫 발화 박음 → External Control 활성 유지. idle 박힌 후 복구 = 펜던트 ▶ Play 다시 박음.

### D-29 — yaml-driven launch 4-tier

compose 기본값은 `VOICE_ROBOT_PROFILE=jjy`라서 `jjy.yaml`이 우선 선택된다. 다른 팀원 PC에서 이 값을 바꾸지 않으면 PC IP가 달라도 `jjy.yaml`로 진입한다.

회피: `.env`에 본인 profile을 명시한다.

```bash
VOICE_ROBOT_PROFILE=sdw   # 손동완 PC
VOICE_ROBOT_PROFILE=kkh   # 김경한 PC
```

`VOICE_ROBOT_PROFILE`이 비어 있거나 잘못된 profile을 가리킬 때만 `hostname -I`와 `pc.ip_cidr` 매칭 기반 자동 감지가 fallback으로 동작한다. 이 자동 감지도 실패하면 `sample.yaml` fallback warning이 뜨고 IP 정합이 깨질 수 있다.

### D-25 — voice_stack 2 instance self-check

`exec bash` 두 번 박은 후 phase1_mvp.launch.py 동시 진입 시점 self-check 발동 → FATAL DUPLICATE NODE.

cleanup (호스트 shell — 컨테이너 안 박지 마):
```bash
docker compose -f docker-compose.voice.yml restart
```

또는 컨테이너 안 vsclean 흐름 (Phase 1 정합):
```bash
pkill -9 -f 'voice_stack|llm_agent_node|tts_node|stt_node|audio_stub'
ros2 daemon stop
rm -f /dev/shm/fastrtps_* /dev/shm/sem.fastrtps_*
ros2 daemon start
```

### PulseAudio passthrough — `${XDG_RUNTIME_DIR}` host shell 의존

docker-compose.voice.yml 본문에 박힌 `${XDG_RUNTIME_DIR}/pulse/native` = host shell 환경 변수 박혀있어야 정합. desktop login session 자동 박힘 / 헤드리스 SSH 박지 마 박힘 → 본인이 박음:
```bash
export XDG_RUNTIME_DIR=/run/user/$(id -u)
docker compose -f docker-compose.voice.yml up -d
```

검증:
```bash
docker compose -f docker-compose.voice.yml exec voice_robot pactl info
# `Is Local: yes` + `Server Protocol Version 35` 박혀있어야 정합
```

### CUDA 12 cuBLAS + cuDNN 의존 — base image cudnn-runtime variant

본 image base = `nvidia/cuda:12.6.3-cudnn-runtime-ubuntu22.04` 박혀있어야 정합. faster-whisper 1.2.1 + CT2 4.7.1 wheel = CUDA 12 cuBLAS + cuDNN 의존 박힌 흐름. CUDA 13 base 박힌 시점 STT transcribe `libcublas.so.12 not found` 함정 발동 (§4 troubleshooting 본문). host NVIDIA Driver 580.x = CUDA 12 + 13 둘 다 호환 = host 환경 추가 패키지 박지 마 (host 무관).

`omni_kit/requirements.txt`는 clean build 재현성을 위해 주요 Python runtime을 현재 검증 image 기준으로 고정한다. 특히 `faster-whisper==1.2.1`, `ctranslate2==4.7.1`, `numpy==1.26.4` 조합을 유지한다.

### sounddevice ALSA → PulseAudio redirect — Dockerfile + tts_node 통합 흐름

본 image + tts_node 박힌 흐름 정합 (commit `2450e14` — T-26 보강):

1. **Dockerfile Layer 1b** — `libasound2-plugins` apt 박혀있어야 정합 (ALSA type pulse plugin)
2. **Dockerfile** — `/etc/asound.conf` 박혀있어야 정합 (`pcm.!default type pulse` + `fallback "sysdefault"`)
3. **tts_node `__init__`** — `sd.default.device = "default"` 박혀있어야 정합

컨테이너 안 sounddevice가 PulseAudio 박지 않고 ALSA hw 직접 진입 박는 시점 sample rate 함정 (default 48kHz vs 24kHz playback) → `paInvalidSampleRate` (§4 troubleshooting 본문). 직전 fix `sd.default.device='pulse'` (commit `9de991f`)는 PortAudio device list에서 `'pulse'` 매칭 박지 마 박힌 함정 — `libasound2-plugins` + `/etc/asound.conf` 박힌 후 ALSA `'default'` device가 PulseAudio 자동 redirect 박는 흐름 정합.

host 환경 = PulseAudio default 박혀있어서 본 fix 박힌 후도 정합 (영향 0).

### GPU 없는 동료 환경 — Phase 1.5+ sensevoice 백엔드 (D-28)

본 컨테이너는 nvidia/cuda base + faster-whisper GPU 추론 의존 = GPU 필수. GPU 없는 동료 PC는 Phase 1.5+ STT_BACKEND swap 박혀야 진입 정합 (D-28 합의 흐름) — 현재 Phase 1.5-β 범위 X.

---

## 4. troubleshooting

### `docker compose build` 실패 — vcs import 단계

증상: Layer 3 vcs import 시점 GitHub clone 실패 / network timeout.

원인: 동료 환경 SSAFY 사내 proxy 또는 외부 GitHub 막힘 함정.

회피: 본인 PC에서 `omni_kit/dependencies.repos` 본문 박힌 vcs source 직접 clone + image build 박는 흐름.

### `docker compose up -d` — `unknown runtime: nvidia`

원인: nvidia-container-toolkit 미설치 또는 Docker daemon 재시작 박지 마.

회피: §1.1 nvidia-container-toolkit 단계 박은 거 검증.

### 컨테이너 안 `colcon build` 실패 — 손동완 머지 후 stale cache (T-09)

회피: `rm -rf build install log` 박은 후 재빌드.

### T-27 — 다른 PC clone 직후 첫 진입 함정 cluster (build cache mismatch / 빌드 통과 X / 펜던트 사전 검증 X)

본 cluster는 동료 PC 첫 진입 시점 박힌 함정 3개 통합. 진입 path 자연스러운 시점은 §1.6 / §1.7 / §1.8 사전 박은 후 §2.3 / §2.4 흐름 박는 거.

#### 함정 1 — colcon build 절대경로 mismatch / 호스트 ~/.bashrc leak

증상:
- 컨테이너 안 `colcon build` 시점 직전 사용자 절대경로(예: `/home/<other-user>/...`) 박힌 cmake cache 매칭 실패
- 호스트 shell 진입 시점 `not found: "/home/<other-user>/<other-ws>/install/local_setup.bash"` 박힘 (호스트 ~/.bashrc의 옛 ROS workspace source — `tesla_ws`, `gae_ws` 등 — 잔재가 호스트 shell에서 노출)
- `/workspace/omni_kit/install/<pkg>/share/<pkg>/local_setup.bash` 일부 누락 (호스트에서 부분 build 후 중단된 잔재)

원인: 동료가 컨테이너 진입 전 호스트 shell에서 `colcon build`를 직접 시도한 결과 호스트 절대경로 + 호스트 ROS 환경이 build artifact에 박힘. 컨테이너 안 cwd `/workspace/...`와 mismatch. 호스트 ~/.bashrc의 옛 ROS workspace source 줄은 호스트 shell에서만 노출되며, 컨테이너 안 ~/.bashrc는 영향 없음 (이미지 leak 아님 — Dockerfile heredoc으로 박힌 3-layer overlay 정합).

회피:
1. 호스트 shell에서 `cd ~/workspaces/voice_robot && rm -rf omni_kit/build omni_kit/install omni_kit/log` 박은 후 컨테이너 안에서만 build (§1.6 + §2.3)
2. 호스트 shell에서 `colcon build` 직접 실행 금지 — 본 컨테이너 흐름의 의도(환경 의존성 0)는 호스트에서 ROS 빌드 도구를 박지 않는 것
3. 호스트 ~/.bashrc에 옛 workspace source 줄이 박혀있어도 컨테이너 안에서 작업할 때는 영향 없음 — 호스트 shell에서 노출되는 not found 메시지는 무시 가능

검증 (호스트 shell):
```bash
# git에 build/install/log 박혀있지 않은 거 검증 (정합)
git ls-files | grep -E "^omni_kit/(build|install|log)/"
# (빈 출력 정합)
```

검증 (컨테이너 안 — ~/.bashrc 정합도):
```bash
docker compose -f docker-compose.voice.yml exec voice_robot bash -c "cat ~/.bashrc"
# 박혀있어야 정합:
# source /opt/ros/humble/setup.bash
# [ -f /opt/voice_robot_ws/omni_kit/install/setup.bash ] && source ...
# [ -f /workspace/omni_kit/install/setup.bash ] && source ...
# cd /workspace/omni_kit
```

#### 함정 2 — Python `PackageNotFoundError` (모든 노드)

증상:
```
[stt_node-17] importlib.metadata.PackageNotFoundError: No package metadata was found for stt-node
[tts_node-19] PackageNotFoundError: No package metadata was found for tts-node
[llm_agent_node-18] PackageNotFoundError: No package metadata was found for llm-agent
[joint_state_sentinel-11] PackageNotFoundError: No package metadata was found for ur5-voice-app
[slot_runner-16] PackageNotFoundError: No package metadata was found for ur5-waypoint-controller
```

원인: `colcon build --symlink-install` 박은 흐름이 Python ament 패키지에 대해 `setup.py develop` 흐름 통과 후 egg-link metadata(`<pkg>.egg-link`) 박는 거. 빌드 도중 `Ctrl+C` 박은 시점 또는 일부 패키지 `Failed` 박힌 시점 = `setup.py develop` 통과 X = egg-link 누락 → launch 진입 시 import 시점 함정.

회피:
1. `colcon build` 박은 후 마지막 line `Summary: N packages finished` 검증. `Failed` / `Aborted` 박힌 시점 = launch 박지 마.
2. 빌드 도중 `Ctrl+C` 박지 마 — 박은 시점 `rm -rf build install log` 박은 후 재빌드.
3. 의심 시점 egg-link 직접 박힘 검증:
   ```bash
   ls /workspace/omni_kit/install/stt_node/lib/python3.10/site-packages/stt-node.egg-link
   # 박혀있어야 정합
   cat /workspace/omni_kit/install/stt_node/lib/python3.10/site-packages/stt-node.egg-link
   # /workspace/omni_kit/build/stt_node 박혀있어야 정합 (컨테이너 안 절대경로)
   ```

#### 함정 3 — UR Driver `Could not get configuration package within timeout`

증상:
```
[ur_ros2_control_node-1] [FATAL] Could not get configuration package within timeout, 
                                  are you connected to the robot?(Configured timeout: 1 sec)
```

원인:
- Dashboard(29999) 진입은 통과 (펜던트 ▶ Play 박지 마 박힌 시점도 robot connect 로그 박힘 — Dashboard 측 manage protocol 흐름)
- RTDE(30004) 진입은 펜던트 External Control program이 active(▶ Play 박힘) 박혀야만 통과
- 펜던트 ▶ Play 박지 마 박힘 또는 External Control program 안 Host IP가 본인 PC IP 박지 마 박힘 = RTDE configuration package 박지 마 박힘 → 1초 timeout

회피:
1. 펜던트 PolyScope External Control program 안 Host IP = 본인 PC IP 검증 (`hostname -I` 박힌 IP 정합)
2. 펜던트 ▶ Play 박은 후 PolyScope 화면 `Robot connected to reverse interface. Ready to receive control commands.` 박힌 거 검증 (이 로그가 RTDE 진입 통과 마커)
3. launch 박기 직전 사전 검증 — §1.8 흐름 정합

함정 인지: Dashboard 통과 ≠ RTDE 통과. Dashboard ping이 통과해도 External Control program 박지 마 박힌 시점 RTDE configuration 박지 마. 본인이 직전에 Add → URCaps → External Control 박은 거 + Host IP 본인 PC IP + ▶ Play 3가지 정합 박혀야만 launch 통과.

### 컨테이너 안 `ros2 launch` — `arecord -l` 박힌 채 `parecord` Connection refused

원인: PulseAudio passthrough 박지 마 박힌 시점 + ALSA direct 흐름 박힌 시점 (host PulseAudio가 디바이스 점유).

회피: §1.5 host PulseAudio 검증 + 컨테이너 재진입 (`docker compose down + up -d`).

### 컨테이너 안 첫 발화 무응답 — TTS `ffmpeg not available`

원인: image rebuild 박지 마 박힌 시점 (사전 fix 박은 image 정합 X).

회피: `docker compose build` 다시 박는 거 (no-cache 박을 필요 X — Layer 1 ffmpeg apt 박힌 image 통과 정합).

### STT transcribe 실패 — `Library libcublas.so.12 is not found or cannot be loaded`

증상: phase1_mvp.launch.py 진입 통과 + faster-whisper 모델 로드 통과 단 첫 발화 시점 STT transcribe 진입 박은 후 `transcribe failed: Library libcublas.so.12 is not found or cannot be loaded` 박힘.

원인:
- faster-whisper 1.2.1 backend = CTranslate2 (CT2) 4.7.1 wheel = CUDA 12 cuBLAS + cuDNN 의존
- 본 image 박힌 base가 CUDA 13 박힌 시점 = `libcublas.so.13` 박힘 + `libcublas.so.12` 미박힘 = mismatch

회피: Dockerfile base image `nvidia/cuda:12.6.3-cudnn-runtime-ubuntu22.04` 박혀있는 거 검증. CUDA 13 base 박힌 시점 본 함정 발동.

검증 (컨테이너 안):
```bash
ldconfig -p | grep -E 'libcublas|libcudnn'
# libcublas.so.12 + libcudnn*.so* 박혀있어야 정합
```

인지: host NVIDIA Driver 580.x = CUDA 12 + 13 forward compatibility = host 환경 추가 패키지 박지 마 (host 무관). Phase 1.5+ CT2 5.x (CUDA 13 지원) 진입 시점 base swap 자유.

### TTS 첫 발화 — `sounddevice playback failed: Invalid sample rate [PaErrorCode -9997]`

증상: tts_node init 통과 (`tts_node ready` 박힘) + edge-tts mp3 fetch + ffmpeg decode 통과 단 sounddevice playback 시점 `Invalid sample rate` 함정.

원인:
- 컨테이너 안 sounddevice (PortAudio backend)가 PulseAudio 박지 않고 ALSA hw 직접 진입 박는 거
- ALSA hw default sample rate = 48000 Hz (`< 0 sof-hda-dsp` device, `default_samplerate: 48000.0`)
- tts_node playback target = 24000 Hz (edge-tts mp3 → ffmpeg decode 24kHz mono)
- ALSA hw가 24kHz playback 박지 마 박는 함정 → `paInvalidSampleRate`

회피 (T-26 보강 — commit `2450e14`): 3개 본문 통합 박혀있어야 정합:
1. Dockerfile Layer 1b — `libasound2-plugins` apt 박힘
2. Dockerfile — `/etc/asound.conf` 박힘 (ALSA default → PulseAudio redirect + sysdefault fallback)
3. tts_node init — `sd.default.device = "default"` 박힘

ALSA `'default'` device가 PulseAudio 자동 redirect 박는 흐름 = host PulseAudio daemon이 24kHz → 48kHz resampling 자동 박음.

검증 (컨테이너 안):
```bash
# 1. asound.conf 박힘 검증
cat /etc/asound.conf
# pcm.!default { type pulse; fallback "sysdefault" } 박혀있어야 정합

# 2. sounddevice device list 검증
python3 -c "import sounddevice as sd; print(sd.query_devices())"
# `pulse` + `default` device 박혀있어야 정합 — `* N default` 박힘 (default device 표시)

# 3. 24kHz playback 검증
python3 -c "
import sounddevice as sd, numpy as np
sd.default.device = 'default'
beep = np.sin(2*np.pi*440*np.linspace(0, 0.5, 12000)).astype(np.float32)
sd.play(beep, samplerate=24000, blocking=True)
print('playback 통과')
"
```

인지:
- 직전 fix `sd.default.device = "pulse"` (commit `9de991f`)는 함정 박혔던 거 — PortAudio device list에서 `'pulse'` 매칭 박지 마 박힌 함정 (`ValueError: No output device matching 'pulse'`). `libasound2-plugins` + `/etc/asound.conf` 미박힘 흐름이 원인.
- host 환경 (Session 7·8a 본인 시연 흐름) = PulseAudio default 박혀있어서 본 fix 박은 후도 정합 (영향 0).
- 헤드리스 SSH 환경 + PulseAudio 박지 마 박힌 시점 = `sysdefault` fallback 박힘 (best-effort).

---

## 5. 본 가이드 갱신 시점

- 팀원 profile yaml/IP가 바뀌는 시점 — §1.3 표 갱신
- Phase 1.5+ docker-compose 멀티 컨테이너 진화 — 별 README 박을 거 (본 README은 단일 컨테이너 한정)
- sensevoice 백엔드 도입 (D-28) — STT_BACKEND swap 흐름 본문 추가

---

본 README은 Phase 1.5-β Docker 컨테이너화 (Session 10) 진입 시점 박힌 거. Phase 1 시연 자체 흐름은 [private/PROJECT_BRIEF.md](private/PROJECT_BRIEF.md) §17 + Session 8a 정합 (단 private/은 비공개 자료 — 동료 가용 X, 본 README이 동료 진입 표준).
