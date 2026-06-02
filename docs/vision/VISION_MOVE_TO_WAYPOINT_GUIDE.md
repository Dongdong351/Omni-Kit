# Vision Reserved Waypoint Test Guide

## 목적

이 문서는 `/vision/pick_pose` 기반 예약 waypoint `vision`을 실제 장비에서 검증하는 절차를 정리한다.

검증 대상 명령은 두 가지다.

```bash
# 1. 인식한 블록 위 approach pose로 이동만 수행
ros2 service call /ur5/ext/move_to_waypoint voice_robot_interfaces/srv/MoveToWaypoint \
  "{waypoint_name: 'vision', vel_scale: 0.3, acc_scale: 0.1}"

# 2. program의 source_waypoint가 vision이면 최신 /vision/pick_pose를 source로 override
ros2 service call /ur5/ext/run_program voice_robot_interfaces/srv/RunProgram \
  "{program_name: 'Q', repeat_count: 1,
    vel_scale_override: 0.0, acc_scale_override: 0.0}"
```

기대 동작:

- `ur5_ext_control`이 최신 `/vision/pick_pose`를 읽는다.
- `move_to_waypoint("vision")`은 position에 base frame z+ `50mm` approach offset을 더하고 블록 위 approach pose까지만 `PTP`로 이동한다.
- `move_to_waypoint("vision")`은 실제 하강이나 그리퍼 동작을 수행하지 않는다.
- 최신 TCP yaw가 있으면 `/vision/pick_pose` yaw와 yaw+180° 중 현재 TCP에서 더 적게 도는 후보를 선택한다.
- `run_program`은 `source_waypoint: vision`일 때 최신 `/vision/pick_pose`를 source 좌표로 자동 override하고, target waypoint는 YAML에 저장된 waypoint를 그대로 사용한다.
- `target_waypoint: vision`은 지원하지 않는다. target 좌표를 바꾸려면 실제 target waypoint 이름을 둔 상태에서 `target_pose_override`를 명시한다.

## 안전 주의

이 절차는 실제 UR5를 움직인다.

- 펜던트 e-stop에 손이 닿는 상태에서 진행한다.
- 처음에는 `vel_scale=0.1`, `acc_scale=0.05`로 낮춰도 된다.
- `/vision/pick_pose`가 엉뚱한 위치로 publish되면 로봇도 그 위치의 approach로 이동한다.
- `move_to_waypoint("vision")` 검증은 approach 이동만 확인한다. 물체로 하강하거나 그리퍼를 닫지 않는다.
- `run_program` 검증은 실제 하강, 그리퍼 close/open, target 이동을 수행한다. approach 이동이 먼저 안전하게 확인된 뒤 실행한다.
- `run_program` 검증 전에 `/ur5/set_gripper` service와 `/fg_status`가 준비되어 있어야 실제 gripper close/open이 동작한다.

## 실행 전 준비

권장 실행 방식은 단일 tmux window launcher다. 이 launcher는 현재 tmux 세션에
`command_center` window를 만들고, ROS2 컨테이너를 자동 시작 또는 재사용한다.
기존 `command_center` window가 있으면 먼저 종료한 뒤 새 window를 만든다.
단, 현재 실행 중인 window 이름이 `command_center`이면 자기 자신을 종료할 수 없으므로
다른 tmux window에서 실행해야 한다. 필요한 패키지를 먼저 빌드한 뒤 한 window 안에
노드별 pane을 나눠 띄운다. 실행 pane은 한 줄에 최대 4개씩 배치되고, 하단에는
전체 폭 `container_shell` pane이 열린다.

```bash
./scripts/vision/vision_waypoint_test_tmux.sh
```

기본 pane 구성:

- `build`: 필수 패키지 `colcon build` 로그
- `ur_driver`: UR driver bringup
- `moveit_pilz`: MoveIt2/Pilz
- `ext_control`: `ur5_ext_control` node
- `recover`: `/ur5/ext/recover` service 호출. 펜던트 External Control 프로그램 Play와 같은 효과
- `onrobot_node`: OnRobot driver
- `gripper_service`: `/ur5/set_gripper` service wrapper
- `rs_bridge`: RealSense DDS bridge
- `stream_monitor`: RealSense stream FPS/resolution monitor
- `realsense_rviz`: RealSense RViz preset
- `hand_eye_tf`: hand-eye static TF publisher
- `rgbd_detector`: RGB-D Box Detector
- `rgbd_monitor`: RGB-D Box Detector OpenCV monitor
- `container_shell`: 하단 전체 폭의 `voice_robot-dev` 컨테이너 shell

