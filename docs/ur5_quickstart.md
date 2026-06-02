# UR5 Quickstart — Freedrive + Waypoint + Program + Gripper

UR5 robot (+ OnRobot 2FG7 gripper)을 ros2_control + MoveIt + Pilz로 제어하기
위한 **모든 사용 가능 인터페이스 + 명령어 + 시나리오 reference**.

LLM/STT 기반 자연어 제어 시 이 문서를 system prompt 또는 reference doc로
주입해 robot을 학습 가능. 인터페이스 시그니처 + 사용 패턴 + 안전 한계 + 진단
모두 포함.

> 환경: 실로봇 192.168.1.11 또는 URsim 192.168.56.101.
> Docker `voice_robot` 컨테이너 (host network, ROS_DOMAIN_ID=0 default).
> 팀원 노드 충돌 시 `.bashrc + docker-compose env + Dockerfile ENV` 3곳 동기로 1~232 변경.

## 인터페이스 요약 표 (LLM/자동화 reference)

### Services (모두 `voice_robot_interfaces`)

| Service path | 타입 | 용도 | 핵심 인자 |
|---|---|---|---|
| `/ur5/ext/recover` | std_srvs/Trigger | estop 또는 protective stop 후 복구 (펜던트 ▶ 효과) | (없음) |
| `/ur5/ext/emergency_stop` | EmergencyStop | 즉시 정지 (urscript stopj + cancel + dashboard stop 3채널) | `bool graceful, string source` |
| `/ur5/ext/set_freedrive` | SetFreedrive | freedrive 모드 toggle (사람 손 이동) | `bool enable` |
| `/ur5/ext/save_waypoint` | SaveWaypoint | 현재 TCP, vision 후보, 기존 waypoint를 yaml로 저장 | `string name, bool overwrite, string source` (`""`/`tcp`, `vision:<label>`, `waypoint:<name>`) |
| `/ur5/ext/save_waypoint_from_joints` | SaveWaypointFromJoints | joint 6개(deg)로 가상 FK → yaml 저장 (robot 안 움직임). config 비어있는 환경에서 home 정의용 | `string name, float64[6] joints_deg, bool overwrite` |
| `/ur5/ext/list_waypoints` | ListWaypoints | 저장된 waypoint 이름 목록 | (없음) |
| `/ur5/ext/move_to_waypoint` | MoveToWaypoint | 저장된 waypoint **또는 직접 PoseStamped**로 PTP 이동 (vision 통합) | `string waypoint_name`(또는 `geometry_msgs/PoseStamped target_pose`), `float64 vel_scale, acc_scale`. 이름과 pose 둘 중 하나만 채울 것 |
| `/ur5/ext/save_program` | SaveProgram | pickplace 패턴 program 자동 생성 + yaml 저장 | `string name, source_waypoint, target_waypoint, home_waypoint`, `float64 approach_offset_z_mm, default_vel_scale, default_acc_scale, grip_width_mm, release_width_mm, grip_force_n`, `bool overwrite` |
| `/ur5/ext/list_programs` | ListPrograms | 저장된 program 이름 목록 | (없음) |
| `/ur5/ext/run_program` | RunProgram | program 실행 (loop만 N회 반복, home 시작/종료). source/target waypoint를 vision 좌표로 runtime override 가능 (yaml 안 dirty) | `string program_name, uint32 repeat_count, float64 vel_scale_override, acc_scale_override, geometry_msgs/PoseStamped source_pose_override, target_pose_override` |
| `/ur5/set_gripper` | SetGripper | OnRobot 2FG7 그리퍼 제어 (service-기반) | `string action ("close"|"open"|"stop"), float64 width_mm, force_n` |

### Actions

| Action path | 타입 | 용도 | 핵심 인자 |
|---|---|---|---|
| `/ur5/move_to_pose` | voice_robot_interfaces/MoveToPose | PTP/LIN 모션 (base/tool/home frame) 또는 joint 6축 직접 이동 | `string reference_frame ("base"|"tool"|"home"), Vector3 position_mm, orientation_rpy_deg, string motion_type ("PTP"|"LIN"), float64 vel_scale, acc_scale, bool dry_run, string home_name, float64[] joint_angles_deg` |

### Topics (publisher / 50Hz 가정)

