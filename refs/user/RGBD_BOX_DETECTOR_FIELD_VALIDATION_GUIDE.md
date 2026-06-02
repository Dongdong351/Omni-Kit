# RGB-D Box Detector Field Validation Guide

## 목적

이 문서는 RGB-D 기하 기반 단일 박스형 물체 검출을 실제 장비에서 검증하는 절차를 정리한다.

검증 전 UR5를 기존 `ur5_waypoint_controller`의 기본 준비 자세인 `PICK_READY`로 1회 이동한다. `slot_runner` 시작 시퀀스가 `HOME -> PICK_READY -> gripper open -> 입력 대기`를 수행하므로, 별도 `/ur5_command` 이동 명령은 보내지 않는다. 실제 접근, 집기, 놓기 동작은 `ur5_waypoint_controller vision pick and place 연동` 작업에서 다룬다.

검증 대상:

- 입력: `/camera/depth/color/points`
- 출력 pose: `/vision/pick_pose`
- 출력 marker: `/vision/pick_debug_markers`
- 기준 frame: `base_link`

## 실행 전 준비

호스트에서 X11 root 접근을 허용한다.

```bash
xhost +si:localuser:root
```

`voice_robot-dev` 컨테이너를 실행한다.

```bash
./scripts/docker/run_ros2_container.sh
```

별도 터미널에서 패키지를 최신 빌드한다.

```bash
docker exec -it voice_robot-dev bash -lc '
cd /workspace/omni_kit
source /opt/ros/humble/setup.bash
colcon build --symlink-install --packages-select onrobot_msgs realsense_bringup object_detector ur5_waypoint_controller
'
```

`onrobot_msgs`를 함께 빌드하면 이전 컨테이너 마운트 경로에서 생성된 `onrobot_msgs` setup 산출물이 남아 있어도 현재 `/workspace/omni_kit` 기준으로 재생성된다.

이후 모든 컨테이너 명령은 같은 setup을 먼저 source한다.

```bash
source /opt/ros/humble/setup.bash
source /workspace/omni_kit/install/setup.bash
```

측정된 hand-eye YAML은 다음 파일을 사용한다.

```text
/workspace/omni_kit/private/hand_eye/field_002/verified_sample/hand_eye_calibration.yaml
```

패키지 기본 파일 `src/vision/object_detector/config/hand_eye_calibration.yaml`은 `pending_measurement` 상태이므로 실장비 검증용으로 사용하지 않는다.

## 터미널 1: UR5 Driver

UR driver는 `passthrough_trajectory_controller`를 활성화해서 띄운다. `slot_runner`가 이 controller의 `FollowJointTrajectory` action으로 `PICK_READY`까지 이동한다.

```bash
docker exec -it voice_robot-dev bash -lc '
source /opt/ros/humble/setup.bash
source /workspace/omni_kit/install/setup.bash
ros2 launch ur_robot_driver ur_control.launch.py \
  ur_type:=ur5 \
  robot_ip:=192.168.1.11 \
  launch_rviz:=false \
  initial_joint_controller:=passthrough_trajectory_controller
'
```

PolyScope 상태와 `/joint_states`를 확인한다.

```bash
docker exec -it voice_robot-dev bash -lc '
source /opt/ros/humble/setup.bash
source /workspace/omni_kit/install/setup.bash
ros2 topic echo /io_and_status_controller/robot_program_running --once
ros2 topic hz /joint_states
'
```

`base_link -> tool0` TF가 나오는지 확인한다.

```bash
docker exec -it voice_robot-dev bash -lc '
source /opt/ros/humble/setup.bash
source /workspace/omni_kit/install/setup.bash
ros2 run tf2_ros tf2_echo base_link tool0
'
```

## 터미널 2: MoveIt2

`slot_runner`는 `/compute_fk`, `/compute_ik`, `/compute_cartesian_path` 서비스를 사용하므로 MoveIt2를 먼저 띄운다.

```bash
docker exec -it voice_robot-dev bash -lc '
source /opt/ros/humble/setup.bash
source /workspace/omni_kit/install/setup.bash
ros2 launch ur_moveit_config ur_moveit.launch.py ur_type:=ur5
'
```

## 터미널 3: Gripper Driver

`slot_runner`는 `PICK_READY` 도착 후 gripper open 명령을 publish한다.

```bash
docker exec -it voice_robot-dev bash -lc '
source /opt/ros/humble/setup.bash
source /workspace/omni_kit/install/setup.bash
ros2 launch onrobot_driver onrobot.launch.py gripper_type:=2fg7
'
```

## 터미널 4: PICK_READY 이동

