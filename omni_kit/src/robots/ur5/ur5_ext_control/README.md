# ur5_ext_control

UR5 CB3을 **External Control URCap + MoveIt2 Pilz Industrial Motion Planner** 조합으로 제어하는 ROS2 패키지. base 또는 tool 좌표계 기준 카르테시안 좌표를 받아 PTP/LIN 모션을 수행하는 Action 서버 제공.

## 위치

```
omni_kit/src/robots/ur5/ur5_ext_control/
```

## 다른 UR5 트랙과의 관계

| 패키지 | 백엔드 | 궤적 생성 위치 |
|---|---|---|
| `ur5_rtde_control` | ur_rtde 라이브러리 (URScript push) | 로봇 컨트롤러 |
| `ur5_waypoint_controller` | MoveIt2 `compute_cartesian_path` | 호스트 (MoveIt) |
| **`ur5_ext_control`** (본 패키지) | **MoveIt2 Pilz (PTP/LIN) + External Control** | **호스트 (Pilz, deterministic)** |

같은 로봇에 대한 다른 제어 백엔드. **동시 실행 금지** (동일 RTDE + control program 자원 경합).

## 동기

- OMPL(RRT) 기반 plan의 비결정성("330° 돌아가는 경로", "바닥 뚫는 경로") 회피
- moveL/moveJ에 익숙한 사용 패턴을 ROS2 Action으로 동등하게 제공 (Pilz LIN ≈ moveL, PTP ≈ moveJ)
- 향후 4-로봇 (UR5/UR12e/TM30s/Dobot) + Vision/LLM 통합을 위한 MoveIt 레벨 추상화 검증

## 인터페이스

### Action: `/ur5/move_to_pose` (`voice_robot_interfaces/action/MoveToPose`)

```
# Goal
string reference_frame              # "base" | "tool" | "home"
geometry_msgs/Vector3 position_mm
geometry_msgs/Vector3 orientation_rpy_deg
string motion_type                  # "PTP" | "LIN"  (home에선 무시, 항상 PTP)
float64 vel_scale                   # 0.0~1.0 (0이면 기본값 0.1)
float64 acc_scale                   # 0.0~1.0 (0이면 기본값 0.1)
bool dry_run                        # true면 plan만
string home_name                    # reference_frame=="home"일 때 home 이름. 빈 문자열=default
---
# Result
bool success
string message
float64 planning_time_sec
float64 execution_time_sec
---
# Feedback
float32 progress                    # 0.0~1.0
string phase                        # "planning" | "executing"
```

**좌표계 분기**:
- `reference_frame == "base"`: target은 `base_link` 기준 절대 pose
- `reference_frame == "tool"`: target은 **현재 TCP(`tool0_controller`) 기준 상대 변위**. 현재 TCP를 TF로 조회 후 합성
- `reference_frame == "home"`: 사전 정의 joint config로 PTP. position/orientation/motion_type 무시. `home_name`으로 named home 선택 (빈 문자열은 default)

**단위**: position은 **mm**, orientation은 **deg** (프로젝트 단위 정책. `JogPose.srv` 패턴).

### Service: `/ur5/ext/emergency_stop` (`voice_robot_interfaces/srv/EmergencyStop`)

음성/외부 시스템에서 호출하는 정지 entry point. 이름이 `/ur5/ext/`로 namespaced된 이유는 `ur5_arm_driver`가 같은 이름의 service를 노출하므로 충돌 회피.

```
bool graceful           # 본 패키지에선 무관 — 둘 다 dashboard stop 호출 (아래 설명)
string source           # 호출 출처 로그용 (예: "voice", "ui", "manual")
---
bool acknowledged       # 항상 true (cancel 가능한 goal 없어도 service는 받음)
```

**정지 메커니즘 (3 채널 동시 호출)**:

1. **`urscript_interface` 토픽으로 `stopj(decel)` 직접 push** — 가장 빠른 채널 (~ms). robot 펌웨어가 받아 감속.
2. **MoveGroup goal cancel** — best-effort. ROS2 Humble + Pilz 조합에서 `cancel_goal_async`가 timing race로 응답 7초+ 지연되는 케이스 빈번 (실측 `return_code=GOAL_TERMINATED`). 그래서 cancel 단독으론 정지 보장 못 함.
3. **Dashboard `stop`** — fallback. urscript stopj가 robot 정지시키면서 program이 자동 종료되니 사실상 보조용.

**graceful 시멘틱 + 실제 정지 시간**:

| graceful | deceleration | 빠른 모션(~1.5 rad/s) 시 정지 | 사용 시나리오 |
|---|---|---|---|
| `true` | `stopj(2.0)` rad/s² | ~0.5~1.5초 | 일반 정지, 충격 최소화 |
| `false` | `stopj(8.0)` rad/s² | ~0.2~0.5초 | 급정지, 안전 우선 |

**Latency 측정 (실로봇 192.168.1.11, vel_scale=0.1, graceful=false, n=10)**:

