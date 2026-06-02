# UR5 슬롯 픽플레이스 실행 명령어

두 패키지(`ur5_rtde_control`, `ur5_waypoint_controller`)의 실행 명령 + 사전 조건.

## 공통 사전 조건

### 펜던트 (PolyScope 3, CB3)

| 패키지 | 펜던트 상태 |
|---|---|
| `ur5_rtde_control` | **Welcome Screen 또는 빈 program** — ur_rtde가 자체 control script 자동 push |
| `ur5_waypoint_controller` | **External Control URCap의 `ext_ctrl.urp` 실행** (사용자가 ▶ 누름) |

**두 패키지 동시 실행 불가**. 펜던트는 한 번에 하나의 control program만 가능. 전환 시 펜던트에서 program stop 후 다른 launch.

### 워크스페이스

```bash
cd /home/sf/S14P31S303/omni_kit
source install/setup.bash
```

빌드 필요 시:
```bash
colcon build --symlink-install --packages-select ur5_rtde_control
# 또는
colcon build --symlink-install --packages-select ur5_waypoint_controller
```

---

## 1. `ur5_rtde_control` (ur_rtde 기반, 가벼움)

ur_robot_driver / ur_moveit_config **불필요**. `slot_runner` 한 launch로 끝.

### 일반 사용 (그리퍼 포함)

```bash
# 터미널 1: 그리퍼 드라이버
ros2 launch onrobot_driver onrobot.launch.py gripper_type:=2fg7

# 터미널 2: slot_runner
ros2 launch ur5_rtde_control slot_runner.launch.py
```

### 벤치마크 / 디버깅 (그리퍼 OFF, 안전한 jog 속도)

```bash
ros2 launch ur5_rtde_control slot_runner.launch.py \
  gripper_enable:=false \
  jog_joint_speed_rad_s:=0.087    # 5°/s
```

### 주요 launch 인자

| 인자 | 기본값 | 의미 |
|---|---|---|
| `robot_ip` | `192.168.1.102` | UR5 controller IP |
| `gripper_enable` | `true` | false면 그리퍼 호출 skip |
| `transit_velocity_m_s` | `0.20` | 큰 이동 cartesian (m/s) |
| `approach_velocity_m_s` | `0.05` | descent / ascent (m/s) |
| `joint_speed_rad_s` | `0.785` | 일반 큰 이동 (45°/s) |
| `jog_joint_speed_rad_s` | `0.175` | j 명령 (10°/s) |
| `command_source` | `keyboard` | `keyboard` 또는 `topic` (STT용) |

전체 인자: `ros2 launch ur5_rtde_control slot_runner.launch.py --show-args`

---

## 2. `ur5_waypoint_controller` (MoveIt + passthrough, ROS2 표준)

3 launch 필요.

```bash
# 터미널 1: ur_robot_driver (passthrough 컨트롤러)
ros2 launch ur_robot_driver ur_control.launch.py \
  ur_type:=ur5 robot_ip:=192.168.1.102 launch_rviz:=true \
  initial_joint_controller:=passthrough_trajectory_controller

# 펜던트에서 ext_ctrl.urp 실행 (▶ Play)

# 터미널 2: 그리퍼
ros2 launch onrobot_driver onrobot.launch.py gripper_type:=2fg7

# 터미널 3: MoveIt2
ros2 launch ur_moveit_config ur_moveit.launch.py ur_type:=ur5

# 터미널 4: slot_runner
ros2 launch ur5_waypoint_controller slot_runner.launch.py
```

---

## 키보드 매핑 (두 패키지 공통 + ur_rtde_control 추가)

| 입력 | 동작 |
|---|---|
| `<src><tgt>` (1-8 두 자리) | 픽플레이스 (예: `15` = pick_1 → place_1) |
| `m<slot>` | 안전 이동 (above 경유 → cartesian descent) |
| `z` | 현재 위치에서 z+30mm 검증 |
| `q` / Ctrl-C | 종료 |

### `ur5_rtde_control` 전용

| 입력 | 동작 |
|---|---|
| `j<slot>` | 단순 moveJ (IK 우회, 느린 속도) — 슬롯 좌표 검증용 |
| `r<slot>` | 현재 joint 좌표를 슬롯에 record + yaml 갱신 |
| `b` | 벤치마크 (1→5, 2→6, 3→7, 4→8 자동 + 사이클 시간) |
| `x` | protective stop unlock |
| `m<a/b/c>`, `j<a/b/c>`, `r<a/b/c>` | 안전 테스트 위치 (책상에서 여유 있는 곳) |

슬롯 키:
- `1`~`4` = pick_1~4
- `5`~`8` = place_1~4
- `a`/`b`/`c` = test_a/b/c (ur5_rtde_control 전용)

---

## STT 토픽 모드 (외부 노드 통합)

명령어를 키보드 대신 토픽으로:

```bash
ros2 launch ur5_rtde_control slot_runner.launch.py command_source:=topic

# 다른 노드에서
ros2 topic pub --once /ur5_command std_msgs/String "data: '15'"
ros2 topic pub --once /ur5_command std_msgs/String "data: 'mb'"
ros2 topic pub --once /ur5_command std_msgs/String "data: 'b'"
```

`ur5_waypoint_controller`도 동일한 토픽 인터페이스 지원.

---

## 펜던트 함정 회피

**`ur5_rtde_control` 사용 중 펜던트 Move 탭 진입 금지** — control script 죽음 → "Another thread is already controlling the robot" 에러. 다음 motion 명령에서 자동 복구되긴 하지만 안전 위해 회피.

control script 죽음 감지 시 자동 복구 메시지:
```
⚠ control program 멈춤 감지 — 자동 재시작 시도
✓ control program 재시작 성공
```

protective stop 발생 시 `x` 키 또는 펜던트에서 직접 unlock.
