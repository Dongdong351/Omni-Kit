# Vision Waypoint tmux Launcher Guide

이 문서는 `scripts/vision/vision_waypoint_test_tmux.sh` 실행 방법과 사용 가능한
파라미터를 정리한다.

`tmux`는 터미널 세션과 분할 화면을 유지하는 도구이고, `pane`은 tmux 안에서
나뉜 개별 터미널 영역이다. 이 launcher는 비전 기반 waypoint 검증에 필요한 ROS2
노드와 모니터를 한 tmux window 안에 pane별로 띄운다.

## 주요 용어

- ROS2: 로봇 노드 통신과 실행을 관리하는 Robot Operating System 2다.
- RViz: ROS 데이터를 3D로 확인하는 시각화 도구다.
- OpenCV: 카메라 이미지 처리에 쓰는 영상 처리 라이브러리다.
- PCL: Point Cloud Library의 줄임말로, 3D point cloud를 처리하는 라이브러리다.
- STT: Speech-To-Text의 줄임말로, 음성을 텍스트로 바꾸는 기능이다.
- LLM: Large Language Model의 줄임말로, 자연어 명령을 도구 호출로 바꾸는 언어 모델이다.
- TTS: Text-To-Speech의 줄임말로, 텍스트 응답을 음성으로 읽는 기능이다.
- PTT: Push-To-Talk의 줄임말로, 키 입력으로 녹음 시작과 종료를 제어하는 방식이다.
- DDS: ROS2 노드들이 서로를 찾고 메시지를 주고받는 통신 discovery 계층이다.
- X11: 리눅스 GUI 창을 화면에 띄우는 표시 시스템이다.
- TF: ROS에서 좌표계 사이 변환을 전달하는 체계다.
- YAML: 설정값을 저장하는 사람이 읽기 쉬운 텍스트 형식이다.
- IP: 장비를 네트워크에서 찾기 위한 주소다.
- host: Docker 컨테이너 밖의 실제 개발 PC 환경이다.
- container: Docker로 격리 실행되는 ROS2 작업 환경이다.
- bind mount: host 디렉터리를 container 안 경로로 연결하는 방식이다.

## 실행 전 조건

- 이미 열린 tmux session 안에서 실행한다.
- 실행할 target window와 다른 tmux window에서 실행한다. 기본 target window 이름은
  `command_center`다.
- `DISPLAY` 환경변수가 있어야 한다. RViz와 OpenCV monitor가 X11 화면 출력을 사용한다.
- 호스트에 `tmux`, `docker`, `python3`, `timeout` 명령이 있어야 한다.
- Docker 컨테이너 이름은 `voice_robot-dev`로 고정되어 있다.
- 컨테이너 안 repo bind mount 기준 경로는 `/workspace`다.
- 설정 파일 경로는 repo 안 파일이거나 이미 `/workspace/...` 형태여야 한다.

기본 실행:

```bash
./scripts/vision/vision_waypoint_test_tmux.sh
```

도움말 확인:

```bash
./scripts/vision/vision_waypoint_test_tmux.sh --help
```

## 실행 시 동작

launcher는 현재 tmux session에 target window를 만든다. 같은 이름의 target window가
이미 있으면 먼저 종료한 뒤 새로 만든다.

자동 실행되는 pane:

| pane              | 역할                                                                                                 |
| ----------------- | -------------------------------------------------------------------------------------------------- |
| `build`           | 필요한 ROS2 패키지를 `colcon build`로 빌드한다.                                                                |
| `ur_driver`       | UR5 driver를 실행한다.                                                                                  |
| `moveit_pilz`     | MoveIt2와 Pilz planner를 실행한다.                                                                       |
| `ext_control`     | `ur5_ext_control` node를 실행한다.                                                                      |
| `recover`         | `ext_control` 준비 뒤 `/ur5/ext/recover`를 1회 호출한다.                                                    |
| `onrobot_node`    | OnRobot gripper driver를 실행한다.                                                                      |
| `gripper_service` | `/ur5/set_gripper` service wrapper를 실행한다.                                                          |
| `rs_bridge`       | RealSense bridge를 실행한다.                                                                            |
| `stream_monitor`  | RealSense stream FPS, 즉 초당 프레임 수와 해상도를 모니터링한다.                                                     |
| `realsense_rviz`  | RealSense RViz preset을 연다.                                                                         |
| `hand_eye_tf`     | hand-eye static TF를 publish한다.                                                                     |
| `rgbd_detector`   | RGB-D box detector를 실행한다. 기본은 Python detector이고, `--detector-backend pcl`이면 PCL detector를 실행한다. |
| `rgbd_monitor`    | RGB-D detector OpenCV monitor를 실행한다.                                                               |
| `container_shell` | 하단 전체 폭의 ROS2-ready shell이다.                                                                       |