| 구간 | mean | min~max | std |
|---|---|---|---|
| service_rtt_ms (ROS2 layer round-trip) | **10.46 ms** | 10.31 ~ 10.66 | 0.13 ms |
| stop_time_ms (estop 호출 → robot 정지) | 167 ms | 53 ~ 382 | 95 ms |

**해석**: ROS2 layer는 매우 일정 (±0.4 ms). stop_time 변동은 motion phase(pre_vel)에 비례 — peak vel(cruise)에서 잡히면 ~250-380ms, accel 초기/decel 마무리에서 잡히면 ~50-150ms. 가끔 trajectory buffer race로 같은 vel대에서도 +100ms outlier 발생. ROS2 layer 추가 최적화의 ROI 낮음 — 줄이려면 `stop_decel_hard` 값 ↑ (8 → 16) 또는 `vel_scale` 보수적 운영. 측정 스크립트: `test/measure_estop_latency.py`.

**데모 음성 정지가 빨라야 하면 `graceful=false`** 권장. 같은 robot 속도라도 deceleration이 4배 차이라 정지 시간도 비례. 또 robot이 빨리 움직이는 중이면 정지 자체가 더 오래 걸림 — 이건 물리 한계.

deceleration 값은 `ext_control_params.yaml`의 `stop_decel_graceful` / `stop_decel_hard`로 조정.

`ur5_arm_driver`(ur_rtde 백엔드)와 graceful 시멘틱 일관성 회복 — 같은 인자로 같은 의미.

**정지 후**: program이 kill되어 펜던트 ▶ 누름 또는 `/ur5/ext/recover` 호출이 필요. recover가 자동화함.

### Service: `/ur5/ext/recover` (`std_srvs/srv/Trigger`)

estop / protective stop 후, 또는 bringup 직후 system 시작에도 사용. **펜던트 ▶ 동등 효과를 deterministic하게 재현**:

1. **상태 진단** (`before-unlock`) — robot_mode + program_state + safety_mode + scaled_joint_trajectory_controller 상태를 한 줄 INFO 로그.
2. `unlock_protective_stop` — PROTECTIVE_STOP 상태 해제 (정상 상태면 idempotent OK 응답).
3. (옵션) `dashboard stop` — `recover_force_stop_before_play=true`일 때만. idempotent play 회피용. default off.
4. **상태 진단** (`before-play`).
5. `dashboard play` — External Control program 시작 (펜던트 ▶ 동등). 이미 PLAYING이면 fail 응답이지만 무시.
6. **`/io_and_status_controller/robot_program_running` 토픽 false→true 전이 polling** — `ur_robot_driver`의 `controller_stopper`가 이 전이에서 `scaled_joint_trajectory_controller`를 STRICT activate하므로, 전이 관찰 = controller 활성 보장. timeout `recover_program_running_timeout_sec` (default 5초) 안에 못 보면 fail 응답.
7. (옵션) `switch_controller` — `recover_use_explicit_switch_controller=true`일 때 fallback. controller_stopper와 race 회피 위해 default off.
8. **상태 진단** (`after-wait`) — recover 응답 직전 최종 상태 확인.

```
---
bool success           # unlock 성공 + program_running=true 전이 관찰이면 true
string message         # 짧은 ASCII summary (예: "OK unlock=1 play=1 rpr=1 fstop=1 switch=1")
                       # 자세한 dashboard 응답 등은 노드 INFO/WARN 로그에만.
```

**Step B (Phase 3) 핵심 fix**: 이전 1.5초 sleep 휴리스틱 → robot_program_running 토픽 전이 관찰로 교체. recover 응답 후 즉시 motion 명령을 보내도 `CONTROL_FAILED -4` race 없음.

**부수 효과 — 펜던트 ▶ 자동화**: bringup 후 ROS PC에서 곧바로 `/ur5/ext/recover` 호출하면 펜던트 ▶ 누르지 않고도 system 시작 가능 (External Control URCap이 load되어 있어야 함). 음성 "복귀!" → recover service → 펜던트 안 만져도 다음 motion 가능.

**recover 처리 시간**: ~2.5초 (대부분 robot이 program 받고 RTDE 재연결하는 ~1.8초 — robot 펌웨어 latency라 줄일 수 없음). 응답 시점엔 controller가 active 보장됨.

**timeout 케이스**: `success=False message="FAIL rpr_timeout: ... Press pendant Play button."` 응답이 나오면 펜던트 측 program이 load 안 됐거나 brake release 안 됐을 가능성. 펜던트 ▶ 수동 누르고 재시도.

### Topic: `/ur5/motion_state` (`std_msgs/String`, publisher)

UI/모니터링용 모션 상태. 값:
- `idle`: 대기
- `planning`: plan 중
- `executing`: trajectory 실행 중
- `cancelling`: cancel 진행 중
- `error`: protective stop 또는 비정상 종료. recover 호출로 idle 복귀
- `freedrive`: freedrive 모드 (사람 손으로 robot 이동 가능)
- `running_program`: program 실행 중

### Service: `/ur5/ext/set_freedrive` (`voice_robot_interfaces/srv/SetFreedrive`)