| Topic | 타입 | 방향 | 용도 |
|---|---|---|---|
| `/ur5/motion_state` | std_msgs/String | pub | 모션 상태 (`idle` / `planning` / `executing` / `cancelling` / `error` / `freedrive` / `running_program`) |
| `/tcp_pose_broadcaster/pose` | geometry_msgs/PoseStamped | pub | TCP pose (frame_id="base", URScript 기준 — base_link와 Z축 180° 회전 차이) |
| `/joint_states` | sensor_msgs/JointState | pub | joint 위치 (waypoint capture 시 같이 저장됨) |
| `/io_and_status_controller/robot_program_running` | std_msgs/Bool | pub (latched) | robot 측 program 활성 여부 (false→true 전이가 controller_stopper trigger) |
| `/io_and_status_controller/safety_mode` | ur_dashboard_msgs/SafetyMode | pub | NORMAL=1, PROTECTIVE_STOP=3, EMERGENCY=6/7 등 |
| `/fg_status` | onrobot_msgs/FGStatus | pub | OnRobot 그리퍼 상태 (`busy`, `grip_detected`, `raw_diameter`, `min/max_diameter`, `force_applied`) |
| `/fg_command` | onrobot_msgs/FGCommand | sub | OnRobot 그리퍼 명령 (raw — service wrapper가 발행) |
| `/freedrive_mode_controller/enable_freedrive_mode` | std_msgs/Bool | sub | freedrive enable (5Hz publish 필요, RELIABLE+VOLATILE) |

### Motion state 전이

```
idle ─[set_freedrive(true)]→ freedrive ─[set_freedrive(false)]→ idle
idle ─[move_to_pose / move_to_waypoint]→ executing ─[완료]→ idle
idle ─[run_program]→ running_program ─[완료]→ idle
[any] ─[emergency_stop]→ cancelling ─[recover]→ idle
[any] ─[protective_stop 자동감지]→ error ─[recover]→ idle
```

## LLM/자연어 → ROS 명령 매핑 패턴

자연어 명령을 ROS service/action으로 변환하는 표준 패턴.

| 자연어 의도                                    | ROS 명령 시퀀스                                                                                                                                                                                                                                                |
| ----------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| "준비해" / "복구해" / "다시 시작"                   | `/ur5/ext/recover`                                                                                                                                                                                                                                        |
| "정지" / "멈춰"                               | `/ur5/ext/emergency_stop {graceful: false, source: 'voice'}`                                                                                                                                                                                              |
| "부드럽게 멈춰"                                 | `/ur5/ext/emergency_stop {graceful: true, source: 'voice'}`                                                                                                                                                                                               |
| "홈으로 가"                                   | `/ur5/move_to_pose {reference_frame: home, motion_type: PTP, vel_scale: 0.3, acc_scale: 0.1}`                                                                                                                                                             |
| "joint값 (0,-90,90,-90,-90,0)으로 이동해"       | `/ur5/move_to_pose {joint_angles_deg: [0,-90,90,-90,-90,0], vel_scale: 0.3, acc_scale: 0.1}` (len=6이면 reference_frame/position/orientation 무시, joint PTP로 이동)                                                                                             |
| "X=400, Y=0, Z=350으로 가"                   | `/ur5/move_to_pose {reference_frame: base, position_mm: {x: 400, y: 0, z: 350}, orientation_rpy_deg: {x: 180, y: 0, z: -90}, motion_type: PTP, vel_scale: 0.3, acc_scale: 0.1}`                                                                           |
| "5cm 위로" (현재 자세 기준)                       | `/ur5/move_to_pose {reference_frame: tool, position_mm: {z: 50}, motion_type: LIN, vel_scale: 0.1, acc_scale: 0.1}`                                                                                                                                       |
| "여기 위치 B로 저장해"                            | `set_freedrive(true)` 안 한 상태에서 `/ur5/ext/save_waypoint {name: B, overwrite: true}`                                                                                                                                                                        |
| "joint값 (0,-90,90,-90,-90,0)으로 home 저장해줘" | `/ur5/ext/save_waypoint_from_joints {name: home, joints_deg: [0,-90,90,-90,-90,0], overwrite: true}` (J1..J6 = shoulder_pan, shoulder_lift, elbow, wrist_1, wrist_2, wrist_3. robot 안 움직임 — 가상 FK로 cartesian 계산)                                          |
| "수동으로 움직일 거야" / "프리드라이브"                  | `/ur5/ext/set_freedrive {enable: true}`                                                                                                                                                                                                                   |
| "프리드라이브 종료"                               | `/ur5/ext/set_freedrive {enable: false}`                                                                                                                                                                                                                  |
| "B 위치로 가"                                 | `/ur5/ext/move_to_waypoint {waypoint_name: B, vel_scale: 0.3, acc_scale: 0.1}`                                                                                                                                                                            |
| "vision이 잡은 위치 위로 가"                      | `/ur5/ext/move_to_waypoint {waypoint_name: vision, vel_scale: 0.3, acc_scale: 0.1}` (최신 `/vision/pick_pose` + approach offset)                                                                                                                            |
| "이 좌표로 가"                                 | `/ur5/ext/move_to_waypoint {waypoint_name: "", target_pose: <PoseStamped>, vel_scale: 0.3, acc_scale: 0.1}` (PoseStamped 직접 지정)                                                                                                                           |
| "B에서 D로 옮기는 프로그램을 Q로 저장해"                 | `/ur5/ext/save_program {name: Q, source_waypoint: B, target_waypoint: D, approach_offset_z_mm: 100.0, home_waypoint: home, default_vel_scale: 0.3, default_acc_scale: 0.1, grip_width_mm: 37.5, release_width_mm: 55, grip_force_n: 40, overwrite: true}` |
| "Q 실행해"                                   | `/ur5/ext/run_program {program_name: Q, repeat_count: 1, vel_scale_override: 0, acc_scale_override: 0}`                                                                                                                                                   |
| "Q를 5번 반복해"                               | `/ur5/ext/run_program {program_name: Q, repeat_count: 5, ...}`                                                                                                                                                                                            |
| "vision_program 실행해" / "비전 프로그램 실행해"      | 현재 선택된 `/vision/pick_pose`를 사용해 블럭 번호를 되묻지 않고 안전 확인 후 `ros2 service call /ur5/ext/run_program voice_robot_interfaces/srv/RunProgram "{program_name: 'vision_program', repeat_count: 1, vel_scale_override: 0.0, acc_scale_override: 0.0}"`                |
| "Q를 vision source로 실행" / "인식한 블록을 D로 놔"   | `Q.yaml`의 `source_waypoint: vision` + `/ur5/ext/run_program {program_name: Q, repeat_count: 1}`                                                                                                                                                           |
| "Q를 이 좌표 source로 실행"                      | `/ur5/ext/run_program {program_name: Q, repeat_count: 1, source_pose_override: <PoseStamped>}` (명시 override가 자동 vision보다 우선)                                                                                                                              |
| "천천히 해봐" / "시연용"                          | `vel_scale_override: 0.05, acc_scale_override: 0.05`                                                                                                                                                                                                      |
| "그리퍼 닫아" / "잡아"                           | `/ur5/set_gripper {action: close, width_mm: 30, force_n: 40}`                                                                                                                                                                                             |
| "그리퍼 열어" / "놔"                            | `/ur5/set_gripper {action: open, width_mm: 70, force_n: 40}`                                                                                                                                                                                              |
| "프로그램 목록 보여줘"                             | `/ur5/ext/list_programs`                                                                                                                                                                                                                                  |
| "위치들 보여줘"                                 | `/ur5/ext/list_waypoints`                                                                                                                                                                                                                                 |
| "현재 위치는?"                                 | `/tcp_pose_broadcaster/pose` 토픽 1회 echo                                                                                                                                                                                                                   |
| "그리퍼 width는?"                             | `/fg_status` 토픽 1회 echo (`raw_diameter` 또는 `actual_width_with_offset`)                                                                                                                                                                                    |

