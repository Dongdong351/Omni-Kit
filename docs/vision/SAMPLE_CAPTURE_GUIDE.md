# Freedrive Hand-Eye Sample Capture Guide

## 실행 전 준비

- RealSense color image와 camera info가 ROS로 들어오는지 확인한다.
  - 기본 토픽: `/camera/color/image_raw`, `/camera/color/camera_info`
- UR5 controller IP는 `192.168.1.11`로 통일한다.
- UR driver의 `joint_state_broadcaster`가 `/joint_states`를 계속 발행하는지 확인한다.
- 체커보드는 움직이지 않게 고정한다. 캡처 중 로봇만 움직이고 보드는 같은 위치를 유지한다.
- 기본 보드는 inner corner `15 x 7`, square size `0.0155 m`이다.
- 조명 반사, 어두운 영역, motion blur가 생기지 않게 카메라 노출과 주변 조명을 확인한다.

UR driver는 전체 음성 앱 대신 hand-eye에 필요한 상태 publish만 확보하는 경로로 띄운다.

Freedrive 샘플 캡처 중에는 `ur5_ext_control` bringup이나 `/ur5/ext/recover`를 쓰지
않는다. `recover`는 External Control program을 `PLAYING` 상태로 만들어 ROS reverse
interface가 로봇 제어권을 잡으므로, 손으로 움직이는 freedrive와 충돌한다.

topic과 TF만 받을 때는 UR driver를 직접 띄우고 joint controller는 활성화하지 않는다.

```bash
docker exec -it voice_robot-dev bash -lc '
source /opt/ros/humble/setup.bash
source /workspace/omni_kit/install/setup.bash
ros2 launch ur_robot_driver ur_control.launch.py \
  ur_type:=ur5 \
  robot_ip:=192.168.1.11 \
  launch_rviz:=false \
  initial_joint_controller:=passthrough_trajectory_controller \
  activate_joint_controller:=false
'
```

위 launch가 뜬 뒤, 별도 터미널에서 `/joint_states`와 TF만 확인한다.

```bash
docker exec -it voice_robot-dev bash -lc '
source /opt/ros/humble/setup.bash
source /workspace/omni_kit/install/setup.bash
ros2 topic hz /joint_states
'
```

필요하면 다음도 같은 방식으로 확인한다.

```bash
docker exec -it voice_robot-dev bash -lc '
source /opt/ros/humble/setup.bash
source /workspace/omni_kit/install/setup.bash
ros2 topic echo /joint_states --once
ros2 run tf2_ros tf2_echo base_link tool0
'
```

`/joint_states`는 실제 UR driver 값만 사용한다. hand-eye 캡처 중 fake/manual
`sensor_msgs/JointState` publish는 금지한다.

## Freedrive 반복 캡처

수동 freedrive는 로봇/teach pendant 쪽에서 직접 켜고 끈다. 캡처 도구는 로봇을 움직이거나 freedrive 상태를 제어하지 않으며, RTDE receive 연결도 열지 않는다. 현재 joint 값은 ROS `/joint_states` subscription으로만 읽는다.

예시 실행:

```bash
ros2 run object_detector capture_hand_eye_samples_interactive \
  --samples-file private/hand_eye/field_001/hand_eye_samples.yaml \
  --joint-states-topic /joint_states \
  --settle-sec 0.5 \
  --max-stale-sec 1.0 \
  --reject-on-checkerboard-failure
```

`--samples-file`을 생략하면 현재 디렉터리 아래 `private/hand_eye/<session_id>/hand_eye_samples.yaml`에 저장한다.

절차:

1. 로봇을 freedrive로 움직여 체커보드가 화면 안에 충분히 크게 보이게 한다.
2. 로봇을 완전히 멈춘다.
3. 터미널에서 `Enter` 또는 `c`를 누른다.
4. 도구가 `--settle-sec`만큼 기다린 뒤 최신 `/joint_states`, color image, camera info를 한 샘플로 저장한다.
5. 체커보드 검출 결과와 reprojection error를 확인한다.
6. 10개 이상, 권장 15개 내외가 될 때까지 서로 다른 wrist yaw/pitch/roll, 거리, 좌우 위치로 반복한다.
7. `q`를 눌러 종료한다.

