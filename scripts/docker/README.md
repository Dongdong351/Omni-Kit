# `scripts/docker/`

`voice_robot:dev` 통합 Docker 이미지와 RealSense/RViz 작업 컨테이너 helper.

## 이미지 빌드

`voice_robot:dev`는 repo `Dockerfile`에서 재현 빌드한다. 컨테이너 상태를 `docker commit`으로 저장하는 흐름은 사용하지 않는다.
공유용 이미지는 `README_DOCKER.md`의 clean build, secret inspect, 후보 image 검증 절차를 통과한 뒤에만 배포한다.

```bash
docker compose -f docker-compose.voice.yml build
```

compose 없이 직접 빌드할 때:

```bash
docker build -t voice_robot:dev .
```

빌드 후 기본 smoke:

```bash
docker run --rm --entrypoint bash voice_robot:dev -lc '
source /opt/ros/humble/setup.bash
python3 - <<'"'"'PY'"'"'
import cv2, numpy, pyrealsense2, sounddevice, faster_whisper, rclpy
print("cv2", cv2.__version__)
print("numpy", numpy.__version__)
print("pyrealsense2", pyrealsense2.__version__)
PY
'
```

## 통합 audit

`docs/DOCKER_INTEGRATION.md`의 `## 1`~`## 6` 상태는 audit-only 스크립트로 확인한다. 이 스크립트는 파일 삭제, Docker build, tag 승격, compose up, colcon build를 직접 실행하지 않고 문제와 해결 방안만 출력한다. 상태 단어는 <span style="color:#2563eb"><strong>OK</strong></span>, <span style="color:#f97316"><strong>WARN</strong></span>, <span style="color:#dc2626"><strong>FAIL</strong></span>로 표기하고, 스크립트 출력에서도 기본적으로 같은 ANSI 색상으로 표시한다. `STATUS_COLOR=auto`를 주면 터미널 출력에서만 색상을 켜고 `STATUS_COLOR=never`를 주면 색상을 끈다. <span style="color:#f97316"><strong>WARN</strong></span>/<span style="color:#dc2626"><strong>FAIL</strong></span>은 다음 줄에 공백 두 칸 뒤 `solution:`을 붙인다. `.env`의 `GMS_BASE_URL`과 `GMS_MODEL` 값은 audit 실패 조건으로 검사하지 않는다.

```bash
./scripts/docker/test_voice_robot_integration.sh
./scripts/docker/test_voice_robot_integration.sh --expect-branch feature/vision_based_picking_integration
```

## 실행

RViz/X11을 같이 쓰려면 먼저 호스트에서 root 로컬 접근을 허용한다.

```bash
xhost +si:localuser:root
```

ROS2 컨테이너 셸:

```bash
./scripts/docker/run_ros2_container.sh
```

스크립트 동작:

- 컨테이너 이름은 항상 `voice_robot-dev`를 사용한다.
- 새 컨테이너는 `voice_robot:dev`, `--network host`, X11 mount, repo mount(`/workspace`)로 실행한다.
- NVIDIA GPU가 감지되면 새 컨테이너에 `--gpus all`을 자동으로 붙인다. 끄려면 `REALSENSE_RVIZ_DOCKER_GPUS=none`을 지정한다.
- 이미 실행 중인 `voice_robot-dev`가 있으면 새로 띄우지 않고 `docker exec`로 들어간다.
- 컨테이너 bash에서는 `/opt/ros/humble/setup.bash`와 `/workspace/omni_kit/install` setup을 source한다.
- `realsense_bringup`가 workspace install에 없으면 `colcon build --symlink-install --packages-select realsense_bringup`로 단일 패키지를 자동 빌드한 뒤 다시 source한다.

수동 실행 예시:

```bash
docker run --rm -it \
  --name voice_robot-dev \
  --network host \
  --gpus all \
  -e DISPLAY="$DISPLAY" \
  -e QT_X11_NO_MITSHM=1 \
  -v /tmp/.X11-unix:/tmp/.X11-unix \
  -v "$PWD":/workspace \
  -w /workspace/omni_kit \
  voice_robot:dev
```

사전 구성된 RealSense bridge + stream monitor + RViz:

```bash
ros2 launch realsense_bringup monitor_realsense_rviz.launch.py
```

호스트에서 이미 실행 중인 `voice_robot-dev` 컨테이너 안에 monitor launch를 실행하려면:

```bash
./scripts/vision/monitor_realsense_rviz.sh
```

## 메모

- RealSense DDS discovery 때문에 D415 검증 컨테이너는 `--network host`로 실행한다.
- `/workspace`는 host bind mount라 `omni_kit/install` 산출물은 이미지에 저장되지 않고 host workspace 상태를 따른다.
- `voice_robot:dev`가 없으면 `docker compose -f docker-compose.voice.yml build`로 재생성한다.