`vision_program` 직접 실행은 이미 선택된 비전 블럭을 사용한다. LLM은 "몇 번
블럭을 집을까요?"라고 되묻지 않고, 선택 없음/오래된 비전 좌표/실행 불가 상태는
`ext_control` 실행 결과로 실패 처리한다. 단, 프로그램 저장/생성 문맥에서는 어떤
블럭 또는 waypoint를 저장할지 되물을 수 있다.

### LLM이 따를 안전 흐름

1. **명령 받으면 먼저 `/ur5/motion_state` 확인**. `idle` 아니면 안전한 transition 먼저 (예: freedrive 중이면 종료).
2. **모션 시작 전 `/ur5/ext/recover` 한 번** (특히 노드 시작 직후 또는 estop/error 후).
3. **vel_scale 보수적 (0.3 default)**. 더 빠르게 명시 요청 없으면 안 올림.
4. **acc_scale 떨림 시 0.1**. 무거운 payload면 0.05까지.
5. **워크스페이스 검증**: TCP target z >= 0.01m, x/y in ±0.7m. 벗어나면 사용자에 알림.
6. **emergency_stop은 즉시 호출 가능** — 어떤 state에서도.

## 안전 한계 / 정책 (LLM 의사결정 reference)

### vel/acc scaling factor (0.0~1.0)

**joint URDF limit에 곱하는 비율** — 절대 m/s 아님. 권장 프리셋:

| 시나리오 | vel | acc | 비고 |
|---|---|---|---|
| OnRobot + 정밀 pickplace (default) | 0.3 | 0.1 | 떨림 거의 없음. 첫 시도. |
| 일반 작업 | 0.3 | 0.2 | 노드 default. |
| 빠른 작업 (가벼운 payload) | 0.5 | 0.3 | OnRobot에서 떨릴 수 있음. |
| 시연 슬로우 | 0.05 | 0.05 | run override. |

**떨림 발생 시**: `acc_scale`부터 낮춤 (0.3 → 0.1). vel은 cruise라 떨림 무관.

### Workspace box (base_link 기준)

```
x ∈ [-0.7, 0.7] m
y ∈ [-0.7, 0.7] m
z ∈ [0.01, 1.2] m       # 작업물 pickup용으로 0.01까지 허용
```

