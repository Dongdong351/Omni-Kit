# realsense_bringup

Jetson Orin Nano의 Intel RealSense D415 `rs-dds-adapter`와 client PC의 ROS2 수신 bridge를 함께 다루는 bring-up 패키지.

## 역할

- Jetson에서 `rs-enumerate-devices`로 D415 단일 연결, USB 3.x, FW `5.17.0.10`을 선검사
- 조건을 만족하면 `rs-dds-adapter --domain-id <dds.domain_id>`를 실행하고 종료 시 재시작
- client PC는 DDS-enabled `pyrealsense2`로 remote D415를 discovery한 뒤 `/camera/*` 표준 `sensor_msgs` 토픽으로 bridge
- `client.depth.colorizer.enable: true`이면 raw depth와 함께 `/camera/depth/image_colorized` `rgb8` 토픽도 publish
- `/camera/depth/color/points`는 `client.pointcloud.max_hz`로 throttling해 영상 수신을 우선
- 첫 프레임에서 D415 내부 `depth_to_color` extrinsics를 읽으면 `camera_color_optical_frame` -> `camera_depth_optical_frame` static TF를 publish
- 필요하면 ROS launch 전에 `verify_dds_device`로 `query_devices()` / `pipeline.start()` / `wait_for_frames()` direct smoke를 먼저 실행
- Jetson 역할은 ROS 비의존 DDS adapter 송출로 제한하고, ROS2 bridge/RViz는 client PC 컨테이너에서만 실행

## 실행

Jetson adapter supervisor:

Jetson에서 D415 preflight를 통과한 뒤 `rs-dds-adapter`를 domain 설정에 맞춰 유지 실행한다.

```bash
PYTHONPATH=omni_kit/src/vision/realsense_bringup \
  python3 -m realsense_bringup.rs_dds_adapter_supervisor \
  --config-file omni_kit/config/network/realsense_bridge.yaml
```

권장 운영 경로는 Jetson의 루트 실행 단일 systemd 서비스 `realsense-dds-adapter.service`다.

Client bridge + RViz:

client PC에서 DDS remote D415를 ROS2 `/camera/*` 토픽으로 bridge하고 필요 시 RViz를 함께 띄운다.

```bash
ros2 run realsense_bringup verify_dds_device --config-file omni_kit/config/network/realsense_bridge.yaml --attempts 5
ros2 launch realsense_bringup rs_client.launch.py
```

사전 구성된 RealSense bridge + stream monitor + RViz:

기본 bridge 설정과 split4 RViz preset을 사용해 color, depth, colorized depth, point cloud 모니터링 화면을 한 번에 띄운다.

```bash
ros2 launch realsense_bringup monitor_realsense_rviz.launch.py
```

Wrapper script:

```bash
./scripts/vision/launch_realsense_rviz.sh
```

RViz/X11 및 Docker 컨테이너 실행 절차는 `scripts/docker/README.md`의 `voice_robot:dev` 컨테이너 절차를 기준으로 한다.

기본 설정 파일은 `omni_kit/config/network/realsense_bridge.yaml`이다.

Jetson 셋업 스크립트와 systemd 템플릿, client DDS Python binding 설치 스크립트는 [`scripts/setup/realsense/`](../../../../scripts/setup/realsense/) 아래에 있다.
