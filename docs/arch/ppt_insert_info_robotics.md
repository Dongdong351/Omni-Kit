# [robotics] PPT 삽입용 정보

> **프로젝트**: omni-kit — AI Agent 기반 지능형 협동 로봇·온로봇 그리퍼 제어 플랫폼
> **파트 범위**: UR5 CB3 협동로봇 + OnRobot 2FG7 그리퍼 제어 실체 구현 — `omni_kit/src/robots/ur5/*`, `omni_kit/src/core/robot_arm_base/` ABC 기반 driver 구현, TM30s / UR12e 확장 스켈레톤

---

## 1. 한 줄 요약

UR5 CB3 + OnRobot 2FG7 그리퍼를 **MoveIt2 Pilz(PTP/LIN) + External Control URCap** 조합으로 결정성 있게 제어한다.
같은 contract(`RobotArm` / `GripperDriver` ABC)를 만족하는 **3개의 백엔드**(MoveIt+Pilz / ur_rtde 직접 / MoveIt cartesian)를 동시에 제공해 시나리오·환경에 맞춰 골라 쓸 수 있다.

---

## 2. 하드웨어 인벤토리

| 항목 | 값 |
|---|---|
| 로봇팔 | **UR5 CB3** + PolyScope 3.15.8 (URSoftware 3.15.8) |
| 그리퍼 | **OnRobot 2FG7** (외부 grip ~73 mm, 20–140 N, payload 11 kg) |
| 그리퍼 컨트롤 | OnRobot Compute Box (Modbus TCP 502) |
| 네트워크 | LAN 직결, robot 192.168.1.11 · OnRobot 192.168.1.1 · PC 192.168.1.101 |
| 시뮬 | URSim 3.15.8 docker (VNC 6080) |
| 비전 마운트 (Phase 3) | 플랜지 → RealSense D415 → Quick Changer → 그리퍼 |

---

## 3. 패키지 구성 (`omni_kit/src/robots/`)

| 패키지 | 백엔드 | 궤적 생성 위치 | 역할 |
|---|---|---|---|
| **`ur5_ext_control`** ★ 통합 시연 채택 | MoveIt2 **Pilz** (PTP/LIN) + External Control URCap | 호스트(deterministic) | `MoveToPose.action` + 9 srv 노출 (LLM tool 핵심) |
| `ur5_arm_driver` | ur_rtde RTDE 직접 | 호스트 | `RobotArm` ABC 구현체 + 단순 srv |
| `ur5_waypoint_controller` | MoveIt2 `compute_cartesian_path` (OMPL) | 호스트 | 8 슬롯 픽플레이스 (Phase 1 기존 트랙) |
| `ur5_rtde_control` | ur_rtde 직접 (MoveIt 의존성 0) | 컨트롤러(URScript cubic) | 정량 비교용 — `ur5_waypoint_controller`의 RTDE 변형 |
| `onrobot_gripper_service` | OnRobot driver topic ↔ srv 변환 | — | `SetGripper.srv` ↔ `FGCommand` topic + `FGStatus` polling |
| `ur5_gripper_driver` | (직접 Modbus) | — | `GripperDriver` ABC 직접 구현 트랙(예비) |
| `ur5_test` | 검증/스모크 | — | 기능별 sanity test launch |
| `tm30s/tm30s_arm_driver`, `ur12e/` | 스켈레톤 | — | 확장 대비 |

> 같은 로봇에 대한 **동시 실행 금지** — 동일 RTDE + control program 자원 경합.

---

## 4. 핵심 — `ur5_ext_control`

### 4.1 채택 동기

- OMPL(RRT) plan의 비결정성("330° 돌아가는 경로", "바닥 뚫는 경로") 회피.
- moveL/moveJ에 익숙한 사용 패턴을 **Pilz LIN ≈ moveL**, **Pilz PTP ≈ moveJ**로 ROS2 Action 동등 제공.
- 4-로봇(UR5 / UR12e / TM30s / Dobot) + Vision + LLM 통합을 위한 **MoveIt 레벨 추상화 검증**.

### 4.2 인터페이스 (LLM tool 의 1차 표적)