벗어나면 `workspace_violation` 거부. waypoint 자체 (joint goal 사용 시)는 검증 skip — robot이 freedrive로 실제 도달한 자세이므로.

### 좌표계 — base_link vs base 함정

**TCP 입력은 base_link (ROS-Industrial 표준) 기준**. 펜던트의 base feature와 **Z축 180° 회전 차이** — X/Y 부호 반전.

- ROS pose `(0.4, 0, 0.3)` ↔ 펜던트 표시 `(-400, 0, 300)`
- `/tcp_pose_broadcaster/pose`는 frame_id="base" (URScript 기준). 우리 패키지 내부에서 자동 변환.

LLM은 사용자 자연어 입력을 base_link 기준으로 해석. 펜던트 화면 좌표 보고 입력했다면 X/Y 부호 반전 안내.

### Gripper 한계 (OnRobot 2FG7)

| 항목 | 값 |
|---|---|
| diameter range | 33–71 mm (status에서 확인) |
| max force | 140 N |
| min force | 20 N |
| grip_type | 0 (external, 외부 잡기) |

`grip_width_mm`은 작업물 두께 +/- 약간. `release_width_mm`은 작업물보다 충분히 큰 값 (default 70 = max 직전).

### Pickplace template 흐름 (`save_program` 호출 시 자동 생성)

```
setup    : PTP to home
loop × N : 1. PTP to source approach (z + offset)
           2. action gripper_open    ← pre-pickup reset (release_width)
           3. LIN to source (하강)
           4. action gripper_close   ← grip_width / grip_force_n
           5. LIN to source approach (상승)
           6. PTP to target approach
           7. LIN to target (하강)
           8. action gripper_open    ← release_width
           9. LIN to target approach (상승)
teardown : PTP to home
```

`repeat_count=N`이면 home으로 복귀는 시작/끝 1회씩만. loop만 N회 반복.

### vel/acc 우선순위 (런타임)

```
1. step.vel_scale (template 자동 생성에는 명시 안 됨)
2. run override (vel_scale_override > 0)
3. program default (save 시 박은 값)
4. 노드 default (0.3 / 0.3)
```

## 0. Docker 진입

```bash
# 컨테이너 띄우고 접속
docker compose -f docker-compose.voice.yml up -d
docker compose -f docker-compose.voice.yml exec voice_robot bash
# 또는
docker exec -it voice_robot bash
```

## 1. 빌드

```bash
cd /workspace/omni_kit

# 빌드 찌꺼기 (필요 시)
rm -rf build install log

# 의존성
rosdep update
rosdep install --from-paths src --ignore-src -r -y \
  --skip-keys "warehouse_ros_mongo message_generation"

# 전체 빌드 (Phase 4 신규: onrobot_gripper_service)
colcon build --symlink-install --packages-skip dobot_msgs_v4 cr_robot_ros2

# 또는 이번 세션 변경분만
colcon build --symlink-install \
  --packages-select voice_robot_interfaces ur5_ext_control onrobot_gripper_service

source /workspace/omni_kit/install/setup.bash
```

## 2. 노드 띄우기 (2 터미널)

### 터미널 1 — OnRobot driver + Gripper service (한 launch로 합침)

```bash
ros2 launch onrobot_gripper_service onrobot_with_service.launch.py \
  gripper_type:=2fg7
# onrobot.launch.py + gripper_service.launch.py 둘 다 include.
# 한 process에 prefix 출력으로 합쳐짐:
#   [onrobot_node-1] ...
#   [gripper_service_node-2] ...
# /fg_command, /fg_status, /ur5/set_gripper 모두 노출.
# 옵션: gripper_type, robot_ip, service_name, max_force_n, min_force_n.
```

> 노드별 분리 터미널 원하면 tmux 같은 외부 스크립트 (이 launch 외 별도).

### 터미널 2 — UR5 ext_control bringup

```bash
ros2 launch ur5_ext_control bringup.launch.py \
  robot_ip:=192.168.1.11 launch_rviz:=false
# 모든 ext_control service / action / topic 노출
```

> URsim일 때: `robot_ip:=192.168.56.101`.

## 3. Estop & Recover (기존)

```bash
# Recover (= 펜던트 ▶ 효과). estop 후 또는 노드 시작 직후 첫 호출
ros2 service call /ur5/ext/recover std_srvs/srv/Trigger

# Emergency stop
ros2 service call /ur5/ext/emergency_stop voice_robot_interfaces/srv/EmergencyStop \
  "{graceful: false, source: 'manual'}"
```

## 4. 기본 모션 (이전 세션 — 그대로 사용)