`slot_runner`를 토픽 모드로 실행한다. 시작하면 자동으로 `HOME -> PICK_READY -> gripper open`을 수행하고 `/ur5_command` 입력 대기 상태로 들어간다.

```bash
docker exec -it voice_robot-dev bash -lc '
source /opt/ros/humble/setup.bash
source /workspace/omni_kit/install/setup.bash
ros2 launch ur5_waypoint_controller slot_runner.launch.py command_source:=topic
'
```

통과 기준:

- 로그에 `=== Home ===`가 나온 뒤 `=== Pick Ready ===`가 나온다.
- `Command source: ROS topic /ur5_command` 또는 `/ur5_command` 대기 로그가 나온다.
- 이 검증 중에는 `m1`, `15`, `z` 같은 `/ur5_command` 명령을 보내지 않는다.

PICK_READY joint 기준값은 다음과 같다.

```text
[0, -90, 90, -90, -90, 0] deg
```

## 터미널 5: RealSense Bridge 및 RViz

RealSense DDS bridge, stream monitor, RViz preset을 실행한다.

```bash
./scripts/vision/monitor_realsense_rviz.sh
```

직접 probe만 먼저 확인하려면 다음을 실행한다.

```bash
docker exec -it voice_robot-dev bash -lc '
source /opt/ros/humble/setup.bash
source /workspace/omni_kit/install/setup.bash
ros2 run realsense_bringup verify_dds_device \
  --config-file /workspace/omni_kit/config/network/realsense_bridge.yaml \
  --attempts 5
'
```

PointCloud publish rate를 확인한다.

```bash
docker exec -it voice_robot-dev bash -lc '
source /opt/ros/humble/setup.bash
source /workspace/omni_kit/install/setup.bash
ros2 topic hz /camera/depth/color/points
'
```

RViz에서 `/camera/depth/color/points`가 보이면 pointcloud frame은 기본적으로 `camera_color_optical_frame`이어야 한다.

## 터미널 6: Hand-Eye TF

측정된 `tool0 -> camera_color_optical_frame` static TF를 publish한다.

```bash
docker exec -it voice_robot-dev bash -lc '
source /opt/ros/humble/setup.bash
source /workspace/omni_kit/install/setup.bash
ros2 run object_detector publish_hand_eye_tf \
  --config-file /workspace/omni_kit/private/hand_eye/field_002/verified_sample/hand_eye_calibration.yaml
'
```

다른 터미널에서 YAML과 TF 체인을 검증한다.

```bash
docker exec -it voice_robot-dev bash -lc '
source /opt/ros/humble/setup.bash
source /workspace/omni_kit/install/setup.bash
ros2 run object_detector verify_hand_eye_tf \
  --config-file /workspace/omni_kit/private/hand_eye/field_002/verified_sample/hand_eye_calibration.yaml \
  --lookup-base-camera \
  --check-pointcloud-transform
'
```

통과 기준:

- `valid hand-eye YAML` 출력
- `base_link -> camera_color_optical_frame` lookup 성공
- `/camera/depth/color/points`가 `base_link`로 transform 성공

## 터미널 7: RGB-D Box Detector

UR5가 PICK_READY에서 대기 중인 상태로 detector를 실행한다. 기본 launch는 detector와 함께 OpenCV 모니터 창을 띄운다.

```bash
docker exec -it voice_robot-dev bash -lc '
source /opt/ros/humble/setup.bash
source /workspace/omni_kit/install/setup.bash
ros2 launch object_detector rgbd_box_detector.launch.py \
  config_file:=/workspace/omni_kit/src/vision/object_detector/config/vision_picking.yaml
'
```

OpenCV 창에는 color image가 표시된다. 60mm x 40mm x 20mm 박스 prior와 detector 조건을 통과한 물체가 있으면 2D bounding box가 표시되고, 실패 상태에서는 bbox 없이 skip reason과 `finite/roi/downsampled/clusters` count가 표시된다.

카메라 화면 외곽 위치를 나눠 보며 디버깅하려면 monitor 점선 격자를 켠다. 격자는 현재 color image 크기에서 계산되며, 현장 기본 848x480 stream에서는 8x6 격자가 약 106px x 80px 간격으로 표시된다. 각 cell 좌상단에는 `col,row` 좌표가 표시된다.

```bash
docker exec -it voice_robot-dev bash -lc '
source /opt/ros/humble/setup.bash
source /workspace/omni_kit/install/setup.bash
ros2 launch object_detector rgbd_box_detector.launch.py \
  config_file:=/workspace/omni_kit/src/vision/object_detector/config/vision_picking.yaml \
  monitor_debug_grid:=true \
  monitor_debug_grid_cols:=8 \
  monitor_debug_grid_rows:=6 \
  monitor_debug_grid_labels:=true
'
```