`recover` pane은 `ext_control` 준비 후 최초 1회 자동 실행된다. 실제 로봇 이동
명령(`/ur5/ext/move_to_waypoint`, `/ur5/ext/run_program`)은 자동 실행하지 않는다.
안전 확인 후 하단 `container_shell` pane에서 직접 호출한다.

각 실행 pane은 최초 1회 자동 실행된다. 프로세스가 실패하거나 종료되면 같은 pane에서
`↑ Enter`, `rerun`, `r` 중 하나로 같은 명령을 다시 실행할 수 있다. build 실패,
dependency wait timeout, node command 실패는 pane에 빨간색으로 표시된다.

pane별 로그는 실시간으로 tmux에서 확인하고, 파일은 컨테이너 기준 다음 경로에 남는다.
호스트에서는 repo의 `omni_kit/log/vision_waypoint_tmux/` 아래에서 같은 파일을 볼 수 있다.
해당 경로가 root 소유라 쓰기 불가능하면 launcher가 권한 복구를 시도하고, 복구할 수
없을 때는 host 권한 수정 안내를 출력한 뒤 중단한다.

```bash
/workspace/omni_kit/log/vision_waypoint_tmux/<timestamp>/
/workspace/omni_kit/log/vision_waypoint_tmux/latest/
```

아래 절차는 launcher 없이 수동으로 나눠 실행할 때의 기준 명령이다.

호스트에서 X11 root 접근을 허용한다. RViz나 detector monitor를 쓰지 않을 경우 생략 가능하다.

```bash
xhost +si:localuser:root
```

ROS2 컨테이너를 실행한다.

```bash
./scripts/docker/run_ros2_container.sh
```

패키지를 최신 빌드한다.

```bash
docker exec -it voice_robot-dev bash -lc '
cd /workspace/omni_kit
source /opt/ros/humble/setup.bash
source /opt/voice_robot_ws/omni_kit/install/setup.bash
colcon build --symlink-install --packages-select \
  voice_robot_interfaces ur5_ext_control onrobot_gripper_service \
  realsense_bringup object_detector
'
```

이후 모든 컨테이너 명령은 다음 setup을 먼저 source한다.

```bash
source /opt/ros/humble/setup.bash
source /opt/voice_robot_ws/omni_kit/install/setup.bash
source /workspace/omni_kit/install/setup.bash
```

## 터미널 1: UR5 ext_control bringup

`ur5_ext_control` bringup은 UR driver, MoveIt2/Pilz, `ext_control_node`를 함께 실행한다.

```bash
docker exec -it voice_robot-dev bash -lc '
source /opt/ros/humble/setup.bash
source /opt/voice_robot_ws/omni_kit/install/setup.bash
source /workspace/omni_kit/install/setup.bash
ros2 launch ur5_ext_control bringup.launch.py \
  robot_ip:=192.168.1.11 \
  launch_rviz:=false
'
```

PolyScope에서 External Control 프로그램이 Play 상태인지 확인한다.

필요하면 recover를 한 번 호출한다.

```bash
docker exec -it voice_robot-dev bash -lc '
source /opt/ros/humble/setup.bash
source /opt/voice_robot_ws/omni_kit/install/setup.bash
source /workspace/omni_kit/install/setup.bash
ros2 service call /ur5/ext/recover std_srvs/srv/Trigger {}
'
```

통과 기준:

- `ext_control_node started` 로그가 나온다.
- `vision virtual waypoint='vision' topic=/vision/pick_pose` 로그가 나온다.
- `/ur5/ext/move_to_waypoint` service가 보인다.

```bash
docker exec -it voice_robot-dev bash -lc '
source /opt/ros/humble/setup.bash
source /opt/voice_robot_ws/omni_kit/install/setup.bash
source /workspace/omni_kit/install/setup.bash
ros2 service list | grep /ur5/ext/move_to_waypoint
'
```

## 터미널 2: OnRobot Gripper Driver + SetGripper Service

