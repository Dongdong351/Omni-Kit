# [robot-infra] PPT 삽입용 정보

> **프로젝트**: omni-kit — AI Agent 기반 지능형 협동 로봇·온로봇 그리퍼 제어 플랫폼
> **파트 범위**: ROS2 모노레포(`omni_kit/`)의 인터페이스·코어 추상화·통합 launch 오케스트레이션·MQTT 브리지(웹↔ROS) — 즉 로봇 도메인의 "뼈대"

---

## 1. 한 줄 요약

음성·웹·비전·여러 종류의 로봇을 **하나의 ROS2 워크스페이스**에서 묶어내는 **인터페이스·추상화·통합 launch 오케스트레이션 계층**.
새 로봇을 붙일 때 `robots/<name>/` + `apps/<name>_voice_app/` 두 디렉토리만 추가하면 음성 스택과 웹 콘솔이 그대로 동작하도록 설계됐다.

---

## 2. 기술 스택 / 운영 환경

| 항목 | 값 |
|---|---|
| OS | Ubuntu 22.04 LTS |
| ROS | ROS 2 Humble |
| Python | 3.10 |
| 빌드 | colcon + rosdep + `vcstool` (외부 ROS2 패키지) |
| 통신 미들웨어 | DDS (기본) + MQTT(WebBridge) + WebSocket(클라이언트) |
| GPU | NVIDIA RTX 4070 / CUDA 12.6 (faster-whisper용) |
| 컨테이너 | `nvidia/cuda:12.6.3-cudnn-runtime-ubuntu22.04` (GPU) / `ubuntu:22.04` (CPU) |

---

## 3. 모노레포 폴더 레이아웃

```
omni_kit/
├── config/                       # 런타임 config (network yaml, safety.yaml, voice.yaml ...)
├── dependencies.repos            # vcstool로 받는 외부 ROS2 패키지 정의
├── requirements.txt              # Python 의존성 (faster-whisper, anthropic, ur_rtde, pymodbus ...)
└── src/
    ├── interfaces/voice_robot_interfaces/   ← msg / srv / action 단일 출처
    ├── core/                                 ← 로봇-무관 추상화
    │   ├── robot_arm_base/                   RobotArm · GripperDriver ABC
    │   ├── waypoint_store/                   YAML 기반 위치/시나리오
    │   ├── safety_guard/                     workspace bound · 속도·힘 한계 validator
    │   └── scenario_runner/                  시나리오 액션 서버
    ├── voice/                                ← 4 노드 (audio_gateway · stt · llm_agent · tts)
    ├── robots/{ur5,tm30s,ur12e}/             ← 로봇별 driver 구현
    ├── vision/                               ← realsense_bringup · object_detector · pcl_object_detector
    ├── web/web_bridge/                       ← ROS2 ↔ MQTT bridge
    ├── apps/{ur5_voice_app,tm30s_voice_app}/ ← 통합 launch + config
    └── external/                             ← vcs import 타겟 (외부 패키지, git 무추적)
```

빌드 산출물(`build/`, `install/`, `log/`)은 .gitignore. `legacy/`는 `COLCON_IGNORE`로 디스커버리에서 제외.

---

## 4. ROS2 인터페이스 단일 출처 — `voice_robot_interfaces`

### 4.1 단위 정책

- **srv / msg 필드**: 사람·LLM 친화 단위 — **mm, deg, N** (LLM이 자연스럽게 다룰 수 있는 단위).
- **`RobotArm` / `GripperDriver` ABC 및 모든 driver 구현**: **SI** (m, rad, N) — ROS 생태계(`ur_rtde`, MoveIt2, REP-103) 표준.
- 변환은 **srv 핸들러 한 곳에서만** 수행 (mm/deg → m/rad → ABC 호출).

### 4.2 인터페이스 카탈로그

| 종류 | 파일 |
|---|---|
| **msg** (6) | `Utterance`, `RobotState`, `SubjobStep`, `VisionPickPose`, `VisionPickPoseArray`, `ConversationMessage` |
| **srv** (15) | `MoveToWaypoint`, `JogPose`, `SetGripper`, `SaveWaypoint`, `SaveWaypointFromJoints`, `ListWaypoints`, `SetFreedrive`, `Confirm`, `EmergencyStop`, `RunProgram`, `SaveProgram`, `ListPrograms`, `ComposeProgram`, `CorrectGraspWithVision`, `SelectVisionPickPose` |
| **action** (3) | `RunScenario`, `ListenForCommand`, `MoveToPose` |

핵심 contract:

- `MoveToPose.action` — `reference_frame ∈ {base, tool, home}` + `motion_type ∈ {PTP, LIN}` + joint 모드(`joint_angles_deg` 6값) + `dry_run`까지 한 액션으로.
- `ConversationMessage.msg` — `role ∈ {user, assistant}` + `turn_id`로 같은 LLM turn을 그룹화 → 웹 챗 UI에 그대로 흘려보낼 수 있도록 설계.
- `EmergencyStop.srv` / `Confirm.srv` — 위험 명령 다층 방어의 contract 보장.

---

## 5. 추상화 — `core/robot_arm_base`

```
voice/ (로봇 무관)
   ↓ voice_robot_interfaces (srv / action)
core/ (로봇 무관)
   ├─ scenario_runner · waypoint_store · safety_guard
   └─ robot_arm_base    ← RobotArm / GripperDriver ABC
   ↓ RobotArm / GripperDriver
robots/{ur5,tm30s,ur12e}/   ← 각 로봇별 driver 구현
```

| 메서드 | 시그니처 (SI 단위) |
|---|---|
| `connect()`, `disconnect()` | `→ bool / None` |
| `get_joint_state()` | `→ JointState (rad)` |
| `get_tcp_pose()` | `→ Pose (m, quaternion)` |
| `move_joint(positions, vel_scale, acc_scale, blocking)` | `→ (bool, str)` |
| `move_to_pose(pose, vel_scale, acc_scale, blocking)` | `→ (bool, str)` |
| `jog(frame, dxyz_m, drxryrz_rad, vel_scale)` | `→ (bool, str)` |
| `set_freedrive`, `emergency_stop`, `recover_from_protective_stop` | safety 군 |

ABC는 의도적으로 `rclpy` import를 배제 — ROS 없이도 단위 테스트 가능.

---

## 6. 통합 launch 오케스트레이션

### 6.1 단일 진입 — `ros2 launch ur5_voice_app phase1_mvp.launch.py`

D-27 6 Terminal 진입 절차를 한 줄 launch로 통합. spawn 순서:

1. `ur_robot_driver/ur_control.launch.py` (UR Driver — reverse interface blocking)
2. `onrobot_driver/onrobot.launch.py` (+2s)
3. `ur_moveit_config/ur_moveit.launch.py` (+2s, onrobot과 병렬)
4. `ur5_waypoint_controller/slot_runner.launch.py` (+6s, command_source=topic)
5. `joint_state_sentinel` (t=0부터 `/joint_states` 첫 publish 대기)
6. `voice_stack.launch.py` (sentinel exit + voice_stack_delay 후 fire)

펜던트 ▶ Play를 기다리는 sentinel 패턴으로, 사용자가 PolyScope를 늦게 눌러도 launch가 죽지 않음.

### 6.2 yaml-driven 4-tier launch 우선순위

| 우선순위 | 출처 | 설명 |
|---|---|---|
| 1 | CLI `config_profile:=<name>` | 명시적 override |
| 2 | env `VOICE_ROBOT_PROFILE=<name>` | 컨테이너 default |
| 3 | PC IP auto-detect (192.168.1.0/24) | `omni_kit/config/network/*.yaml`의 `pc.ip_cidr` 매칭 |
| 4 | `sample.yaml` fallback | 경고 로그 + 진입 가능 |

→ 동료 PC에서 `git pull` 후 즉시 진입 가능. Phase 1.5-β의 핵심 자동화.

### 6.3 voice_stack.launch.py

stt / llm / tts 3개 노드를 `/voice/transcript`·`/tts/text`·`/ur5_command` 토픽으로 손동완 트랙(ur5 driver/moveit/onrobot/slot_runner)과 디커플.

---

## 7. ROS2 ↔ 웹 다리 — `web_bridge_node`

`omni_kit/src/web/web_bridge/` — 양방향 MQTT bridge.

```
[Frontend] ↔ [Spring Boot] ──MQTT── [web_bridge_node] ──ROS2─→ [UR5 Driver]
                                              │
                                              ├─ cmd/* validate → dispatch → handler
                                              │     (RobotHandler / GripperHandler / JobHandler)
                                              └─ evt/* (StateCache + 결과) → EventPublisher
```

### 7.1 토픽 카탈로그 (broker `k14s303.p.ssafy.io`, robotId=`2019350996`)