Freedrive 모드 toggle. 진입하면 사람이 손으로 robot을 직접 움직일 수 있고, `/tcp_pose_broadcaster/pose`는 freedrive 중에도 정상 publish되어 현재 자세를 추적할 수 있다.

```
bool enable     # true=진입, false=종료
---
bool success
```

| 인자 | 의미 |
|---|---|
| `enable=true` | `motion_state==idle`일 때만 진입. switch_controller로 freedrive_mode_controller activate + scaled_joint_trajectory_controller deactivate, 그 후 enable_freedrive_mode 토픽을 5Hz로 주기 publish (controller inactive_timeout 1초 대비 안전 마진). |
| `enable=false` | publish 중단 + Bool(false) 1회 publish + reverse switch_controller. motion controller active 복귀 polling (max 2초). |

emergency_stop / PROTECTIVE_STOP 발생 시 자동 force_exit (publish timer만 중단, switch는 recover에 위임).

### Service: `/ur5/ext/save_waypoint` (`voice_robot_interfaces/srv/SaveWaypoint`)

현재 TCP pose를 yaml 파일로 저장. base frame은 `base_link` (ROS-Industrial 표준) 기준으로 통일됨 — `/tcp_pose_broadcaster/pose`는 frame_id="base"(URScript 기준)이지만 내부적으로 base_link로 변환 후 저장.

```
string name           # 영숫자/_- 만, 1~64자
bool overwrite        # 같은 이름 있을 때 덮어쓸지
---
bool success
geometry_msgs/Pose saved_pose
```

저장 위치: `config/waypoints/<name>.yaml` (RPY deg + position mm 형식, 사람이 직접 편집 가능).

### Service: `/ur5/ext/list_waypoints` (`voice_robot_interfaces/srv/ListWaypoints`)

저장된 waypoint name 목록 (사전순).

```
---
string[] names
```

### Service: `/ur5/ext/move_to_waypoint` (`voice_robot_interfaces/srv/MoveToWaypoint`)

저장된 waypoint로 PTP 이동. workspace box 검증 포함.

```
string waypoint_name
float64 vel_scale     # 0이면 노드 default(0.3) 사용
float64 acc_scale     # 0이면 노드 default(0.3) 사용
---
bool success
string message
```

예약 waypoint `vision`은 저장된 YAML 대신 최신 `/vision/pick_pose`
(`geometry_msgs/PoseStamped`)를 사용한다. `move_to_waypoint`에서는 position에
base z+ approach offset을 더해 블록 위 approach 자세까지만 PTP 이동한다.
program의 `source_waypoint`가 `vision`이면 실행 시점에 최신 pick pose를 source로
override하고, target waypoint는 YAML 그대로 사용한다.

```bash
ros2 service call /ur5/ext/move_to_waypoint voice_robot_interfaces/srv/MoveToWaypoint \
  "{waypoint_name: 'vision', vel_scale: 0.3, acc_scale: 0.1}"
```

관련 파라미터:

| 파라미터 | 기본값 | 설명 |
|---|---:|---|
| `vision_pick_pose_topic` | `/vision/pick_pose` | vision 후보 pose 토픽 |
| `vision_virtual_waypoint_name` | `vision` | 예약 waypoint 이름 |
| `vision_approach_offset_z_mm` | `100.0` | pick pose 위로 더할 base z+ offset |
| `vision_pose_max_age_sec` | `5.0` | 최신 후보로 인정할 최대 수신 age |

### Service: `/ur5/ext/save_program` (`voice_robot_interfaces/srv/SaveProgram`)

**pickplace 패턴 program 자동 생성** + yaml 저장. 사람이 yaml을 직접 작성할 필요 없이, source/target waypoint 이름과 옵션만 주면 표준 흐름이 자동 만들어진다.

```
string name                       # program 이름
string source_waypoint            # 집을 위치 (예: "B")
string target_waypoint            # 놓을 위치 (예: "D")
float64 approach_offset_z_mm      # 접근/상승 offset. 0이면 default 100.0mm. base_link 기준 z+
string home_waypoint              # 시작/종료 home pose. 빈 문자열이면 "home"
float64 default_vel_scale         # program 단위 default 속도. 0이면 노드 default(0.3)
float64 default_acc_scale         # program 단위 default 가속. 0이면 노드 default(0.3)
# Gripper 파라미터 — 0이면 template default 사용
float64 grip_width_mm             # close 시 target_diameter (work piece 두께). default 37.5
float64 release_width_mm          # open 시 target_diameter (풀어준 후 빠지는 폭). default 55.0
float64 grip_force_n              # 잡는 힘 (Newton). default 40.0
bool overwrite                    # 같은 이름 program 있을 때 덮어쓸지
---
bool success
string message
```

자동 생성되는 흐름 (11 step):

```
setup    : PTP to home
loop × N : 1. PTP to source approach (source 위 z+offset)
           2. action gripper_open    ← pre-pickup reset (release_width)
                                       초기 gripper 상태 무관 LIN 하강 안전 보장
           3. LIN to source (하강)
           4. action gripper_close   ← grip_width
           5. LIN to source approach (상승)
           6. PTP to target approach (target 위 z+offset)
           7. LIN to target (하강)
           8. action gripper_open    ← release_width
           9. LIN to target approach (상승)
teardown : PTP to home
```