기본 실행에는 실사용 음성 pane이 포함된다. 음성 pane을 빼고 비전/로봇 stack만
실행하려면 `--no-voice-ptt`를 사용한다.

| pane | 역할 |
|------|------|
| `voice_stack` | `/ur5/ext/run_program`, `/ur5/set_gripper` service가 보인 뒤 `use_stt:=true`, `use_audio_gateway:=false`, `LLM_AGENT_MOCK_DRIVER=false`로 STT, LLM, TTS를 실행한다. `audio_gateway`는 띄우지 않으므로 상시 마이크 점유 없이 실제 tool client를 쓴다. |
| `audio_ptt` | `ros2 run stt_node audio_stub --mic`를 반복 실행한다. Enter로 녹음 시작, 발화 후 Enter로 녹음 종료와 `/audio/utterance` publish를 수행한다. |

`phase2_real.launch.py`는 UR driver, MoveIt2, `ur5_ext_control`, OnRobot, voice stack을
모두 포함한 전체 실로봇 launch다. 이 tmux launcher는 이미 robot pane들을 직접 띄우므로
`phase2_real.launch.py` 전체를 추가로 실행하지 않고, 동일한 실사용 음성 경로인
`voice_stack.launch.py`와 `audio_stub --mic`만 통합한다. 이 PTT 경로에서는
`audio_gateway`를 사용하지 않는다.

`recover`는 자동으로 호출되지만 실제 로봇 이동 명령은 자동 실행하지 않는다.
`/ur5/ext/move_to_waypoint`와 `/ur5/ext/run_program`은 안전 확인 후
`container_shell`에서 직접 호출한다.

실행 중 멈춘 pane은 같은 pane에서 `Up+Enter`, `rerun`, `r` 중 하나로 같은 명령을
다시 실행할 수 있다.

## 사용 가능한 파라미터

| 옵션                           | 기본값                                                                                        | 설명                                                                                                                                                  |
| ---------------------------- | ------------------------------------------------------------------------------------------ | --------------------------------------------------------------------------------------------------------------------------------------------------- |
| `--window NAME`              | `command_center`                                                                           | 생성할 tmux window 이름이다. 같은 이름의 window가 있으면 종료 후 재생성한다.                                                                                                |
| `--session NAME`             | 없음                                                                                         | `--window`의 사용 중단 예정 별칭이다.                                                                                                                          |
| `--robot-ip IP`              | `192.168.1.11`                                                                             | UR5 controller IP다. `ur_driver` pane의 `robot_ip`로 전달된다.                                                                                             |
| `--gripper-ip IP`            | `192.168.1.1`                                                                              | OnRobot Compute Box IP다. `onrobot_node` pane의 `robot_ip`로 전달된다.                                                                                     |
| `--realsense-config PATH`    | `$REPO_ROOT/omni_kit/config/network/realsense_bridge.yaml`                                 | RealSense bridge YAML 경로다. 컨테이너 실행 스크립트와 `rs_bridge` pane에 함께 전달된다.                                                                                 |
| `--hand-eye-config PATH`     | `$REPO_ROOT/omni_kit/private/hand_eye/field_002/verified_sample/hand_eye_calibration.yaml` | `hand_eye_tf` pane에서 사용할 hand-eye calibration YAML 경로다.                                                                                             |
| `--detector-config PATH`     | `$REPO_ROOT/omni_kit/src/vision/object_detector/config/vision_picking.yaml`                | `rgbd_detector`와 `rgbd_monitor`가 함께 읽는 RGB-D detector YAML 경로다.                                                                                     |
| `--detector-backend BACKEND` | `python`                                                                                   | detector backend다. `python` 또는 `pcl`을 선택한다. backend는 같은 launch에서 어떤 detector 구현을 띄울지 고르는 값이다. 기본 Python backend는 image assist를 포함한 기존 RGB-D 검출 경로다. |
| `--disable-pnp-correction`   | 꺼짐                                                                                         | Python detector의 `solvePnPRansac` 보정만 끈다. PnP는 3D-2D 대응점으로 자세를 추정하는 방식이고, 이 옵션을 켜도 HSV contour scoring과 pointcloud/image yaw fusion은 유지된다.          |
| `--monitor-debug-grid`       | 꺼짐                                                                                         | `rgbd_monitor` 화면 위에 점선 grid를 표시한다. grid는 디버그 표시 전용이며 `/vision/pick_pose`에는 영향이 없다.                                                                 |
| `--monitor-grid-cols N`      | `8`                                                                                        | debug grid 가로 칸 수다. 정수 `2` 이상이어야 한다.                                                                                                                |
| `--monitor-grid-rows N`      | `6`                                                                                        | debug grid 세로 칸 수다. 정수 `2` 이상이어야 한다.                                                                                                                |
| `--no-monitor-grid-labels`   | label 표시                                                                                   | debug grid cell의 `col,row` label을 숨긴다. label은 칸 좌표 표시 문구다.                                                                                          |
| `--voice-ptt`                | 켜짐                                                                                         | 실사용 voice stack과 PTT 마이크 pane을 추가한다. 실제 `/ur5/ext/run_program` service를 호출할 수 있다.                                                                   |
| `--no-voice-ptt`             | 없음                                                                                         | 실사용 voice stack과 PTT 마이크 pane을 추가하지 않는다.                                                                                                            |
| `--voice-mapping-test`       | 없음                                                                                         | `--voice-ptt`의 사용 중단 예정 별칭이다.                                                                                                                       |
| `--voice-mapping-timeout S`  | 없음                                                                                         | 과거 mock 검증 옵션이다. 현재는 호환용으로만 허용하고 무시한다.                                                                                                              |
| `--no-xhost`                 | `xhost` 실행                                                                                 | `xhost +si:localuser:root`를 실행하지 않는다. `xhost`는 X11 화면 접근 권한을 여는 명령이다.                                                                               |
| `--no-switch`                | target window로 전환                                                                          | target window를 만들되 자동 전환하지 않는다.                                                                                                                     |
| `--no-attach`                | 없음                                                                                         | `--no-switch`의 사용 중단 예정 별칭이다.                                                                                                                       |
| `-h`, `--help`               | 없음                                                                                         | 도움말을 출력하고 종료한다.                                                                                                                                     |