OnRobot driver와 `/ur5/set_gripper` service wrapper를 함께 실행한다.

```bash
docker exec -it voice_robot-dev bash -lc '
source /opt/ros/humble/setup.bash
source /opt/voice_robot_ws/omni_kit/install/setup.bash
source /workspace/omni_kit/install/setup.bash
ros2 launch onrobot_gripper_service onrobot_with_service.launch.py \
  gripper_type:=2fg7 \
  robot_ip:=192.168.1.1
'
```

현장 Compute Box IP가 다르면 `robot_ip:=...` 값만 바꿔 실행한다.

`/ur5/set_gripper` service가 보이는지 확인한다.

```bash
docker exec -it voice_robot-dev bash -lc '
source /opt/ros/humble/setup.bash
source /opt/voice_robot_ws/omni_kit/install/setup.bash
source /workspace/omni_kit/install/setup.bash
ros2 service list | grep /ur5/set_gripper
'
```

`/fg_status`가 수신되는지 확인한다.

```bash
docker exec -it voice_robot-dev bash -lc '
source /opt/ros/humble/setup.bash
source /opt/voice_robot_ws/omni_kit/install/setup.bash
source /workspace/omni_kit/install/setup.bash
ros2 topic echo /fg_status --once
'
```

안전한 open 테스트를 먼저 호출한다.

```bash
docker exec -it voice_robot-dev bash -lc '
source /opt/ros/humble/setup.bash
source /opt/voice_robot_ws/omni_kit/install/setup.bash
source /workspace/omni_kit/install/setup.bash
ros2 service call /ur5/set_gripper voice_robot_interfaces/srv/SetGripper \
  "{action: 'open', width_mm: 70.0, force_n: 40.0}"
'
```

통과 기준:

- `/ur5/set_gripper` service가 보인다.
- `/fg_status`가 한 번 이상 수신된다.
- open 테스트 응답이 `success: true`다.

## 터미널 3: RealSense Bridge 및 RViz

RealSense DDS bridge, stream monitor, RViz preset을 실행한다.

```bash
./scripts/vision/monitor_realsense_rviz.sh
```

직접 probe만 먼저 확인하려면 다음을 실행한다.

```bash
docker exec -it voice_robot-dev bash -lc '
source /opt/ros/humble/setup.bash
source /opt/voice_robot_ws/omni_kit/install/setup.bash
source /workspace/omni_kit/install/setup.bash
ros2 run realsense_bringup verify_dds_device \
  --config-file /workspace/omni_kit/config/network/realsense_bridge.yaml \
  --attempts 5
'
```

PointCloud publish를 확인한다.

```bash
docker exec -it voice_robot-dev bash -lc '
source /opt/ros/humble/setup.bash
source /opt/voice_robot_ws/omni_kit/install/setup.bash
source /workspace/omni_kit/install/setup.bash
ros2 topic hz /camera/depth/color/points
'
```

## 터미널 4: Hand-Eye TF

측정된 `tool0 -> camera_color_optical_frame` static TF를 publish한다.

```bash
docker exec -it voice_robot-dev bash -lc '
source /opt/ros/humble/setup.bash
source /opt/voice_robot_ws/omni_kit/install/setup.bash
source /workspace/omni_kit/install/setup.bash
ros2 run object_detector publish_hand_eye_tf \
  --config-file /workspace/omni_kit/private/hand_eye/field_002/verified_sample/hand_eye_calibration.yaml
'
```

다른 터미널에서 TF와 pointcloud transform을 확인한다.

```bash
docker exec -it voice_robot-dev bash -lc '
source /opt/ros/humble/setup.bash
source /opt/voice_robot_ws/omni_kit/install/setup.bash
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

## 터미널 5: RGB-D Box Detector

UR5가 카메라로 블록을 볼 수 있는 자세에 있는 상태에서 detector를 실행한다.

```bash
docker exec -it voice_robot-dev bash -lc '
source /opt/ros/humble/setup.bash
source /opt/voice_robot_ws/omni_kit/install/setup.bash
source /workspace/omni_kit/install/setup.bash
ros2 launch object_detector rgbd_box_detector.launch.py \
  config_file:=/workspace/omni_kit/src/vision/object_detector/config/vision_picking.yaml