headless 환경이거나 UI가 필요 없으면 monitor를 끈다.

```bash
docker exec -it voice_robot-dev bash -lc '
source /opt/ros/humble/setup.bash
source /workspace/omni_kit/install/setup.bash
ros2 launch object_detector rgbd_box_detector.launch.py \
  config_file:=/workspace/omni_kit/src/vision/object_detector/config/vision_picking.yaml \
  launch_monitor:=false
'
```

별도 터미널에서 pose publish를 확인한다.

```bash
docker exec -it voice_robot-dev bash -lc '
source /opt/ros/humble/setup.bash
source /workspace/omni_kit/install/setup.bash
ros2 topic echo /vision/pick_pose --once
'
```

marker publish를 확인한다.

```bash
docker exec -it voice_robot-dev bash -lc '
source /opt/ros/humble/setup.bash
source /workspace/omni_kit/install/setup.bash
ros2 topic echo /vision/pick_debug_markers --once
'
```

## 성공 판정

UR5가 PICK_READY에서 대기 중인 상태에서 단일 박스형 물체를 ROI 안 테이블 위에 둔다.

성공 기준:

- `/vision/pick_pose`가 10초 안에 1회 이상 publish된다.
- `header.frame_id`는 `base_link`다.
- position은 설정 ROI 안에 있고 값이 finite다.
- orientation quaternion은 finite 값이다.
- RViz에서 debug cube가 실제 박스 위치에 놓이고, arrow가 grasp yaw 방향을 가리킨다.
- OpenCV 모니터에서 실제 박스 위치에 bounding box가 표시된다.
- detector 로그에 `RGB-D box detector ready`가 있고 callback failure가 반복되지 않는다.
- `slot_runner`에는 새 `/ur5_command`를 보내지 않고 입력 대기 상태를 유지한다.

기본 ROI와 table 설정은 다음 파일에서 확인한다.

```text
/workspace/omni_kit/src/vision/object_detector/config/vision_picking.yaml
```

기본값:

- `roi.x_m: [-0.7, 0.7]`
- `roi.y_m: [-0.7, 0.7]`
- `roi.z_m: [0.0, 1.2]`
- `table_height_m: 0.0`
- `table_clearance_m: 0.015`
- `voxel_size_m: 0.002`
- `cluster_tolerance_m: 0.035`
- `min_cluster_points: 30`
- `expected_box.length_m: 0.06`
- `expected_box.width_m: 0.04`
- `expected_box.height_m: 0.02`
- `expected_box.min_observed_long_m: 0.035`
- `expected_box.min_observed_short_m: 0.015`
- `temporal_filter.enabled: true`
- `temporal_filter.window_sec: 2.0`
- `temporal_filter.min_detections: 3`
- `temporal_filter.max_position_jump_m: 0.03`
- `temporal_filter.hold_last_sec: 1.0`

대상 블럭은 10초 이상 한 위치에 정지해 있다고 가정한다. detector는 이 전제를 사용해 최근 2초 관측을 평균하고, 순간적인 depth cluster split 또는 skip은 최대 1초 동안 마지막 안정 검출을 유지한다. 블럭이 30mm 이상 이동한 새 위치가 관측되면 이전 안정값을 버리고 다시 안정화한다.

## 실패 판정

박스를 제거하거나 ROI 밖으로 옮긴다.

정상 실패 기준:

- detector가 `RGB-D box detection skipped` 로그를 남긴다.
- skip reason에 `no points inside ROI above table`, `no cluster reached min_cluster_points`, `no cluster passed confidence/expected-box filters` 같은 이유가 포함된다.
- OpenCV 모니터는 bounding box 없이 실패 이유와 count를 표시한다.
- `/vision/pick_debug_markers`는 `DELETEALL` marker를 publish한다.
- 새 `/vision/pick_pose`가 5초 동안 publish되지 않는다.

negative case 확인 예:

```bash
docker exec -it voice_robot-dev bash -lc '
source /opt/ros/humble/setup.bash
source /workspace/omni_kit/install/setup.bash
timeout 5s ros2 topic echo /vision/pick_pose
'
```

5초 안에 새 pose가 나오지 않으면 후보 없음 처리는 정상이다.

## ROI 및 Table 높이 임시 튜닝

현장 table 높이나 ROI가 기본값과 다르면 repo config를 바로 덮어쓰지 말고 임시 파일을 만든다.

```bash
docker exec -it voice_robot-dev bash -lc '
cp /workspace/omni_kit/src/vision/object_detector/config/vision_picking.yaml /tmp/vision_picking.field.yaml
'
```

`/tmp/vision_picking.field.yaml`에서 다음 값만 현장 기준으로 조정한다.