`$REPO_ROOT`는 host에서 이 저장소의 최상위 경로다. repo 안 설정 파일을 넘기면
launcher가 컨테이너 경로인 `/workspace/...`로 변환한다.

RViz config는 실행 옵션으로 노출되어 있지 않고 다음 파일로 고정되어 있다.

```text
$REPO_ROOT/omni_kit/src/vision/realsense_bringup/config/realsense_client_split4.rviz
```

## 실행 예시

target window 이름만 바꿔 실행:

```bash
./scripts/vision/vision_waypoint_test_tmux.sh --window vision_test
```

현장 네트워크 IP를 지정:

```bash
./scripts/vision/vision_waypoint_test_tmux.sh \
  --robot-ip 192.168.1.11 \
  --gripper-ip 192.168.1.1
```

RealSense 설정, hand-eye 보정, detector 설정을 명시:

```bash
./scripts/vision/vision_waypoint_test_tmux.sh \
  --realsense-config omni_kit/config/network/realsense_bridge.yaml \
  --hand-eye-config omni_kit/private/hand_eye/field_002/verified_sample/hand_eye_calibration.yaml \
  --detector-config omni_kit/src/vision/object_detector/config/vision_picking.yaml
```

화면 외곽 검출을 볼 때 monitor debug grid를 켠다.

```bash
./scripts/vision/vision_waypoint_test_tmux.sh \
  --monitor-debug-grid \
  --monitor-grid-cols 8 \
  --monitor-grid-rows 6
```

grid label 없이 표시:

```bash
./scripts/vision/vision_waypoint_test_tmux.sh \
  --monitor-debug-grid \
  --no-monitor-grid-labels
```

PCL detector를 명시 선택해 실사용 PTT 음성과 함께 쓴다.

```bash
./scripts/vision/vision_waypoint_test_tmux.sh \
  --detector-backend pcl
```

Python detector에서 `solvePnPRansac` 중심/yaw 보정만 끄고 이전 image assist 흐름을 쓴다.

```bash
./scripts/vision/vision_waypoint_test_tmux.sh \
  --disable-pnp-correction
```

`audio_ptt` pane에서 각 발화는 다음 순서로 진행한다.

1. Enter를 눌러 녹음을 시작한다.
2. 예: “블럭 집어줘” 또는 “블럭 집어서 4번에 놔”를 말한다.
3. Enter를 다시 눌러 녹음을 종료한다.
4. TTS 응답을 들은 뒤 다음 발화를 같은 방식으로 반복한다.

launcher 없이 음성 입력만 수동으로 나눠 실행할 때도 같은 PTT 경로를 사용한다.

```bash
env LLM_AGENT_MOCK_DRIVER=false ros2 launch ur5_voice_app voice_stack.launch.py use_stt:=true use_audio_gateway:=false log_level:=info
ros2 run stt_node audio_stub --mic
```