| 종류 | 경로 | 설명 |
|---|---|---|
| Action | `/ur5/move_to_pose` | `MoveToPose.action` — reference_frame ∈ {base, tool, home}, PTP/LIN, joint mode(6값), dry_run |
| Srv | `/ur5/ext/emergency_stop` | `EmergencyStop.srv` — 음성/외부 graceful stop |
| Srv | `/ur5/ext/recover` | `std_srvs/Trigger` — protective stop 복구 |
| Srv | `/ur5/ext/set_freedrive` | `SetFreedrive.srv` |
| Srv | `/ur5/ext/save_waypoint(_from_joints)` | yaml 저장소 갱신 |
| Srv | `/ur5/ext/list_waypoints` | LLM 인입용 목록 |
| Srv | `/ur5/ext/save_program` / `run_program` / `list_programs` / `compose_program` | pick_place 등 시나리오 program 저장/실행 |
| Topic | `/ur5/motion_state` | `std_msgs/String` 모션 상태 publish |

### 4.3 스레드·동시성 모델

- `MultiThreadedExecutor`(4 threads).
- ActionServer execute_callback: **MutuallyExclusiveCallbackGroup** — 모션 직렬화.
- estop / recover / safety_mode 콜백: **ReentrantCallbackGroup** — 모션 중에도 인터럽트 가능.
- `PilzClient`의 ActionClient: 자체 ReentrantCallbackGroup.

### 4.4 좌표·단위 일관성

- 입력 단위: position **mm**, orientation **deg** (프로젝트 단위 정책 — LLM 친화).
- 내부 계산: SI(m, rad) — `units.py`가 단일 변환 지점.
- `reference_frame="tool"` 시 현재 TCP(`tool0_controller`) TF 조회 후 상대 변위 합성.
- `reference_frame="home"` 시 사전 정의 joint config로 PTP, `home_name`으로 named home 선택 (waypoints/home.yaml).

### 4.5 워크스페이스 안전 파라미터 (기본값)

| 파라미터 | 값 |
|---|---|
| workspace x | -0.7 ~ 0.7 m |
| workspace y | -0.7 ~ 0.7 m |
| workspace z | 0.0 ~ 1.2 m |
| default vel/acc scale | 0.1 |
| max joint delta | π rad |
| position tolerance | 1 mm |
| orientation tolerance | 0.0175 rad (≈1°) |
| Pilz pipeline | `pilz` (PTP/LIN) |

### 4.6 모듈 구성

```
ur5_ext_control/ur5_ext_control/
├── node.py              ── ActionServer + srv 노출
├── pilz_client.py       ── MoveIt Pilz Action 호출 wrapper
├── frame_resolver.py    ── base / tool / home 좌표 분기
├── freedrive_manager.py ── set_freedrive + auto-disable
├── program_runner.py    ── save_program / run_program — pickplace 시나리오 실행
├── waypoint_storage.py  ── yaml 기반 waypoint 저장소
├── vision_waypoint.py   ── vision pick pose ↔ waypoint 통합 진입점
├── safety.py            ── safety mode 콜백
└── units.py             ── mm/deg ↔ m/rad 단일 변환 지점
```

---

## 5. 그리퍼 트랙 — `onrobot_gripper_service`

OnRobot driver는 topic 기반인데, `ur5_ext_control`의 ProgramRunner step은 srv 응답으로 `grip_detected`를 받아야 함 → **service ↔ topic 가교 노드**.

| `SetGripper.action` | 변환 |
|---|---|
| `close` | `FGCommand{command=GRIP, target_diameter=width_mm, grip_type=external}` → `FGStatus.busy=false`까지 polling → `object_detected=grip_detected` 응답 |
| `open` | 같은 명령 + `object_detected=False` |
| `stop` | `FGCommand{command=STOP}` 즉시 응답 |

**force 변환**: 2FG7 spec(20–140 N) → FGCommand `target_force` 퍼센트 단순 비율 — 20 N≈14.3%, 70 N≈50%, 140 N≈100%.

---

## 6. 비교용 트랙 (정량 측정·환경 분리)

### 6.1 `ur5_waypoint_controller` — MoveIt cartesian (Phase 1 기존 트랙)
- 8 슬롯 픽플레이스 (`slot_runner.launch.py`, `command_source=topic`).
- `cartesian_motion.py`로 cartesian path 계산.