```bash
# 현재 TCP 위치 확인 (frame_id="base", URScript 기준)
ros2 topic echo /tcp_pose_broadcaster/pose --once

# Home 이동 (PTP) — config의 home_joints_deg [0,-90,90,-90,-90,0] joint goal 사용 (IK 우회).
ros2 action send_goal /ur5/move_to_pose voice_robot_interfaces/action/MoveToPose \
  '{reference_frame: "home", home_name: "",
    motion_type: "PTP", vel_scale: 0.3, acc_scale: 0.1, dry_run: false}'

# Base frame 절대 좌표 (base_link 기준 — Z축 180° 회전 차이 주의).
# vel_scale 0.3 / acc_scale 0.1이 노드 default. acc 더 낮추면 떨림 ↓.
ros2 action send_goal /ur5/move_to_pose voice_robot_interfaces/action/MoveToPose \
  '{reference_frame: "base", position_mm: {x: 400.0, y: 0.0, z: 350.0},
    orientation_rpy_deg: {x: 180.0, y: 0.0, z: -90.0},
    motion_type: "PTP", vel_scale: 0.3, acc_scale: 0.1, dry_run: false}' --feedback

# Tool frame 상대 변위
ros2 action send_goal /ur5/move_to_pose voice_robot_interfaces/action/MoveToPose \
  '{reference_frame: "tool", position_mm: {x: 0.0, y: 0.0, z: 50.0},
    orientation_rpy_deg: {x: 0.0, y: 0.0, z: 0.0},
    motion_type: "LIN", vel_scale: 0.1, acc_scale: 0.1, dry_run: false}' --feedback
```

## 5. Freedrive 모드 (Phase 4 PR1)

```bash
# 진입 — 손으로 robot 직접 이동 가능. tcp_pose 추적 정상 동작.
ros2 service call /ur5/ext/set_freedrive voice_robot_interfaces/srv/SetFreedrive \
  "{enable: true}"

# 현재 자세 확인 (손으로 움직이면서)
ros2 topic echo /tcp_pose_broadcaster/pose --once

# 종료
ros2 service call /ur5/ext/set_freedrive voice_robot_interfaces/srv/SetFreedrive \
  "{enable: false}"

# (옵션) enable 토픽 publish 주기 측정
python3 /workspace/omni_kit/src/robots/ur5/ur5_ext_control/test/measure_freedrive_publish_jitter.py \
  --samples 50
```

## 6. Waypoint 저장 / 조회 / 이동 (Phase 4 PR2 + joint PTP 우선)

```bash
# 현재 TCP를 waypoint로 저장. /joint_states latest도 같이 yaml에 저장됨
# (saved_joints_deg). singularity 자세도 capture 안전.
ros2 service call /ur5/ext/save_waypoint voice_robot_interfaces/srv/SaveWaypoint \
  "{name: 'B', overwrite: true}"

# 최신 /vision/pick_poses의 block_1 center_m 위치를 O waypoint로 저장.
# saved_joints_deg는 비워져 run_program에서 pose goal 경로를 사용.
ros2 service call /ur5/ext/save_waypoint voice_robot_interfaces/srv/SaveWaypoint \
  "{name: 'O', overwrite: true, source: 'vision:block_1'}"

# 기존 waypoint X를 P 이름으로 복사.
ros2 service call /ur5/ext/save_waypoint voice_robot_interfaces/srv/SaveWaypoint \
  "{name: 'P', overwrite: true, source: 'waypoint:X'}"

# 저장된 목록
ros2 service call /ur5/ext/list_waypoints voice_robot_interfaces/srv/ListWaypoints "{}"

# 저장된 위치로 PTP 이동
ros2 service call /ur5/ext/move_to_waypoint voice_robot_interfaces/srv/MoveToWaypoint \
  "{waypoint_name: 'B', vel_scale: 0.3, acc_scale: 0.1}"

# yaml 직접 확인 (저장 위치)
cat /workspace/omni_kit/src/robots/ur5/ur5_ext_control/config/waypoints/B.yaml
```

### 6.1 직접 좌표 모드 — vision picking 통합 (fix/vision_picking_service)

vision 노드가 publish한 `geometry_msgs/PoseStamped` (예: `/vision/pick_pose`,
frame_id="base_link", m + quaternion)를 yaml 저장 없이 즉시 실행. waypoint_name을
빈 문자열로 두고 target_pose에 PoseStamped를 그대로 실으면 됨. 둘 다 채워져
있거나 둘 다 비어있으면 reject.

```bash
# 좌표 직접 입력 (vision 출력을 그대로 service 인자로 전달)
ros2 service call /ur5/ext/move_to_waypoint voice_robot_interfaces/srv/MoveToWaypoint \
  "{waypoint_name: '',
    target_pose: {header: {frame_id: 'base_link'},
                  pose: {position: {x: 0.45, y: 0.01, z: 0.05},
                         orientation: {x: 0.92, y: 0.39, z: 0.0, w: 0.0}}},
    vel_scale: 0.3, acc_scale: 0.1}"

# 거부 케이스 (의도 모호 → success=False)
#   - waypoint_name과 target_pose 둘 다 채움
#   - 둘 다 비움
```