이때 `ros2 node list --no-daemon | grep audio_gateway`는 결과가 없어야 한다.

현재 window에 남아 있고 target window로 자동 전환하지 않기:

```bash
./scripts/vision/vision_waypoint_test_tmux.sh --no-switch
```

X11 권한을 이미 수동으로 열어 둔 상태에서 `xhost` 호출 생략:

```bash
./scripts/vision/vision_waypoint_test_tmux.sh --no-xhost
```

## 로그 위치

pane 출력은 tmux 화면과 파일에 동시에 남는다.

host 기준:

```text
omni_kit/log/vision_waypoint_tmux/<timestamp>/
omni_kit/log/vision_waypoint_tmux/latest/
```

container 기준:

```text
/workspace/omni_kit/log/vision_waypoint_tmux/<timestamp>/
/workspace/omni_kit/log/vision_waypoint_tmux/latest/
```

하위 디렉터리:

| 경로 | 내용 |
|------|------|
| `setup/` | build와 container shell 로그 |
| `robot/` | UR5, MoveIt2, ext control, gripper 관련 로그 |
| `vision/` | RealSense, hand-eye, detector, monitor 관련 로그 |
| `voice/` | voice stack과 PTT 마이크 로그 |
| `ros/` | pane별 ROS log directory |
| `pane_commands/` | launcher가 생성한 host runner와 container rcfile |

log directory가 root 소유라 host에서 쓸 수 없으면 launcher가 권한 복구를 시도한다.
복구할 수 없으면 `sudo chown -R $USER:$USER ...` 안내를 출력하고 중단한다.

## 자주 보는 실패 메시지

`this launcher must be run inside an existing tmux session`

- tmux session 밖에서 실행했다. `tmux`로 들어간 뒤 다시 실행한다.

`current window is command_center; run this launcher from another tmux window`

- 현재 window 이름이 target window와 같다. 다른 tmux window에서 실행하거나
  `--window`로 다른 이름을 지정한다.

`DISPLAY is empty. X11 is required for RViz and RGB-D monitor panes.`

- X11 화면 출력이 준비되지 않았다. RViz와 OpenCV monitor를 쓰는 launcher라
  현재 스크립트에는 headless 전용 옵션이 없다.

`--monitor-grid-cols must be an integer >= 2`

- grid 가로 칸 수가 정수 2 이상이 아니다. `--monitor-grid-rows`도 같은 제한을 갖는다.

`<config> not found`

- 넘긴 설정 파일이 host에서 존재하지 않는다.

`<config> must be inside this repo so it is visible in Docker`

- 설정 파일이 repo 밖에 있어 컨테이너 bind mount에서 보이지 않는다. repo 안으로 두거나
  `/workspace/...` 경로를 직접 넘긴다.

`Docker container 'voice_robot-dev' exists but is stopped.`

- 같은 이름의 컨테이너가 중지 상태다. 컨테이너를 시작하거나 정리한 뒤 다시 실행한다.

`Could not find a package configuration file provided by "pcl_conversions"`

- `--detector-backend pcl`을 명시했지만 현재 실행 중인 `voice_robot-dev` 컨테이너에 PCL 관련
  ROS2 패키지가 없다. Dockerfile에는 의존성이 반영되어 있으므로 영구 해결은
  `voice_robot:dev` 이미지를 다시 빌드하는 것이다.
- 현장에서 바로 이어서 확인해야 하면 실행 중인 컨테이너에 임시 설치한 뒤 build pane에서
  `r`을 눌러 재빌드한다.

```bash
docker exec voice_robot-dev bash -lc \
  'apt-get update && apt-get install -y --no-install-recommends \
   ros-humble-pcl-conversions ros-humble-pcl-ros libpcl-dev libyaml-cpp-dev'
```

## 실행 후 수동 검증

`container_shell`에서 `/vision/pick_pose`가 들어오는지 먼저 확인한다.

```bash
ros2 topic echo /vision/pick_pose --once
```

approach 이동만 검증:

```bash
ros2 service call /ur5/ext/move_to_waypoint voice_robot_interfaces/srv/MoveToWaypoint \
  "{waypoint_name: 'vision', vel_scale: 0.1, acc_scale: 0.05}"
```

program 실행은 approach 이동이 안전하게 확인된 뒤에만 호출한다.

```bash
ros2 service call /ur5/ext/run_program voice_robot_interfaces/srv/RunProgram \
  "{program_name: 'Q', repeat_count: 1,
    vel_scale_override: 0.0, acc_scale_override: 0.0}"
```