#### Joint PTP 우선 분기 (IK 우회)

`save_waypoint` 호출 시 `/joint_states` latest joint config를 같이 yaml에 저장.
실행 시 ProgramRunner가:

- step.motion=PTP + saved_joints_deg 6개 + approach_offset 없음 → **`plan_and_execute_joint`** (IK 우회. singularity 자세도 안전 도달).
- step.motion=LIN, 또는 saved_joints 없음, 또는 approach offset 있음 → 기존 pose PTP/LIN (IK 필요).

UR home 1자 자세 같은 wrist singularity도 freedrive로 capture했으면 joint goal로 그대로 도달 가능. yaml에 saved_joints_deg가 비어있어도 (legacy / 사용자 직접 작성) pose PTP fallback.

`save_program(name="V", source="D", target="B")`처럼 source/target만 바꾸면 반대 방향 program 자동 생성.

### Service: `/ur5/ext/list_programs` (`voice_robot_interfaces/srv/ListPrograms`)

저장된 program name 목록.

```
---
string[] names
```

### Service: `/ur5/ext/run_program` (`voice_robot_interfaces/srv/RunProgram`)

저장된 program 실행. **home 복귀는 시작과 끝에만 1회씩**, 중간 pickplace는 `repeat_count`만큼 반복.

```
string program_name
uint32 repeat_count               # 0/1이면 1회. N이면 loop만 N회 (home은 여전히 시작/끝 1회씩)
float64 vel_scale_override        # 0이면 program default 사용. >0이면 그 값으로 override
float64 acc_scale_override        # 0이면 program default 사용. >0이면 그 값으로 override
---
bool success
string message
uint32 steps_executed
```

예: `repeat_count=10` → setup(home 1회) + loop(8 step × 10) + teardown(home 1회) = 82 step (그 중 PilzClient 호출은 62회, action placeholder 20회).

#### vel_scale / acc_scale 우선순위

`vel_scale`(과 `acc_scale`)는 **0.0~1.0 scaling factor** — robot URDF의 joint velocity/acceleration limits에 곱해지는 비율. 절대 mm/s 단위 아님. (절대 속도 변경은 `pilz_cartesian_limits.yaml`의 `max_trans_vel` 수정으로, 별도 트랙)

```
1순위: step.vel_scale (template 자동 생성에는 명시 안 됨)
2순위: run_program의 vel_scale_override (>0일 때)
3순위: program 저장 시 default_vel_scale (>0일 때)
4순위: 노드 default (0.3)
```

#### vel/acc 권장 프리셋 (LLM/자동화 의사결정 참고)

> **부드러운 움직임은 중대 사항** — 정밀 pickplace 신뢰성에 직결. 자동화 시스템(LLM, 상위 plan layer)이 이 표를 보고 vel/acc를 결정해야 한다.

| 시나리오 | vel | acc | 비고 |
|---|---|---|---|
| **무거운 payload + 정밀 pickplace** (OnRobot gripper + 작은 부품) | 0.3 | 0.1 | acc 낮춰 가속 충격 ↓. 떨림 거의 없음. **첫 시도 default**. |
| **일반 pickplace** (가벼운 부품, 표준 작업 거리) | 0.3 | 0.2 | 노드 default(0.3/0.3)보다 acc 약간 보수적. |
| **빠른 작업** (가벼운 payload, 긴 segment) | 0.5 | 0.3 | OnRobot에서는 떨릴 수 있음. payload 가벼울 때만. |
| **시연/디버그 슬로우** | — | — | `run_program`에 `vel_scale_override=0.05, acc_scale_override=0.05` (program 다시 저장 안 해도 됨). |
| **미세 조정 LIN** (precise insertion) | 0.05 | 0.05 | step별 명시 — `vel_scale=0.05`로 yaml 직접 편집. |

활용 예:
```python
# (1) OnRobot + 작은 부품 — 정밀, 떨림 X
save_program(name="Q", source="B", target="D",
             approach_offset_z_mm=100.0,
             default_vel_scale=0.3, default_acc_scale=0.1)

# (2) 가벼운 payload, 빠르게
save_program(name="Q_fast", source="B", target="D",
             default_vel_scale=0.5, default_acc_scale=0.3)

# (3) 같은 program "Q"를 시연용 슬로우 실행 (한 번만)
run_program(program_name="Q", repeat_count=1,
            vel_scale_override=0.05, acc_scale_override=0.05)

# (4) program default대로 실행 (override=0)
run_program(program_name="Q", repeat_count=10)
```

#### 떨림 발생 시 — 진단 순서