frame_id가 base_link가 아니어도(예: `camera_color_optical_frame`) `transform_to_base_frame`
이 자동 TF lookup. workspace check + tool0 변환은 기존 경로와 동일.

### 6.2 예약 waypoint `vision` — vision picking approach 이동

`waypoint_name: "vision"`은 저장된 waypoint YAML을 읽지 않고 최신
`/vision/pick_pose`를 사용한다. `move_to_waypoint`에서는 pick pose에
`vision_approach_offset_z_mm`만큼 base z+ offset을 더해 블록 위 approach 자세까지만
PTP 이동한다. 실제 하강과 그리퍼 close는 program 실행에서 수행한다.

```bash
ros2 service call /ur5/ext/move_to_waypoint voice_robot_interfaces/srv/MoveToWaypoint \
  "{waypoint_name: 'vision', vel_scale: 0.3, acc_scale: 0.1}"
```

### 6.3 joint 값 직접 입력으로 저장 — config 비어있을 때 home 정의 (feat/save_waypoint_from_joints)

`config/waypoints/home.yaml`이 없는 fresh 환경(예: 다른 팀원의 local)이거나 LLM이 joint 6개로
자세를 명시하고 싶을 때. **robot 안 움직임** — MoveIt `/compute_fk`로 가상 FK 계산 →
tool0 pose에 TCP offset 적용 → cartesian + joint 둘 다 yaml에 저장. 이후 `MoveToWaypoint(name)` /
`RunProgram`의 `home_waypoint`로 그대로 사용 가능.

```bash
ros2 service call /ur5/ext/save_waypoint_from_joints \
  voice_robot_interfaces/srv/SaveWaypointFromJoints \
  "{name: 'home', joints_deg: [0.0, -90.0, 90.0, -90.0, -90.0, 0.0], overwrite: true}"
```

joint 순서 (UR ROS 표준):
- J1 = shoulder_pan, J2 = shoulder_lift, J3 = elbow,
  J4 = wrist_1, J5 = wrist_2, J6 = wrist_3

자동 검증:
- joint 길이 = 6, 각 joint ±360deg 이내 (URDF가 더 엄격 차단).
- `/compute_fk` 가용성 (MoveIt move_group 안 떠있으면 reject).
- workspace check — TCP frame, **TCP offset 178.9mm 적용된 z**로 z_min 검사.
- base_link vs base 함정: compute_fk가 ROS base_link로 반환하므로 우리 작업 frame과 일치.
  펜던트(URScript "base") 화면 좌표와 비교 시 X/Y 부호 반전 자연스러움.

## 7. Program 저장 / 조회 / 실행 (Phase 4 PR3 + v2 gripper)
********
```bash
# pickplace 패턴 자동 생성 + 저장
# - source/target은 미리 저장된 waypoint 이름
# - approach_offset_z_mm 0이면 default 100mm
# - default_vel_scale/acc_scale 0이면 노드 default 0.3/0.3
# - grip_width_mm/release_width_mm/grip_force_n 0이면 template default 37.5/55/40
ros2 service call /ur5/ext/save_program voice_robot_interfaces/srv/SaveProgram \
  "{name: 'Q', source_waypoint: 'B', target_waypoint: 'D',
    approach_offset_z_mm: 100.0, home_waypoint: 'home',
    default_vel_scale: 0.3, default_acc_scale: 0.1,
    grip_width_mm: 37.5, release_width_mm: 55.0, grip_force_n: 40.0,
    overwrite: true}"
# grip_width_mm/release_width_mm/grip_force_n 0이면 template default(37.5/55/40 mm/N) 사용.

# 반대 방향 program (D를 B로)
ros2 service call /ur5/ext/save_program voice_robot_interfaces/srv/SaveProgram \
  "{name: 'V', source_waypoint: 'D', target_waypoint: 'B',
    approach_offset_z_mm: 100.0, home_waypoint: 'home',
    default_vel_scale: 0.3, default_acc_scale: 0.1,
    grip_width_mm: 37.5, release_width_mm: 55.0, grip_force_n: 40.0,
    overwrite: true}"

# 저장된 program 목록
ros2 service call /ur5/ext/list_programs voice_robot_interfaces/srv/ListPrograms "{}"

# 실행 — 기본 (program default 속도)
ros2 service call /ur5/ext/run_program voice_robot_interfaces/srv/RunProgram \
  "{program_name: 'Q', repeat_count: 1, vel_scale_override: 0.0, acc_scale_override: 0.0}"

# 10번 반복 (home 시작/종료 1회씩, pickplace loop 10회)
ros2 service call /ur5/ext/run_program voice_robot_interfaces/srv/RunProgram \
  "{program_name: 'Q', repeat_count: 10, vel_scale_override: 0.0, acc_scale_override: 0.0}"

# 시연용 슬로우 (실행 시점 override)
ros2 service call /ur5/ext/run_program voice_robot_interfaces/srv/RunProgram \
  "{program_name: 'Q', repeat_count: 1, vel_scale_override: 0.05, acc_scale_override: 0.05}"

# yaml 확인 (자동 생성 결과)
cat /workspace/omni_kit/src/robots/ur5/ur5_ext_control/config/programs/Q.yaml
```