체커보드가 검출되지 않은 샘플을 YAML에 남기지 않으려면 다음 옵션을 추가한다.

```bash
--reject-on-checkerboard-failure
```

OpenCV가 체커보드를 어떻게 봤는지 확인하려면 debug overlay를 같이 저장한다.
reject된 샘플 이미지는 삭제되지만, debug PNG는 남는다.

```bash
--checkerboard-debug-dir checkerboard_debug
```

이미 저장된 PNG를 따로 확인할 때는 다음 명령으로 corner overlay 이미지를 만든다.

```bash
ros2 run object_detector debug_checkerboard_detection \
  private/hand_eye/field_002/images/sample_01.png \
  --output private/hand_eye/field_002/checkerboard_debug/sample_01_checkerboard_debug.png
```

## 좋은 캡처 데이터 체크리스트

- 체커보드가 화면 밖으로 잘리지 않는다.
- 보드가 너무 작지 않고 corner가 선명하다.
- wrist yaw, pitch, roll 변화가 충분하다.
- 카메라와 보드 사이 거리, 좌우/상하 위치가 다양하다.
- 같은 자세를 반복하지 않는다.
- 로봇이 움직이는 중에 캡처하지 않는다.
- blur, 반사, 어두운 조명, 강한 그림자를 피한다.
- `/joint_states`가 stale이면 캡처 실패로 보고 ROS driver 상태를 먼저 확인한다.

## 토픽 publish 기준

hand-eye 캡처 중에 publish가 필요한 토픽은 없다. 캡처 도구는 `/joint_states`,
`/camera/color/image_raw`, `/camera/color/camera_info`를 subscribe만 한다.

`/ur5_command` publish는 `ur5_waypoint_controller`를 별도 smoke test로 실행한 경우에만
사용한다. 캘리브레이션 샘플 수집 중에는 pick/place 명령을 보내지 않는다.

```bash
ros2 topic pub --once /ur5_command std_msgs/msg/String "{data: 'z'}"
```

`z`는 base frame z+ 방향 smoke test용이다. `15` 같은 pick/place 명령은 hand-eye
캡처 중 사용하지 않고, 캡처 자세는 freedrive로 만든다.

## 나쁜 샘플 예

- board clipped: 체커보드 일부가 화면 밖으로 나간 이미지
- blur: 로봇 정지 전 또는 긴 노출로 corner가 흐린 이미지
- repeated pose: wrist와 target 위치가 거의 같은 샘플 반복
- too far: 체커보드가 작아 corner sub-pixel refinement가 불안정한 이미지
- detection failure: `15 x 7` inner corner 검출 실패

## Solve 및 검증

샘플을 모은 뒤 보정을 푼다.

```bash
ros2 run object_detector solve_hand_eye_calibration \
  --samples-file private/hand_eye/field_001/hand_eye_samples.yaml \
  --output-file private/hand_eye/field_001/hand_eye_calibration.yaml \
  --resolved-samples-output private/hand_eye/field_001/resolved_hand_eye_samples.yaml
```

solver는 다음 품질 정보를 출력하고 YAML에도 기록한다.

- 샘플 수가 10개 미만이면 warning
- 샘플별 checkerboard reprojection error
- 샘플별 `T_base_target` translation/rotation 편차
- outlier 후보
- 전체 `T_base_target` translation RMS/max, rotation RMS/max

기본 해석은 reprojection RMS가 낮을수록 좋고, target pose spread가 큰 샘플은 재촬영 후보라는 것이다. outlier 후보가 있으면 해당 PNG를 열어 clipped board, blur, 같은 pose 반복 여부를 먼저 확인한다.

측정 YAML을 publish하고 TF 체인을 검증한다.

```bash
ros2 run object_detector publish_hand_eye_tf \
  --config-file private/hand_eye/field_001/hand_eye_calibration.yaml
```

```bash
ros2 run object_detector verify_hand_eye_tf \
  --config-file private/hand_eye/field_001/hand_eye_calibration.yaml \
  --lookup-base-camera \
  --check-pointcloud-transform
```