1. **`acc_scale`부터 낮추기 (0.3 → 0.1)** — 가장 효과적. `vel`은 0.3 유지해도 cruise는 그대로 빠름.
2. **펜던트 "Set Payload" 또는 `/io_and_status_controller/set_payload` (ur_msgs/SetPayload)** 정확히 박기. gripper + 들고 있는 물체의 무게(kg) + COG(m). controller가 payload 모르면 trajectory 추종 부정확 → 진동.
3. **approach offset 늘리기 (50mm → 100mm)** — cruise phase 형성 시간 확보 (0→max→0 사이클이 짧을수록 떨림).
4. **`vel_scale` 자체는 떨림과 무관** — 부드러우면서 빠르게 가능.

원인 메커니즘:
- Pilz는 **trapezoid 속도 프로파일** (가속 직선 → cruise 평평 → 감속 직선). 가속도 그래프는 step 함수, jerk = ∞ → 가속 시작/끝에 모터 충격.
- 짧은 segment에서는 cruise 못 도달 → "0 → max acc → 0 → max acc → 0" 반복.
- OnRobot 178.9mm 모멘트 암 + payload 무게 → 진동 amplified.
- 더 부드러운 S-curve(jerk-limited) 프로파일은 ros2_control level 설정. 별도 트랙.

#### 절대 단위 vs scaling factor

`vel_scale=0.5`는 "TCP 50mm/s"가 **아니라** "joint max angular velocity의 50%". 절대값은:
- **PTP**: joint angular limits에 곱한 값 (rad/s)
- **LIN**: 위 + `pilz_cartesian_limits.yaml`의 `max_trans_vel`(m/s) / `max_trans_acc`(m/s²) 두 한계 중 빡빡한 쪽

특정 cartesian 속도 (예: "TCP 100mm/s") 강제하려면 `pilz_cartesian_limits.yaml` 직접 수정. 환경 정책이라 별도 트랙.

활용 패턴:
- 한 program을 항상 같은 속도로 → `save_program`에 `default_vel_scale` 박기
- 같은 program을 시연용으로 슬로우 → `run_program`에 `vel_scale_override: 0.05`
- 특정 step만 빨리 → ProgramData yaml 직접 편집 (template은 step에 vel 안 박음)

### Action step의 SetGripper wire (Phase 4 v2 partial)

program의 `action: gripper_open / gripper_close` step은 `voice_robot_interfaces/srv/SetGripper`를 호출해 실제 gripper를 제어한다 (이전 placeholder log+sleep에서 변경).

```
program yaml의 action step → SetGripper.srv 호출
  step.action='gripper_close' → req.action='close'
  step.action='gripper_open'  → req.action='open'
  step.width_mm, step.force_n → req.width_mm, req.force_n (없으면 0.0)
```

#### Soft fallback — service 미존재 시

OnRobot 등 SetGripper.srv를 노출하는 driver가 안 띄워진 환경에서도 program runner를 검증할 수 있도록:

- `service_is_ready()=False`이면 → warning log + `0.5s sleep` 후 success 반환 (program 계속 진행)
- 즉 **OnRobot driver 띄우면 자동 wire**, 안 띄우면 placeholder처럼 동작

config (`ext_control_params.yaml`):
```yaml
gripper_service_path: "/ur5/set_gripper"   # OnRobot driver의 service path로 override 가능
gripper_call_timeout_sec: 8.0              # 호출 timeout. 응답 없으면 step_failed.
                                            # OnRobot 2FG7 GRIP 명령은 1~3초 정상 소요라 8.0 권장.
```

응답 처리:
- `success=True` → 계속 진행
- `success=False` → step_failed (program abort, 후속 step skip). `message`로 진단 (예: "grip slipped")
- timeout → `gripper_timeout(8.0s)` → step_failed

### 사용 시나리오

```
1. set_freedrive(true)  →  손으로 home/B/D 자세 만들고 각각 save_waypoint
2. set_freedrive(false)
3. save_program(name="Q", source="B", target="D", default_vel_scale=0.5)
4. run_program("Q", repeat_count=10, vel_scale_override=0)  ← 0.5 × 10회
   또는 run_program("Q", repeat_count=1, vel_scale_override=0.05)  ← 시연 슬로우
```

## 의존성

- `ur_robot_driver` (External Control 모드)
- `ur_moveit_config` (URDF/SRDF/kinematics 베이스)
- `pilz_industrial_motion_planner`
- `voice_robot_interfaces`

## 사용

### 0. URsim 도커 기동 (시뮬레이션 모드)

별도 터미널:

```bash
ros2 run ur_client_library start_ursim.sh -m ur5 -v 3.14.3
# VNC 접속: http://192.168.56.101:6080/vnc.html
```

VNC 안에서:
1. 로봇 켜고 Brake release
2. **Program** → **URCaps** → **External Control**: Host IP를 ROS PC IP로 설정
3. 프로그램 **Play**

> 실로봇 PolyScope 3.15.8도 동일 절차 (IP만 192.168.1.11 등으로).

### 1. Bringup

```bash
# 시뮬레이션
ros2 launch ur5_ext_control sim.launch.py

# 실로봇
ros2 launch ur5_ext_control bringup.launch.py robot_ip:=192.168.1.11
```