'
```

headless 환경이면 monitor를 끈다.

```bash
docker exec -it voice_robot-dev bash -lc '
source /opt/ros/humble/setup.bash
source /opt/voice_robot_ws/omni_kit/install/setup.bash
source /workspace/omni_kit/install/setup.bash
ros2 launch object_detector rgbd_box_detector.launch.py \
  config_file:=/workspace/omni_kit/src/vision/object_detector/config/vision_picking.yaml \
  launch_monitor:=false
'
```

`/vision/pick_pose`가 publish되는지 확인한다.

```bash
docker exec -it voice_robot-dev bash -lc '
source /opt/ros/humble/setup.bash
source /opt/voice_robot_ws/omni_kit/install/setup.bash
source /workspace/omni_kit/install/setup.bash
ros2 topic echo /vision/pick_pose --once
'
```

통과 기준:

- `header.frame_id`가 `base_link`다.
- `pose.position`이 작업대 위 블록 중심 근처다.
- `pose.orientation` quaternion 값이 비어 있지 않다.

## 터미널 6: `vision` approach 이동

먼저 motion state가 `idle`인지 확인한다.

```bash
docker exec -it voice_robot-dev bash -lc '
source /opt/ros/humble/setup.bash
source /opt/voice_robot_ws/omni_kit/install/setup.bash
source /workspace/omni_kit/install/setup.bash
ros2 topic echo /ur5/motion_state --once
'
```

최초 검증은 느리게 실행한다.

```bash
docker exec -it voice_robot-dev bash -lc '
source /opt/ros/humble/setup.bash
source /opt/voice_robot_ws/omni_kit/install/setup.bash
source /workspace/omni_kit/install/setup.bash
ros2 service call /ur5/ext/move_to_waypoint voice_robot_interfaces/srv/MoveToWaypoint \
  "{waypoint_name: 'vision', vel_scale: 0.1, acc_scale: 0.05}"
'
```

경로가 정상이고 approach 높이가 맞으면 기본 속도로 다시 확인한다.

```bash
docker exec -it voice_robot-dev bash -lc '
source /opt/ros/humble/setup.bash
source /opt/voice_robot_ws/omni_kit/install/setup.bash
source /workspace/omni_kit/install/setup.bash
ros2 service call /ur5/ext/move_to_waypoint voice_robot_interfaces/srv/MoveToWaypoint \
  "{waypoint_name: 'vision', vel_scale: 0.3, acc_scale: 0.1}"
'
```

통과 기준:

- service 응답 `success: true`
- 로봇 TCP가 블록 중심 위 approach 높이로 이동
- 그리퍼 close/open이 발생하지 않음
- 물체로 하강하지 않음

## 터미널 7: `source_waypoint: vision` program 실행

`Q.yaml`이 `source_waypoint: vision`이고 target이 안전한 저장 waypoint인지 확인한다.

```bash
docker exec -it voice_robot-dev bash -lc '
source /opt/ros/humble/setup.bash
source /opt/voice_robot_ws/omni_kit/install/setup.bash
source /workspace/omni_kit/install/setup.bash
grep -E "^(source_waypoint|target_waypoint):" \
  /workspace/omni_kit/src/robots/ur5/ur5_ext_control/config/programs/Q.yaml
'
```

필요하면 program을 다시 저장한다. 예시는 인식한 블록을 `home` waypoint로 옮기는 program이다.
현장에서는 target을 실제 배치 위치 waypoint로 바꾼다.

```bash
docker exec -it voice_robot-dev bash -lc '
source /opt/ros/humble/setup.bash
source /opt/voice_robot_ws/omni_kit/install/setup.bash
source /workspace/omni_kit/install/setup.bash
ros2 service call /ur5/ext/save_program voice_robot_interfaces/srv/SaveProgram \
  "{name: 'Q', source_waypoint: 'vision', target_waypoint: 'home',
    approach_offset_z_mm: 50.0, home_waypoint: 'home',
    default_vel_scale: 0.1, default_acc_scale: 0.05,
    grip_width_mm: 30.0, release_width_mm: 70.0, grip_force_n: 40.0,
    overwrite: true}"