### 7.1 source/target 좌표 override — vision picking 통합 (fix/vision_picking_service)

기존 program(Q.yaml)을 그대로 두고 source/target waypoint만 vision 좌표로
runtime override. yaml은 dirty해지지 않음. program의 `source_waypoint`,
`target_waypoint` 이름과 매칭되는 모든 step (PTP approach + LIN 본체 + LIN 상승)에서 yaml load를 skip하고 override pose를 사용. `frame_id` 비어있으면 sentinel(미사용). source 또는 target 한쪽만 override해도 됨.

예약 이름 `vision`을 program의 `source_waypoint`로 저장하면 caller가
`source_pose_override`를 직접 넣지 않아도 `ur5_ext_control`이 최신
`/vision/pick_pose`를 source override로 자동 사용한다. target은 자동 vision
override하지 않으므로 저장 waypoint 또는 명시 `target_pose_override`를 사용한다.

```bash
# Q.yaml이 source=vision, target=D이면 최신 /vision/pick_pose에서 집어 D로 이동.
ros2 service call /ur5/ext/run_program voice_robot_interfaces/srv/RunProgram \
  "{program_name: 'Q', repeat_count: 1,
    vel_scale_override: 0.0, acc_scale_override: 0.0}"

# Q.yaml은 source=B, target=D. B 위치만 vision 좌표로 교체.
ros2 service call /ur5/ext/run_program voice_robot_interfaces/srv/RunProgram \
  "{program_name: 'Q', repeat_count: 1,
    source_pose_override: {header: {frame_id: 'base_link'},
                           pose: {position: {x: 0.456, y: 0.009, z: 0.01},
                                  orientation: {x: 0.922, y: 0.388, z: 0.0, w: 0.0}}}}"

# source + target 둘 다 vision으로 (예: 매번 다른 pickup → 다른 placement)
ros2 service call /ur5/ext/run_program voice_robot_interfaces/srv/RunProgram \
  "{program_name: 'Q', repeat_count: 1,
    source_pose_override: {header: {frame_id: 'base_link'}, pose: {...}},
    target_pose_override: {header: {frame_id: 'base_link'}, pose: {...}}}"
```

주의:
- `program.source_waypoint` / `target_waypoint` 메타가 None인 사용자 정의 program이면
  override는 silent skip (crash 없음).
- `target_waypoint: vision`은 지원하지 않음. target은 저장 waypoint 이름을 두고,
  필요할 때만 `target_pose_override`로 명시 좌표를 넣는다.
- override는 항상 pose 경로 — saved_joints_deg 기반 joint PTP 우회 안 됨.
- approach_offset_z_mm 처리는 yaml 경로와 동일 (override pose에 z+offset 적용).

## 8. Gripper 직접 제어 (Phase 4 v2)

```bash
# 닫기 (target_diameter=30mm, 잡는 힘=40N → 28.6%로 변환)
ros2 service call /ur5/set_gripper voice_robot_interfaces/srv/SetGripper \
  "{action: 'close', width_mm: 30.0, force_n: 40.0}"

# 열기 (target_diameter=70mm)
ros2 service call /ur5/set_gripper voice_robot_interfaces/srv/SetGripper \
  "{action: 'open', width_mm: 70.0, force_n: 40.0}"

# 정지
ros2 service call /ur5/set_gripper voice_robot_interfaces/srv/SetGripper \
  "{action: 'stop', width_mm: 0.0, force_n: 0.0}"

# OnRobot 원시 토픽으로도 가능 (driver 직접)
ros2 topic pub --once /fg_command onrobot_msgs/msg/FGCommand \
  "{command: 1, target_diameter: 30.0, target_force: 28.6, grip_type: 0}"
```

## 9. 상태 모니터링

```bash
# Motion state (idle/freedrive/executing/running_program/cancelling/error)
ros2 topic echo /ur5/motion_state

# TCP 현재 위치 (frame_id="base", URScript 기준)
ros2 topic echo /tcp_pose_broadcaster/pose

# Gripper 상태 (50Hz, FGStatus)
ros2 topic echo /fg_status

# 그리퍼 width만 (현재 두께 — 물체 잡힌 후 측정)
ros2 topic echo /fg_status --field actual_width_with_offset

# 잡힘 여부만
ros2 topic echo /fg_status --field grip_detected

# 발행 주기 확인 (50Hz 기대)
ros2 topic hz /fg_status

# Robot program running (recover 진단용, latched QoS)
ros2 topic echo /io_and_status_controller/robot_program_running

# Safety mode (NORMAL=1, PROTECTIVE_STOP=3 등)
ros2 topic echo /io_and_status_controller/safety_mode
```