이 launch는 다음을 띄운다:
- `ur_robot_driver` (External Control 모드)
- MoveIt2 `move_group` (OMPL + **Pilz** 두 파이프라인)
- RViz Motion Planning 패널
- `ext_control_node` (Action server)

### 2. Action 호출 (CLI)

```bash
# Dry-run (계획만)
ros2 action send_goal /ur5/move_to_pose voice_robot_interfaces/action/MoveToPose \
  '{reference_frame: "base",
    position_mm: {x: 400.0, y: 0.0, z: 300.0},
    orientation_rpy_deg: {x: 180.0, y: 0.0, z: 0.0},
    motion_type: "PTP",
    vel_scale: 0.1, acc_scale: 0.1,
    dry_run: true}' --feedback

# Tool frame: 현재 TCP에서 +Z 5cm 직선 이동
ros2 action send_goal /ur5/move_to_pose voice_robot_interfaces/action/MoveToPose \
  '{reference_frame: "tool",
    position_mm: {x: 0.0, y: 0.0, z: 50.0},
    orientation_rpy_deg: {x: 0.0, y: 0.0, z: 0.0},
    motion_type: "LIN",
    vel_scale: 0.1, acc_scale: 0.1,
    dry_run: false}' --feedback
```

### 3. 통합 테스트 (시나리오 일괄)

```bash
python3 src/robots/ur5/ur5_ext_control/test/test_ext_control_cli.py --scenario all
```

### 4. Home 복귀

```bash
ros2 action send_goal /ur5/move_to_pose voice_robot_interfaces/action/MoveToPose \
  '{reference_frame: "home", home_name: "",
    position_mm: {x: 0.0, y: 0.0, z: 0.0},
    orientation_rpy_deg: {x: 0.0, y: 0.0, z: 0.0},
    motion_type: "PTP", vel_scale: 0.1, acc_scale: 0.1, dry_run: false}'
```

`home_joints_deg` 파라미터 (기본 `[-90, -90, 90, -90, -90, 0]`)로 PTP. position/orientation/motion_type 모두 무시.

### 5. 정지 + 복구

```bash
# 정지 (graceful=true 부드러운 감속, false 급정지)
ros2 service call /ur5/ext/emergency_stop voice_robot_interfaces/srv/EmergencyStop \
  "{graceful: false, source: 'manual'}"

# 복구 (estop 또는 protective stop 후 다음 명령 받기 위해 필수)
# unlock_protective_stop + dashboard play + robot_program_running false→true 전이 wait
# 응답 시점에 controller가 active 보장. 즉시 다음 motion 가능.
ros2 service call /ur5/ext/recover std_srvs/srv/Trigger
```

**정지 → 복구 → 즉시 다음 명령** 흐름이 표준. recover 응답이 success=True이면 곧바로 motion action 보내도 OK (Phase 3에서 robot_program_running 토픽 기반 deterministic wait로 race 제거).

**보너스 — bringup 후 펜던트 ▶ 안 누르고 시작하기**: External Control URCap이 펜던트 측에 load되어 있고 brake release만 되어 있으면, ROS PC에서 곧바로 `/ur5/ext/recover`를 호출해 program 시작 가능. 펜던트 수동 ▶ 누름 단계가 자동화됨.

### 6. 모션 상태 모니터링

```bash
ros2 topic echo /ur5/motion_state
# idle / planning / executing / cancelling / error
```

## 안전 레이어

`ext_control_params.yaml`로 조정:
- **Workspace box**: target pose가 박스 밖이면 plan 시도 전에 거부 (기본 x∈[-0.7, 0.7], y∈[-0.7, 0.7], **z∈[0.18, 1.2] m**). z_min=0.18은 OnRobot 부착물(~140mm) 안전 마진. 부착물 없거나 다를 시 yaml 조정.
- **Joint delta sanity** (현재 dry_run 한정): trajectory의 어떤 관절도 누적 이동 180° 초과 시 거부 (wraparound 차단)
- **Joint position limits 좁힘**: `config/joint_limits_tight.yaml`에서 ±π로 제한

> **알려진 한계**: 비-dry_run 경로에선 plan과 execute가 한 MoveGroup 호출에 묶여 있어 plan 후 validate 후 execute 분리가 안 됨. 향후 plan만 별도 실행 → trajectory 검증 → ExecuteTrajectory 액션으로 분리 예정.

## 안전 정지 4단계 (Force control과 별개)

```
[1] Hardware E-Stop          펜던트 빨간 버튼. 전원 차단. 수동 reset.
[2] Protective Stop          UR 펌웨어 자동 (joint 토크 threshold).
                             → /io_and_status_controller/safety_mode 토픽
                             → ur5_ext_control이 자동 감지해서 진행 액션 cancel
                             → /ur5/ext/recover로 복구
[3] Action / Service Cancel  ROS 측. /ur5/ext/emergency_stop 또는 action cancel.
                             graceful=true면 JTC 자연 감속, false면 program kill.
[4] Voice / 외부 트리거       voice 팀이 "정지!" 인식 → /ur5/ext/emergency_stop 호출
```