| 방향 | 토픽 | QoS | 용도 |
|---|---|---|---|
| Server→Robot | `omnikit/2019350996/cmd/move_tcp` | 1 | TCP 좌표 모션 (mm/deg) |
| Server→Robot | `omnikit/2019350996/cmd/move_joint` | 1 | Joint 6축 직접 제어 |
| Server→Robot | `omnikit/2019350996/cmd/stop` | 1 | 즉시 정지 (SW halt) |
| Server→Robot | `omnikit/2019350996/cmd/freedrive` | 1 | Free Drive enable/disable |
| Server→Robot | `omnikit/2019350996/cmd/gripper` | 1 | 그리퍼 제어 |
| Server→Robot | `omnikit/2019350996/cmd/recover` | 1 | 보호정지·E-Stop 복구 |
| Server→Robot | `omnikit/2019350996/cmd/run_program` | 1 | pickplace program 실행 |
| Robot→Server | `omnikit/2019350996/evt/status` | 0 retain | 10 Hz joint + TCP + freedrive |
| Robot→Server | `omnikit/2019350996/evt/event` | 1 | STEP_*, STOP_TRIGGERED, JOB_*, RECOVER_* |
| Robot→Server | `omnikit/2019350996/evt/safety` | 1 retain | SafetyMode 전이 |
| Robot→Server | `omnikit/2019350996/evt/freedrive` | 1 retain | Free Drive 상태 |
| Robot→Server | `omnikit/2019350996/evt/conversation` | 1 | LLM 대화 한 줄 |
| Robot→Server | `omnikit/system/heartbeat` | 0 | adapter 생존 1 Hz |

### 7.2 envelope

```json
{
  "messageId": "UUID v7",     // dedup
  "timestamp": "2026-05-15T07:45:00.000Z",
  "correlationId": "execution-id-shared",
  "payload": { ... }
}
```

- `messageId` LRU 캐시로 web_bridge가 중복 cmd drop.
- transport는 `tcp` (개발) / `websockets` (운영 NGINX `/mqtt` 종단) 양쪽 지원.

---

## 8. 다층 안전망 (`safety_guard` + ABC 패턴 + LLM·UI 가드)

| 레이어 | 메커니즘 | 트리거 | 효과 |
|---|---|---|---|
| L1 | 펜던트 물리 E-Stop | 사람 | 즉시 정지 |
| L2 | PolyScope 안전 한계 | 프레임워크 | 자동 protective stop |
| L3 | `safety_guard_node` workspace bound · vel/acc 제한 | 명령 검증 | reject |
| L4 | LLM 시스템 프롬프트 안전 규칙 | 추론 | refuse + 설명 |
| L5 | `Confirm.srv` 사용자 확인 | 위험 명령 전 | 사용자 승인 대기 |
| L6 | 음성 "멈춰" → graceful stop | STT 매칭 | LLM 우회 직접 호출 |

또한 **driver 구현 필수 패턴** (ARCHITECTURE §6.5): 외부 라이브러리(예: `ur_rtde.moveL`) 반환값 검사 + 모션 후 SafetyMode 확인 + 거짓 success 응답 금지.

---

## 9. 외부 ROS2 의존성 흐름

- `omni_kit/dependencies.repos` → `vcs import omni_kit/src/external/` → `scripts/setup/post_vcs_import.sh` 패치 적용 → `rosdep install` → `colcon build`.
- 외부 패키지: `Universal_Robots_ROS2_Driver`, `OnRobot_ROS2`, `ur_msgs`, `ur_dashboard_msgs`, `realsense-ros`, Pilz industrial motion 등.

---

## 10. 시연·발표에서 보여줄 포인트

1. **단일 launch 한 줄로 6 터미널 통합** + sentinel이 펜던트 ▶ Play를 자동 대기.
2. **yaml-driven 4-tier 우선순위**로 동료 PC에서도 `git pull` 즉시 진입.
3. **단일 인터페이스 출처**(`voice_robot_interfaces`) — 음성·웹·비전·driver 전부 같은 srv/msg/action을 공유.
4. **ROS↔MQTT 양방향 bridge** — 같은 envelope로 cmd/evt를 표준화, 웹 콘솔이 ROS를 몰라도 동작.
5. **6-레이어 안전망** — 펜던트 → PolyScope → safety_guard → LLM → Confirm → 음성 stop.
6. **새 로봇 추가**가 `robots/<name>/` + `apps/<name>_voice_app/` 두 디렉토리로 끝나는 확장성.

---

## 11. 향후 개선 후보

- `core/` 패키지 description 필드 채우기(현재 "TODO: Package description").
- `safety_guard`의 workspace bound 실측치 업데이트.
- web_bridge dedup LRU를 영속 캐시(Redis 등)로 이전해 멀티 인스턴스 정합.
- `apps/`에 ur12e / tm30s 통합 launch 마무리.