## 10. 일반 시연 흐름 예시

```bash
# 1) bringup 3개 터미널 (위 §2)

# 2) recover 한 번
ros2 service call /ur5/ext/recover std_srvs/srv/Trigger

# 3) freedrive로 home / B (집을 위치) / D (놓을 위치) 자세 만들고 capture
ros2 service call /ur5/ext/set_freedrive voice_robot_interfaces/srv/SetFreedrive "{enable: true}"
# (사람이 직접 자세 만듦)
ros2 service call /ur5/ext/save_waypoint voice_robot_interfaces/srv/SaveWaypoint "{name: 'home', overwrite: true}"
# (다른 자세)
ros2 service call /ur5/ext/save_waypoint voice_robot_interfaces/srv/SaveWaypoint "{name: 'B', overwrite: true}"
ros2 service call /ur5/ext/save_waypoint voice_robot_interfaces/srv/SaveWaypoint "{name: 'D', overwrite: true}"
ros2 service call /ur5/ext/set_freedrive voice_robot_interfaces/srv/SetFreedrive "{enable: false}"

# 4) program 저장
ros2 service call /ur5/ext/save_program voice_robot_interfaces/srv/SaveProgram \
  "{name: 'Q', source_waypoint: 'B', target_waypoint: 'D',
    approach_offset_z_mm: 100.0, home_waypoint: 'home',
    default_vel_scale: 0.3, default_acc_scale: 0.1,
    grip_width_mm: 37.5, release_width_mm: 55.0, grip_force_n: 40.0,
    overwrite: true}"
# grip_width_mm/release_width_mm/grip_force_n 0이면 template default(37.5/55/40 mm/N) 사용.

# 5) 실행
ros2 service call /ur5/ext/run_program voice_robot_interfaces/srv/RunProgram \
  "{program_name: 'Q', repeat_count: 1, vel_scale_override: 0.0, acc_scale_override: 0.0}"
```

## 트러블슈팅 — 자주 보는 문제

| 증상 | 원인 / 조치 |
|---|---|
| 다른 머신 노드가 보임 (RealSense 등) | ROS_DOMAIN_ID 충돌. `infra/robot/config/.bashrc`의 `ROS_DOMAIN_ID=3` 적용 + bringup 재시작. |
| RTDE Pipeline overflow | tcp_pose subscription QoS 부하. 우리 노드는 BEST_EFFORT+depth=1이지만 다른 노드 영향 가능. ROS_DOMAIN_ID 분리 확인. |
| `/freedrive_mode_controller/enable_freedrive_mode` incompatible QoS | 우리 publisher RELIABLE 적용됨. publisher가 BEST_EFFORT면 fix 필요. |
| robot 떨림 | acc_scale부터 낮추기 (0.3 → 0.1). vel은 무관. README의 "vel/acc 권장 프리셋" 참조. |
| `move_to_waypoint`가 다른 위치로 이동 | base ↔ base_link 변환 (Z축 180° 회전). Phase 4 PR2 fix 적용됨. |
| program runner LIN 끊김 ("둑둑둑") | 알려진 이슈 (project_known_issues.md). Pilz SequenceAction blend 검토 대기. |
| home으로 PTP 시 IK 실패 (NO_IK_SOLUTION) | UR 1자 자세 wrist singularity. home 다시 capture (saved_joints_deg yaml에 채워져 joint goal로 IK 우회). |
| run_program 도중 trajectory 자동 abort | reverse interface 깜빡임 (robot_program_running false→true 반복). robot 측 protective stop / safety event 의심. /io_and_status_controller/safety_mode echo로 PROTECTIVE_STOP(3) 깜빡 확인. 펜던트 Set Payload 정확도 + force/torque limits 점검. |
| gripper width=0 / 동작 안 함 | save_program 시 `grip_width_mm`/`release_width_mm` 명시 또는 0으로 두면 template default(30/70). |
| OnRobot SetGripper service unavailable | bringup 순서 확인 (driver → wrapper → ext_control). soft fallback 메시지(log + 0.5s sleep)만 뜨면 wrapper 미실행. |

## 관련 문서

- `omni_kit/src/robots/ur5/ur5_ext_control/README.md` — service 인터페이스 + vel/acc 프리셋 + 떨림 진단
- `omni_kit/src/external/OnRobot_ROS2/onrobot_ros2_ws/USAGE_GUIDE.md` — OnRobot driver
- `docs/ros2_communication_primitives.md` — Topic/Service/Action 비교