각 단계 독립적으로 동작. force control(적극적 힘 제어)은 본 패키지 범위 밖이지만,
**collision detection (충돌 감지 → 자동 정지)은 [2]에 의해 항상 동작**.

## 알려진 함정

0. **`base_link` (ROS) vs `base` (URScript) 좌표계 차이 — Z축 180° 회전**:
   ur_description의 URDF는 `base_link` (ROS-Industrial 표준)와 `base` (URScript base feature) 두 frame을 만들고, 둘은 **Z축 기준 π 회전 차이**가 있다. 본 패키지는 `base_link` 기준으로 좌표를 받으므로 펜던트의 Feature=Base 표시값과 X·Y 부호가 반전된다. 예:
   ```
   action goal: position_mm=(400, 0, 300), rpy_deg=(180, 0, 0)   ← base_link 기준
   펜던트 표시: TCP X=-400, Y=0, Z=300, RX=0, RY=3.142, RZ=0    ← base 기준 (axis-angle)
   ```
   이건 정상 동작이며 실제 로봇은 의도한 자세에 도달한다. ROS-Industrial 표준을 유지하는 이유는 Vision/MoveIt collision/RViz/멀티 로봇 통합 모두 같은 frame 가정을 쓰기 때문. 펜던트 표시값으로 직접 좌표를 입력하고 싶다면 `base_frame: "base"`로 변경 (단, ROS 도구 호환성 잃음).

1. **펜던트 Move jog가 control program을 죽임**: External Control 프로그램이 Play 상태일 때 펜던트에서 jog를 누르면 program이 멈추고 다음 ROS 명령에서 timeout이 난다. 복구는 펜던트에서 다시 Play.
2. **OnRobot URCap TCP offset 동기화**: 펜던트에 설정된 TCP는 `/tcp_pose_broadcaster/pose` topic 및 `tool0_controller` TF에 자동 반영. 본 패키지는 MoveIt에 보내는 link가 `tool0` (URDF nominal flange)이므로, 펜던트 TCP≠0이면 `tool0`과 실제 TCP 사이에 갭. **`tcp_offset_xyz_mm` 파라미터로 펜던트 값과 동기화**하면 ROS 명령 좌표가 곧바로 TCP target으로 해석됨 (frame_resolver가 내부에서 tool0 target으로 변환):
   - 펜던트 → TCP Configuration에 z offset 입력 (예: 178.9mm)
   - yaml의 `tcp_offset_xyz_mm: [0.0, 0.0, 178.9]` 동일 값 입력
   - **OnRobot URCap의 "overwrite TCP" 토글은 OFF**: 켜져 있으면 program 실행마다 OnRobot 부착물 nominal offset(예: 138.6)으로 자동 reset되어 펜던트 manual 설정이 override됨. URCap 부착물 메뉴에서 끄기.
   - 검증: ROS 명령 좌표와 `/tcp_pose_broadcaster/pose` (frame=base, base_link 부호 반전 후) + 폴리스코프 base 기준 표시값이 일치해야 함.
   - **오차 예상**: 측정/기계적 한계로 그리퍼 끝 좌/우/구체 위치별 ~±1mm 오차 발생 가능. 정밀 작업이 필요하면 추가 calibration 필요.
3. **URsim 3.14.3 vs PolyScope 3.15.8**: 작은 버전 차이 (시뮬과 실기). 대부분 호환되나 RTDE recipe 변경 가능성. 빌드 후 `scripts/setup/post_vcs_import.sh`로 OnRobot URCap 충돌 패치 적용 (CONTRIBUTING.md §6).
4. **Pilz LIN과 IK 한계**: 시작·끝 자세가 IK singularity 근처거나 wrist flip이 필요한 경우 Pilz LIN은 PLANNING_FAILED를 반환. PTP를 시도하거나 중간 waypoint 추가.
5. **`controller_stopper`는 robot_program_running 전이만 본다**: ur_robot_driver의 `controller_stopper`는 `/io_and_status_controller/robot_program_running` (std_msgs/Bool, **latched QoS**) 토픽의 false→true **전이**에서만 `scaled_joint_trajectory_controller`를 STRICT activate한다. 이미 true인 상태에서 dashboard `play` 호출은 idempotent라 noop이고 controller activation도 trigger 안 됨. recover에선 estop으로 reverse_interface가 drop된 상태에서 호출되므로 자연스레 false→true 전이가 발생. 만약 안 발생하면 (펜던트가 program unload 등) `recover_force_stop_before_play=true`로 dashboard stop을 강제 호출해 false→true 전이를 인위적으로 만들 수 있음 (default off).
6. **subscriber QoS 미스매치는 침묵 실패**: gpio_controller가 publish하는 robot_program_running은 latched QoS (TRANSIENT_LOCAL + RELIABLE). subscriber가 default(VOLATILE)이면 subscribe는 되지만 latched 첫 값은 못 받아 노드 시작 직후 `_rpr_value=None` 상태가 길어짐. 본 노드는 latched QoS로 sub 구성 — 노드 시작 직후 `robot_program_running: None -> True` 로그가 즉시 떠야 정상.
7. **Action server `failed to send response (timeout)` race (ROS2 humble + FastDDS 알려진 issue)**: action server의 `send_goal_response` / `send_result_response`가 가끔 RMW 레벨에서 timeout. 노드 로그에 다음과 같은 RuntimeWarning 출력:
   ```
   /opt/ros/humble/.../rclpy/action/server.py:313: RuntimeWarning:
     failed to send response (timeout): client will not receive response
   ```
   이때 server는 motion을 정상 처리하지만 client는 응답 못 받아 block. `ros2 action send_goal` CLI는 Ctrl+C 외 종료 방법 없음. **회피책**: client는 별도 노드(예: `scenario_runner`)에서 호출하고 자체 timeout + retry 로직 추가. ros2 action CLI는 디버그 용도로만. server 측 mitigation은 `MultiThreadedExecutor(num_threads=8)`로 thread pool 여유 확보 (이미 적용) — 근본 fix는 아니지만 race window 좁혀짐.