### 6.2 `ur5_rtde_control` — RTDE 직접 (MoveIt 의존성 0)
- MoveIt 서비스(`compute_ik`/`compute_fk`/`compute_cartesian_path`) 호출 없음.
- ur_rtde의 `moveL`/`moveJ`에 위임 → 코드량·런타임 단순화.
- LLM + Vision 통합 시 **30 Hz 카메라 feedback 즉시 반영** 가능.
- 명령 매핑: `<src><tgt>` 두 자리 = 슬롯 픽플레이스, `m<slot>` = 이동, `b` = 벤치마크(1→5, 2→6, 3→7, 4→8 자동).

### 6.3 `ur5_arm_driver` — ABC RobotArm 구현
- `RobotArm` ABC의 표준 메서드(connect/get_joint_state/get_tcp_pose/move_joint/move_to_pose/jog/set_freedrive/emergency_stop) 구현.
- `dashboard.py`로 protective stop 자동 복귀, `units.py`로 단일 변환 지점.

---

## 7. 안전 패턴 (driver 구현 필수 규칙 — ARCHITECTURE §6.5)

1. **반환값 검사** — ur_rtde의 `moveL`이 False 반환 시 `success=False` + 의미 있는 message로 응답. silent 무시 금지.
2. **모션 후 SafetyMode 확인** — `RTDEReceiveInterface.getSafetyMode() != 1`이면 `success=False, message='protective stop / safety mode N'`. PolyScope가 도중에 보호정지 발동 가능.
3. **거짓 success 응답 금지** — "잘못된 성공"이 silent 실패보다 위험. 실기에서만 노출되는 silent 버그가 클래식 함정.

→ ABC는 인터페이스만 정의, 안전 패턴은 각 driver 구현자가 책임. ext_control 측은 `safety.py` + Pilz 후처리로 강제.

---

## 8. 시연 시나리오 — pick & place 한 사이클

```
사용자: "1번에서 5번으로 옮겨줘"
LLM:    confirm_with_user("1번에서 5번으로 옮기는 거 맞을까요?")
사용자: "그렇게 해줘"
LLM tool chain:
  1. move_to_waypoint("1") via /ur5/move_to_pose (reference_frame=home, home_name="1")
  2. set_gripper(close, 35 mm) via /ur5/set_gripper → onrobot bridge
  3. move_to_waypoint("5")
  4. set_gripper(open) → object_detected=False, grip release
LLM:    "1번에서 5번으로 옮겼습니다."
```

Pilz는 결정적 경로 보장 → 시연 영상에서 OMPL의 "거대한 우회" 없음.

---

## 9. 시연·발표에서 보여줄 포인트

1. **3개의 백엔드** — Pilz(ext_control, 통합 채택) / RTDE 직접(rtde_control, 단순화) / MoveIt cartesian(waypoint_controller). 동일 인터페이스로 비교 가능.
2. **Pilz PTP/LIN 결정성** — OMPL 경로 비결정성 제거, 시연 신뢰성 ↑.
3. **External Control URCap + reverse interface** — 펜던트 ▶ Play 한 번으로 host 측 ROS2가 직접 제어.
4. **service ↔ topic 가교 노드**(`onrobot_gripper_service`)로 ABC 계약 만족 + grip_detected 응답 보장.
5. **driver 안전 패턴 코드 강제** — silent 실패 차단으로 LLM이 "성공"을 잘못 신뢰하는 함정 방어.
6. **확장성** — 같은 패턴으로 TM30s / UR12e / Dobot이 `RobotArm` ABC만 구현하면 음성·웹 스택은 그대로 동작.

---

## 10. 향후 개선 후보

- `ur5_gripper_driver`(Modbus 직접) 안정화 후 onrobot_driver 의존 제거.
- workspace bound 실측치 갱신(`config/safety.yaml`).
- TM30s `tm30s_arm_driver` 완성 (현재 스켈레톤).
- 비전 산출 pose의 IK 실패율 측정 + dryRun 보강.
- pickplace program template을 yaml DSL로 외부화.