'
```

`/vision/pick_pose`가 최신으로 publish되는 상태에서 program을 실행한다.

주의: 실장비 검증에서는 `/ur5/set_gripper` service와 `/fg_status`가 준비된 상태여야 한다. 그리퍼 노드가 없으면 fallback으로 program이 지나갈 수 있지만 실제 파지는 안 되므로 실장비 검증에서는 실패로 본다.

```bash
docker exec -it voice_robot-dev bash -lc '
source /opt/ros/humble/setup.bash
source /opt/voice_robot_ws/omni_kit/install/setup.bash
source /workspace/omni_kit/install/setup.bash
ros2 service call /ur5/ext/run_program voice_robot_interfaces/srv/RunProgram \
  "{program_name: 'Q', repeat_count: 1,
    vel_scale_override: 0.0, acc_scale_override: 0.0}"
'
```

통과 기준:

- service 응답 `success: true`
- source approach, source 하강, gripper close, source 상승이 최신 `/vision/pick_pose` 기준으로 실행됨
- target approach, target 하강, gripper open, target 상승은 `Q.yaml`의 `target_waypoint` 기준으로 실행됨
- `Q.yaml`은 실행 중 dirty해지지 않음

## 실패 메시지별 점검

### `vision_waypoint_failed: no /vision/pick_pose received`

`ext_control_node`가 시작된 뒤 아직 `/vision/pick_pose`를 한 번도 받지 못했다.

확인:

```bash
ros2 topic echo /vision/pick_pose --once
```

detector, RealSense pointcloud, hand-eye TF를 순서대로 확인한다.

### `vision_waypoint_failed: stale /vision/pick_pose`

마지막 pose가 `vision_pose_max_age_sec`보다 오래됐다. 기본값은 `5.0초`다.

확인:

```bash
ros2 topic hz /vision/pick_pose
```

블록이 ROI 밖에 있거나 detector가 confidence/expected-box 조건에서 후보를 거부하는지 detector 로그를 확인한다.

### `vision_waypoint_failed: frame_transform_failed: ...`

`/vision/pick_pose.header.frame_id`를 `base_link`로 변환하는 TF lookup이 실패했다.

확인:

```bash
ros2 topic echo /vision/pick_pose --once
```

`object_detector`가 pointcloud를 `base_link`로 transform하고 있는지 hand-eye TF와 config의 `base_frame`을 확인한다.

### `vision_source_override_failed: ...`

`run_program`에서 `source_waypoint: vision` 자동 override를 만들지 못했다.

확인 항목은 `vision_waypoint_failed` 계열과 같다.

### `/ur5/set_gripper` service 없음

OnRobot gripper service wrapper가 실행되지 않았거나 다른 service name으로 떠 있다.

확인:

```bash
ros2 service list | grep /ur5/set_gripper
```

터미널 2의 `onrobot_with_service.launch.py`를 다시 확인한다.

### `/fg_status` 미수신

OnRobot driver가 Compute Box와 통신하지 못했거나 `robot_ip`가 현장 IP와 다르다.

확인:

```bash
ros2 topic echo /fg_status --once
```

`robot_ip:=192.168.1.1`이 현장 Compute Box IP와 맞는지 확인한다.

### `gripper_timeout(...)`

`/ur5/set_gripper` service는 보이지만 응답이 timeout 안에 돌아오지 않았다.

확인:

- `/fg_status`가 계속 수신되는지
- Compute Box 네트워크 연결이 유지되는지
- `gripper_call_timeout_sec`가 현장 동작 시간에 비해 너무 짧지 않은지

### `gripper_fail: ...`

`/ur5/set_gripper` service가 실패 응답을 반환했다.

확인:

- 실패 message 본문
- open/close 목표 `width_mm`, `force_n`가 물체와 그리퍼 범위에 맞는지
- `/fg_status`의 `busy`, `grip_detected`, `actual_width_with_offset`

### `target_vision_waypoint_unsupported`

program의 `target_waypoint`가 `vision`이다. 이번 구현에서 `vision` 예약 이름은 source 자동 override와 approach 이동 전용이다.

해결:

- target은 `home`, `D` 같은 실제 저장 waypoint 이름으로 둔다.
- target 좌표도 runtime override해야 하면 `target_pose_override`를 명시한다.

### `workspace_violation`

후보 pose 또는 approach pose가 `ext_control_params.yaml`의 workspace box 밖이다.

확인:

- `/vision/pick_pose.pose.position`
- `vision_approach_offset_z_mm`
- `workspace_x/y/z_min/max`

### Pilz planning 실패

service 응답 message에 MoveIt/Pilz 실패가 표시된다.

확인:

- 후보 quaternion이 실제 TCP top-down 자세로 reachable한지
- `tcp_offset_xyz_mm`가 펜던트 TCP 설정과 맞는지
- 너무 낮은 z 또는 singularity에 가까운 자세가 아닌지

## 파라미터 조정

기본값은 `omni_kit/src/robots/ur5/ur5_ext_control/config/ext_control_params.yaml`에 있다.

```yaml
vision_pick_pose_topic: "/vision/pick_pose"
vision_virtual_waypoint_name: "vision"
vision_approach_offset_z_mm: 50.0
vision_pose_max_age_sec: 5.0
```

approach 높이를 더 띄우고 싶으면 `vision_approach_offset_z_mm`를 키운다.

## 정리

검증 후 launch들을 Ctrl-C로 종료한다.

정지나 protective stop 이후에는 다음 명령으로 복구한다.

```bash
ros2 service call /ur5/ext/recover std_srvs/srv/Trigger {}
```

**좌표저장**
ros2 service call /ur5/ext/save_waypoint voice_robot_interfaces/srv/SaveWaypoint "{name:
  'home', overwrite: true}"

**좌표이동**
ros2 service call /ur5/ext/move_to_waypoint voice_robot_interfaces/srv/MoveToWaypoint   "{waypoint_name: 'pick_ready', vel_scale: 0.3, acc_scale: 0.1}"
 /workspace/omni_kit/src/robots/ur5/ur5_ext_control/config/waypoints/home.yaml에 저장된다

## MEMO
> CODEX do not touch!!
### 크게 도는 문제 수정 계획

  ## Summary

  - 현재 증상은 목표 위치 문제가 아니라, 평행 그리퍼의 180도 대칭 orientation 후보 선택
    문제로 본다.
  - 같은 물체를 올바르게 집는 yaw는 보통 θ와 θ + 180° 두 개가 가능하다.
  - 지금처럼 -yaw, yaw - 180°, 180° - yaw를 detector에 고정 적용하면 특정 상황만 맞고 다
    른 시작 자세에서는 다시 크게 돌 수 있다.
  - 올바른 수정은 /vision/pick_pose의 grasp yaw 후보 θ, θ + 180° 중 현재 TCP yaw에서 더
    적게 도는 쪽을 선택하는 것이다.

  ## Key Changes

  - object_detector.box_detector는 다시 원래 의미로 되돌린다:
      - pick_yaw = long_axis_yaw + pi/2 + gripper_yaw_offset_rad
      - detector는 물체 기준 grasp yaw만 publish하고, 로봇 현재 자세는 고려하지 않는다.
  - ur5_ext_control의 vision waypoint 생성 단계에서 orientation을 보정한다:
      - /vision/pick_pose의 target yaw를 θ로 읽는다.
      - 최신 /tcp_pose_broadcaster/pose를 base_link 기준으로 변환해 current TCP yaw를 얻
        는다.
      - 후보 θ, θ + pi 중 current yaw와 angular distance가 더 작은 후보를 선택한다.
      - 선택된 yaw로 top-down RPY의 roll/pitch는 유지하고 yaw만 교체해 quaternion을 재생
        성한다.
  - 현재 TCP pose 변환 실패 또는 미수신 시에는 기존 /vision/pick_pose orientation을 그대
    로 사용하고 로그 메시지에 fallback 사유를 남긴다.

  ## Why This Fix

  - “크게 돌아서 올바르게 집는다”는 말은 최종 grasp 축은 맞지만, 대칭인 다른 TCP yaw를
    고르면 더 짧게 갈 수 있다는 뜻이다.
  - 180° - yaw는 180도 대칭 후보가 아니라 yaw 반사에 가까워서, 물체 각도에 따라 grasp 축
    자체가 달라질 수 있다.
  - 평행 그리퍼 대칭을 이용하려면 yaw와 yaw + 180° 중 하나를 골라야 한다.

  ## Tests

  - detector 테스트는 원래 raw PCA short-axis grasp yaw 기준으로 되돌린다.
  - vision_waypoint 테스트를 추가한다:
      - current yaw가 target yaw에 가까우면 기존 orientation 유지.
      - current yaw가 target + 180°에 가까우면 180도 대칭 quaternion 선택.
      - current pose가 없으면 기존 quaternion 보존.
  - 검증 명령:
      - voice_robot-dev 컨테이너에서 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest
        omni_kit/src/vision/object_detector/test omni_kit/src/robots/ur5/
        ur5_ext_control/test/test_vision_waypoint.py

  ## Assumptions

  - 최종 grasp 자체는 현재도 올바르며, 문제는 wrist/TCP가 불필요하게 크게 도는 경로다.
  - 그리퍼는 yaw 기준 180도 대칭으로 물체를 동일하게 집을 수 있다.
  - pending memory의 R2, R3는 최신 판단과 맞지 않으므로 적용하지 않는다. 구현 후 “현재
    TCP에 가까운 180도 대칭 후보 선택” 기준으로 새 후보를 제안한다.

---
### UR5 Vision 예약 Waypoint vision 연동
  ## Summary

  - 예약 waypoint 이름을 vision으로 정한다.
  - /ur5/ext/move_to_waypoint에서 waypoint_name: "vision"은 최신 /vision/pick_pose 위
    approach 위치로 이동만 한다.
  - /ur5/ext/run_program에서 program의 source_waypoint: vision이면 최신 /vision/pick_pose
    를 source 좌표로 자동 override해 집고, target waypoint로 이동한다.
  - .srv 인터페이스는 변경하지 않는다.

  ## Key Changes

  - ur5_ext_control 노드에 /vision/pick_pose PoseStamped subscriber와 최신 pose 수신 시간
    캐시를 추가한다.
  - config 기본값을 vision_virtual_waypoint_name: "vision"으로 맞추고, 기존 문서/샘플의
    vision_approach 표현은 vision으로 갱신한다.
  - move_to_waypoint("vision"):
      - 저장 waypoint YAML을 읽지 않는다.
      - 최신 pick pose가 없거나 stale이면 실패한다.
      - pose를 base_link 기준으로 정규화하고 vision_approach_offset_z_mm만큼 z+ offset을
        더해 PTP 이동한다.
      - 현재 TCP yaw가 있으면 pick yaw와 pick yaw+180도 중 가까운 yaw를 선택한다.
  - run_program:
      - program의 source_waypoint == "vision"이고 caller가 source_pose_override를 직접 주
        지 않았으면 최신 /vision/pick_pose를 source override로 사용한다.
      - 이 source override에는 approach offset을 미리 더하지 않는다. 기존 ProgramRunner
        step의 approach/descent/ascent offset 처리를 그대로 사용한다.
      - caller가 source_pose_override를 직접 주면 그 명시값을 우선한다.
      - target은 자동 vision override하지 않는다. target_pose_override가 필요하면 caller
        가 기존 필드로 명시한다.

  ## Test Plan

  - test_vision_waypoint.py:
      - missing/stale/frame mismatch 실패 유지
      - z offset 적용과 yaw 대칭 후보 선택 검증 유지
  - test_program_runner_dry.py:
      - 기존 source_pose_override가 source step만 대체하는 테스트 유지
      - override 사용 시 YAML load를 skip하는 테스트 유지
  - 노드 레벨 신규 검증:
      - /vision/pick_pose 샘플 수신 후 move_to_waypoint("vision")이 approach pose를 만드
        는지 확인
      - source_waypoint: vision, target_waypoint: D program 실행 시 source만 vision pose
        로 대체되고 target은 D YAML을 쓰는지 확인
  - 실행 명령:
      - PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 pytest omni_kit/src/robots/ur5/ur5_ext_control/
        test/test_vision_waypoint.py omni_kit/src/robots/ur5/ur5_ext_control/test/
        test_program_runner_dry.py
      - 필요 시 colcon build --packages-select ur5_ext_control

  ## Assumptions

  - /vision/pick_pose는 집을 블록의 TCP pick pose다.
  - vision 예약 이름은 source 자동 override와 move-to-approach 전용이다.
  - 후보 없음, stale pose, TF 실패, workspace violation, Pilz 실패는 fallback 없이 실패
    처리한다.
  - target_waypoint: vision 자동 동작은 이번 범위에 포함하지 않는다.