- `detector.roi.x_m`
- `detector.roi.y_m`
- `detector.roi.z_m`
- `detector.table_height_m`
- `detector.table_clearance_m`
- `detector.min_cluster_points`
- `detector.cluster_tolerance_m`
- `detector.expected_box.min_observed_long_m`
- `detector.expected_box.min_observed_short_m`

임시 설정으로 detector를 실행한다.

```bash
docker exec -it voice_robot-dev bash -lc '
source /opt/ros/humble/setup.bash
source /workspace/omni_kit/install/setup.bash
ros2 launch object_detector rgbd_box_detector.launch.py \
  config_file:=/tmp/vision_picking.field.yaml
'
```

임시 설정으로 검출이 안정화되면, 어떤 값이 필요했는지 BOARD 검증 기록에 남긴 뒤 별도 승인으로 repo config 반영 여부를 결정한다.

## 문제 대응 순서

### RealSense DDS가 안 보일 때

ROS/RViz보다 먼저 direct probe를 확인한다.

```bash
docker exec -it voice_robot-dev bash -lc '
source /opt/ros/humble/setup.bash
source /workspace/omni_kit/install/setup.bash
ros2 run realsense_bringup verify_dds_device \
  --config-file /workspace/omni_kit/config/network/realsense_bridge.yaml \
  --attempts 5
'
```

`/camera/depth/color/points`가 publish되지 않으면 RealSense bridge와 Jetson `rs-dds-adapter` 상태를 먼저 본다.

### D415 depth/stereo timeout

D415 depth/stereo가 Jetson local capture에서도 timeout이면 systemd restart, USB reset, Jetson reboot 반복을 중단한다. Jetson에 연결된 D415 USB 케이블을 물리적으로 뽑았다가 다시 꽂은 뒤 direct probe부터 다시 확인한다.

### TF lookup 실패

다음 순서로 확인한다.

1. `/joint_states`가 실제 UR driver에서 들어오는지 확인한다.
2. `ros2 run tf2_ros tf2_echo base_link tool0`가 성공하는지 확인한다.
3. measured hand-eye TF publisher가 `tool0 -> camera_color_optical_frame`을 publish 중인지 확인한다.
4. `verify_hand_eye_tf --lookup-base-camera --check-pointcloud-transform`를 다시 실행한다.

### 검출이 계속 실패할 때

detector 로그의 count를 기준으로 분리한다.

- `finite=0`: pointcloud 자체가 비어 있거나 NaN만 들어오는 상태다.
- `roi=0`: ROI 또는 `table_height_m/table_clearance_m` 설정이 현장과 맞지 않는다.
- `downsampled=0`: voxel 설정이 과하거나 ROI 포인트가 너무 적다.
- `no cluster reached min_cluster_points`: 작은 박스나 검은 표면 때문에 관측점이 적은 상태다. 기본값은 30이며, expected-box prior가 켜져 있으므로 과도하게 높이지 않는다.
- `confidence/expected-box filters`가 간헐적으로만 발생하면 검은 박스 top surface가 두 cluster로 쪼개지는지 본다. 현재 기본 `cluster_tolerance_m: 0.035`는 현장 샘플에서 split을 줄인 값이다.
- `temporal filter warming`: raw detection은 있지만 안정 publish에 필요한 최소 샘플 수가 아직 모이지 않은 상태다. 기본값에서는 3개 detection이 모이면 publish된다.
- `clusters>0`인데 후보 없음: `min_cluster_points`, `max_cluster_points`, `min_planar_confidence`를 확인한다.
- `expected-box filters`: 현재 물체 크기 또는 관측된 top surface가 60mm x 40mm x 20mm prior 허용 범위를 벗어난 상태다.

### OpenCV 모니터 창이 안 뜰 때

호스트에서 X11 접근을 허용했는지 먼저 확인한다.

```bash
xhost +si:localuser:root
```

컨테이너 안에서 `DISPLAY`가 비어 있으면 monitor는 crash 없이 종료된다. 이 경우 `scripts/docker/README.md`의 X11 forwarding 절차로 컨테이너를 다시 띄운다.

## 검증 후 정리

실장비 검증이 끝나면 다음을 기록한다.

- 사용한 hand-eye YAML 경로
- 사용한 detector config 경로
- 단일 박스 positive case 결과
- 박스 제거 또는 ROI 밖 negative case 결과
- ROI/table 값을 임시 조정했다면 조정값
- 실패했다면 첫 실패 단계와 로그 원문

BOARD에는 검증 명령과 결과만 남기고, 사용자가 명시적으로 완료 요청하기 전까지 항목 완료 체크는 하지 않는다.