## 파라미터 (`config/ext_control_params.yaml`)

| 키 | 기본값 | 설명 |
|---|---|---|
| `move_group_name` | `ur_manipulator` | SRDF 그룹 이름 |
| `base_frame` | `base_link` | 기준 frame |
| `planning_link` | `tool0` | MoveIt에 보내는 link |
| `tcp_frame` | `tool0_controller` | tool 좌표계 모션 시 TF lookup 대상 |
| `default_vel_scale` | 0.1 | vel_scale 미지정 시 기본 |
| `default_acc_scale` | 0.1 | acc_scale 미지정 시 기본 |
| `max_joint_delta_rad` | 3.14159 | 단일 관절 누적 이동 한계 (180°) |
| `workspace_x/y_min/max` | ±0.7m | 워크스페이스 박스 X/Y |
| `workspace_z_min/max` | 0.18 ~ 1.2m | 워크스페이스 박스 Z. z_min=0.18은 OnRobot 부착물 안전 마진 |
| `pilz_pipeline_id` | `pilz` | move_group의 pipeline 이름 |
| `position_tolerance_m` | 0.001 | Pilz position constraint 반경 |
| `orientation_tolerance_rad` | 0.0175 | Pilz orientation constraint 허용오차 (~1°) |
| `tcp_offset_xyz_mm` | [0, 0, 178.9] | tool0 → TCP offset (펜던트 TCP Configuration과 일치 필수). [0,0,0]이면 이전 tool0 기준 동작 |
| `robot_program_running_topic` | `/io_and_status_controller/robot_program_running` | controller_stopper trigger 신호 (latched QoS) |
| `recover_program_running_timeout_sec` | 5.0 | recover의 false→true 전이 wait deadline |
| `recover_force_stop_before_play` | false | true이면 play 직전 dashboard stop으로 false 강제 (idempotent play 회피) |
| `recover_use_explicit_switch_controller` | false | controller_stopper 자동 활성 실패 시 fallback (race 회피로 default off) |
| `recover_post_wait_sec` | 0.0 | legacy fallback wait. Step B 적용 후 무의미 |
| `motion_controller_name` | `scaled_joint_trajectory_controller` | recover 진단에서 상태 추적할 controller |
| `diagnostic_call_timeout_sec` | 1.0 | recover 진단 service 호출 timeout |

## ur5_arm_driver와의 관계 (장기 로드맵)

| 측면 | `ur5_arm_driver` | **`ur5_ext_control`** (본 패키지) |
|---|---|---|
| 백엔드 | ur_rtde 직접 (URScript push) | MoveIt2 + Pilz (External Control) |
| 궤적 생성 위치 | UR 컨트롤러 | 호스트 PC (Pilz) |
| MoveIt 통합 | ❌ | ✅ |
| Force mode / freedrive | ✅ | ❌ (계획 없음) |
| 멀티로봇 통합 | 어려움 | 쉬움 (ROS-Industrial 표준) |

**장기 방향**: `ur5_ext_control`이 일반 모션의 표준이 되고, `ur5_arm_driver`는 점진적으로 대체. 단 force_mode / freedrive 같은 vendor escape hatch는 `ur5_arm_driver`에 남길 가능성.

**동시 실행**: 현재 service path가 분리되어 있어 (arm_driver=`/ur5/emergency_stop`, ext_control=`/ur5/ext/emergency_stop`) 충돌은 없지만, **같은 robot에 두 백엔드가 동시에 control 명령을 보내는 건 금지** (External Control URCap 자원 경합).

## 향후 확장

- `plan` / `execute` 분리해서 trajectory validate 후 execute (현재 dry_run 한정 한계 해소)
- TCP offset 자동 처리 (`tool0` ↔ `tool0_controller` 갭. OnRobot 부착물 등)
- Named home poses 다중 지원 (`home_pick`, `home_place` 등 yaml에 정의)
- `MoveToWaypoint`/`JogPose` 표준 srv도 노출해서 `scenario_runner` 호환
- UR12e/UR16e 등 다른 UR 모델 지원 (현재는 ur5 default)
