# ARCHITECTURE.md

> 본 문서는 `voice_robot` 모노레포의 **팀 합의 사항**을 기록합니다.
> `voice_robot_interfaces` (msg/srv/action) 및 `robot_arm_base` 추상 클래스는 팀 합의로 강제됩니다.
> 영역별 구현 결정은 각 영역 담당자의 판단을 우선합니다.
> 변경은 MR 리뷰를 통해 진행합니다.

---

## 1. 모노레포 구조

### 1.1 데이터 흐름

```
[Android Client (Kotlin shell + WebView): PTT button + mic]
        │ WebSocket (16kHz PCM frames + control msgs)
        ▼
[audio_gateway_node]  ── ROS2 ───► /audio/utterance
        │
        ▼
[stt_node (faster-whisper)] ──► /voice/transcript
        │
        ▼
[llm_agent_node (Claude Sonnet 4.5 + tool use)]
        │   tool_use blocks
        ▼
[safety_guard_node]  ←── config/safety.yaml
        │   validated tool calls
        ▼
[scenario_runner_node]  ◄── config/{waypoints,scenarios}.yaml
        │
        │  srv/action calls
        ├──► [<robot>_arm_driver]      ──► (vendor SDK)   ──► robot
        ├──► [<robot>_gripper_driver]  ──► (Modbus/...)  ──► gripper
        └──► [tts_node (piper)]        ──► /tts/audio    ──► WS ──► Android speaker
```

### 1.2 추상화 레이어

```
┌─────────────────────────────────────────────────────────┐
│  voice/ (로봇 무관)                                     │
│  audio_gateway · stt_node · llm_agent · tts_node        │
└────────────────────────┬────────────────────────────────┘
                         │  voice_robot_interfaces (srv/action)
┌────────────────────────▼────────────────────────────────┐
│  core/ (로봇 무관)                                      │
│  scenario_runner · waypoint_store · safety_guard        │
│  robot_arm_base (추상 RobotArm/GripperDriver 인터페이스) │
└────────────────────────┬────────────────────────────────┘
                         │  RobotArm / GripperDriver 추상
┌────────────────────────▼────────────────────────────────┐
│  robots/{ur5,tm30s,ur12e}/                              │
│  로봇별 driver 구현                                     │
└─────────────────────────────────────────────────────────┘
```

음성·시나리오 레이어는 로봇 종류를 모른다. 새 로봇 추가는 `robots/<name>/` + `apps/<name>_voice_app/` 두 디렉토리만 추가하면 된다.

### 1.3 폴더 레이아웃

```
voice_robot/                         # 모노레포 루트
├── README.md
├── ARCHITECTURE.md                  # 본 문서 (팀 합의)
├── CONTRIBUTING.md                  # 협업·AI 어시스턴트 가이드 (도구 중립)
├── CLAUDE.md                        # CONTRIBUTING.md로 redirect (Claude Code 자동 로드)
├── .gitignore
├── docs/                            # 다이어그램, 부가 문서, 팀 제안서
├── scripts/                         # 환경 셋업·URSim docker·유틸
├── omni_kit/                        # ROS2 워크스페이스 (colcon)
│   ├── config/                      # 런타임 config (apps/ 별 override)
│   ├── legacy/                      # 시뮬 검증 학습 코드 격리 (COLCON_IGNORE)
│   ├── dependencies.repos           # 외부 ROS2 패키지 정의 (vcstool)
│   ├── requirements.txt
│   └── src/                         # ↓ §1.4 (패키지 가이드: omni_kit/src/README.md)
└── web/                             # 외부 컴포넌트 (ROS2 무관)
    ├── backend/                     # Spring Boot API 서버
    │   └── src/main/java/com/omnikit/
    │       ├── auth/                # 인증·세션·WebAuthn, AuthSessionGuard
    │       ├── alert/               # ALERT-001~004, 공지 발송·수신자 확인
    │       ├── clientdevice/        # 장치 화이트리스트·잠금 해제
    │       ├── site/                # 사업장·그룹·멤버·admin 위임
    │       ├── workertask/          # 작업자 To-do 예약·상태 전이
    │       └── config/              # MQTT, WebSocket 등 인프라 설정
    └── frontend/                    # React/Vite 웹 앱
        └── src/
            ├── app/                 # 라우팅
            ├── features/            # auth, account, clientDevices, sites, workerTasks, mobile
            └── shared/              # 공통 레이아웃·UI(ActionDialog)·유틸
```

### 1.4 ROS2 워크스페이스 내부 (`omni_kit/src/`)

```
omni_kit/src/
├── interfaces/
│   └── voice_robot_interfaces/      # msg/srv/action 정의 (전 패키지 공유)
├── core/
│   ├── robot_arm_base/              # RobotArm / GripperDriver 추상 클래스
│   ├── waypoint_store/              # YAML 기반 위치/시나리오 저장소
│   ├── safety_guard/                # workspace bound, vel/acc 제한, validator
│   └── scenario_runner/             # 시나리오 액션 서버
├── voice/
│   ├── audio_gateway/               # WebSocket 서버 (Android 클라이언트 ↔ ROS2)
│   ├── stt_node/                    # faster-whisper large-v3-turbo
│   ├── llm_agent/                   # Claude Sonnet 4.5 + tool use 라우팅
│   └── tts_node/                    # piper-tts
├── robots/
│   ├── ur5/
│   │   ├── ur5_arm_driver/          # RobotArm 구현 (ur_rtde 기반)
│   │   └── ur5_gripper_driver/      # GripperDriver 구현 (Modbus TCP)
│   ├── tm30s/
│   │   └── tm30s_arm_driver/
│   └── ur12e/                       # 스켈레톤
├── vision/                          # 향후 (스켈레톤)
│   ├── realsense_bringup/
│   └── object_detector/
├── apps/
│   ├── ur5_voice_app/               # UR5 + voice 통합 launch + config
│   └── tm30s_voice_app/
└── external/                        # 외부 ROS2 패키지 묶음 (vcs import 타겟, git 무추적)
```

빌드 산출물(`omni_kit/build`, `omni_kit/install`, `omni_kit/log`)은 `.gitignore` 처리. `omni_kit/legacy/`는 `COLCON_IGNORE`로 디스커버리에서 제외. `omni_kit/src/external/`은 외부 ROS2 패키지를 vcs import로 받는 위치 (`README.md`만 추적, 안의 패키지는 `.gitignore` blacklist).

> 패키지 카테고리 가이드: [`omni_kit/src/README.md`](./omni_kit/src/README.md)
> 협업 룰·AI 어시스턴트 가이드: [`CONTRIBUTING.md`](./CONTRIBUTING.md)

---

## 2. ROS2 인터페이스 명세 (`voice_robot_interfaces`)

### 2.1 단위 규칙

- **srv / msg 필드**: 사람·LLM 친화 단위 — 길이 mm, 각도 deg, 힘 N
- **`RobotArm` / `GripperDriver` ABC 및 모든 driver 구현**: SI 단위 — 길이 m, 각도 rad, 힘 N (REP-103)
- **변환 책임은 srv 핸들러 한 곳에만**. srv 진입 즉시 SI로 변환 → ABC 호출. 응답은 SI → mm/deg 역변환.

근거: ROS 생태계(`ur_rtde`, MoveIt2, JointTrajectory 등)는 REP-103 SI가 기본. ABC가 srv 단위를 따라가면 모든 driver가 매번 변환해야 한다.

### 2.2 Messages

```
# Utterance.msg
string text                    # STT 결과
string language                # ko, en, ...
float32 confidence
builtin_interfaces/Time stamp
```

```
# RobotState.msg
string robot_name
geometry_msgs/Pose tcp_pose    # base 기준
float64[] joint_positions
bool freedrive_active
bool emergency_stopped
bool protective_stopped
string current_program         # nullable
```

### 2.3 Services

```
# MoveToWaypoint.srv
string waypoint_name
float64 vel_scale              # 0.0–1.0, 기본 0.3
float64 acc_scale              # 0.0–1.0, 기본 0.3
---
bool success
string message

# JogPose.srv
string frame                   # "base" | "tool"
geometry_msgs/Vector3 dxyz_mm
geometry_msgs/Vector3 drxryrz_deg
float64 vel_scale
---
bool success
string message

# SetGripper.srv
string action                  # "open" | "close" | "grip" | "release"
float32 width_mm               # nullable for open/close
float32 force_n                # nullable, default in config
---
bool success
bool object_detected
string message

# SaveWaypoint.srv
string name
bool overwrite
---
bool success
geometry_msgs/Pose saved_pose

# ListWaypoints.srv
---
string[] names

# SetFreedrive.srv
bool enable
---
bool success

# Confirm.srv
string prompt
float32 timeout_sec
---
bool confirmed
string channel                 # "voice" | "screen" | "timeout"

# EmergencyStop.srv
bool graceful
string source                  # "voice" | "ui" | "agent"
---
bool acknowledged
```

### 2.4 Actions

```
# RunScenario.action
string scenario_name
---
bool success
float32 total_duration_sec
string final_message
---
uint32 step_index
uint32 total_steps
string current_step_description
string status                  # "running" | "waiting_confirm" | "paused"
```

```
# ListenForCommand.action
float32 timeout_sec
string mode                    # "ptt" | "wakeword" | "always_on"
---
voice_robot_interfaces/Utterance utterance
---
string vad_state               # "silence" | "speech" | "ended"
float32 audio_level
```

---

## 3. 추상 클래스 (`robot_arm_base`)

음성·시나리오·안전 레이어는 `RobotArm` / `GripperDriver` ABC만 의존한다. 구체 driver(`UR5Arm`, `TM30sArm` 등)는 벤더 SDK를 감싸 ABC 계약을 만족시킨다.

ABC와 모든 driver는 **SI 단위** (m, rad, N)로 동작한다. mm/deg 변환은 srv 핸들러에서만 수행한다 (§2.1).

### 3.1 `RobotArm` 메서드

| 분류 | 메서드 | 시그니처 |
|---|---|---|
| lifecycle | `connect()` | `→ bool` |
| lifecycle | `disconnect()` | `→ None` |
| state | `get_joint_state()` | `→ JointState` |
| state | `get_tcp_pose()` | `→ Pose` |
| state | `is_protective_stopped()` | `→ bool` |
| motion | `move_joint(positions, vel_scale=0.3, acc_scale=0.3, blocking=True)` | `→ (bool, str)` |
| motion | `move_to_pose(pose, vel_scale=0.3, acc_scale=0.3, blocking=True)` | `→ (bool, str)` |
| motion | `jog(frame, dxyz_m, drxryrz_rad, vel_scale=0.3)` | `→ (bool, str)` |
| safety | `set_freedrive(enable)` | `→ bool` |
| safety | `emergency_stop(graceful=True)` | `→ bool` |
| safety | `recover_from_protective_stop()` | `→ bool` |

### 3.2 `GripperDriver` 메서드

| 분류 | 메서드 | 시그니처 |
|---|---|---|
| lifecycle | `connect()` | `→ bool` |
| lifecycle | `disconnect()` | `→ None` |
| action | `open()` | `→ (bool, str)` |
| action | `close()` | `→ (bool, str)` |
| action | `grip(width_m=None, force_n=None)` | `→ (bool, bool, str)` — `(success, object_detected, message)` |
| action | `release()` | `→ (bool, str)` |
| state | `is_object_detected()` | `→ bool` |

### 3.3 데이터클래스

```python
@dataclass
class Pose:
    position: tuple[float, float, float]            # (x, y, z) meters
    orientation: tuple[float, float, float, float]  # (x, y, z, w) quaternion

@dataclass
class JointState:
    positions: list[float]                       # radians
    velocities: Optional[list[float]] = None     # rad/s
    efforts: Optional[list[float]] = None        # N·m
```

ABC는 의도적으로 ROS 비의존(`rclpy` import 없음). ROS 없이 단위 테스트 가능.

---

## 4. 환경 셋업

### 4.1 운영 환경

| 항목 | 값 |
|---|---|
| OS | Ubuntu 22.04 LTS |
| ROS | ROS 2 Humble |
| Python | 3.10 |
| GPU | NVIDIA RTX 4070 (CUDA 13.0) |
| 빌드 | colcon + rosdep |

### 4.2 주요 의존성 (`omni_kit/requirements.txt`)

| 영역 | 라이브러리 |
|---|---|
| Arm 통신 | `ur_rtde` 1.6.3 (UR5/UR12e CB3 RTDE 래퍼) |
| Gripper 통신 | `pymodbus` 3.13 (Modbus TCP) |
| Config | `pyyaml` |
| STT | `faster-whisper` (large-v3-turbo, CTranslate2) |
| LLM | `anthropic` SDK (Claude Sonnet 4.5 + tool use) |
| TTS | `piper-tts` (ko_KR-*) |
| VAD | `silero-vad` |

### 4.3 Config 파일 (`omni_kit/config/`)

| 파일 | 용도 |
|---|---|
| `safety.yaml` | 워크스페이스 바운드, 속도/가속/힘 한계 (§6) |
| `voice.yaml` | 언어, PTT 모드, confirm/cancel/stop 키워드 |
| `waypoints.yaml` | 등록된 위치 좌표 (런타임 자동 갱신) |
| `scenarios.yaml` | 시나리오 단계 정의 |
| `network/*.yaml` | 사용자/환경별 IP·인터페이스 (`jjy.yaml`, `lab.yaml`, `sample.yaml`) |

---

## 5. 성공 기준 (Acceptance Criteria)

Phase 1 MVP 기준:

| # | 기준 | 측정 방법 |
|---|---|---|
| AC-1 | 시나리오 4단계(이동→파지→이동→놓기) **3회 연속 성공** | 시연 영상 |
| AC-2 | End-to-end latency (음성 종료 → 모션 시작) **≤ 3초** | 자동 로깅 |
| AC-3 | 한국어 명령 인식률 (정의된 30문장 테스트셋) **≥ 90%** | STT 평가 스크립트 |
| AC-4 | 모호 표현 입력 시 명확화 질문 **트리거 100%** | 수동 테스트 |
| AC-5 | 시연 중 **충돌·protective stop 0회** (또는 자동 복귀 100%) | 시연 영상 + 로그 |
| AC-6 | "멈춰" 음성 → 모션 정지까지 **≤ 1.5초** (graceful) | 자동 로깅 |
| AC-7 | URSim과 실기 **둘 다** 동일 코드로 동작 | 시연 |

---

## 6. 안전 한계 디폴트

다층 방어 구조:

| 레이어 | 메커니즘 | 트리거 | 효과 |
|---|---|---|---|
| L1 | 물리 E-stop (티칭 펜던트) | 사람 누름 | 즉시 정지 |
| L2 | PolyScope 안전 한계 (속도/힘/관절 한계) | 프레임워크 | 자동 protective stop |
| L3 | 코드 워크스페이스 바운드 (`safety_guard_node`) | 명령 검증 | reject |
| L4 | LLM 시스템 프롬프트 안전 규칙 | 추론 | refuse + explain |
| L5 | 사용자 확인 절차 (`Confirm.srv`) | 위험 명령 전 | 사용자 승인 대기 |
| L6 | 음성 "멈춰" → graceful stop | STT 매칭 | best-effort 정지 |

### 6.1 `config/safety.yaml` 형식

```yaml
ur5:
  workspace_bounds_base_mm:
    x: [TBD, TBD]
    y: [TBD, TBD]
    z: [TBD, TBD]
  max_vel_scale: 0.3
  max_acc_scale: 0.3
  max_tcp_speed_mm_s: 250
  joint_speed_limit_deg_s: 60
```

워크스페이스 바운드 실측치는 영역 담당자가 결정해 갱신한다.

### 6.2 Protective stop 자동 복귀 흐름

1. `ur_dashboard_client`로 protective stop 감지
2. 5초 대기 (충돌 원인 클리어 가정)
3. `dashboard.unlock_protective_stop()`
4. 사용자에게 TTS 알림 + 화면 alert
5. 진행 중 시나리오는 **일시정지** (재개는 사용자 명시 명령 후)

### 6.3 음성 "멈춰" 처리

STT에서 stop 키워드 매칭 시 **LLM을 거치지 않고 직접** `EmergencyStop.srv` 호출 (지연 최소화). LLM에는 사후 통보.

### 6.4 사용자 확인 트리거

- 모든 모션 명령 (`move_to_waypoint`, `run_scenario`)
- `set_gripper(close|grip)` (객체 손상 가능성)
- `set_freedrive(true)` (안전 위험)

듀얼 채널: TTS 음성 prompt + 화면 모달 동시 발사. 먼저 들어온 응답으로 commit. 5초 timeout → `confirmed=false, channel="timeout"`. 키워드가 confirm/cancel 둘 다 포함되면 cancel 우선.

### 6.5 드라이버 구현 시 안전 패턴 (필수)

ROS2 srv/action 핸들러에서 외부 라이브러리(`ur_rtde` 등) 호출 시 다음 패턴 준수:

1. **반환값 검사**: 라이브러리가 bool/status 반환 시 항상 검사. silent 무시 금지.
   - 예시: `ur_rtde`의 `moveL`은 bool 반환 (True=accepted, False=rejected). False면 `success=False` + 의미 있는 message로 응답.
2. **모션 후 safety mode 확인**: 외부 컨트롤러(UR PolyScope 등)가 모션 도중 protective stop을 발동할 수 있음. 모션 호출 직후 safety mode가 NORMAL인지 확인 후 srv 응답 채움.
   - 예시: `RTDEReceiveInterface.getSafetyMode()` ≠ 1이면 `success=False, message='protective stop / safety mode N'`.
3. **거짓 success 응답 금지**: 모션이 의도대로 완료되지 않았으면 `success=False` + 원인 명시. "잘못된 성공"이 silent 실패보다 위험.

이 패턴을 어기면 LLM agent / scenario_runner가 "성공"을 신뢰하고 다음 단계 진행 → 위험 상황. 특히 시뮬(URSim)은 이 패턴 위반을 안 잡아냄. 실기에서만 노출되는 silent 버그가 클래식 함정.

`core/robot_arm_base/`의 ABC(`RobotArm`, `GripperDriver`)는 이 패턴을 강제하지 않음 — 각 driver 구현자(예: `ur5_arm_driver`)가 책임. ABC는 인터페이스만 정의, 안전 패턴은 본 박스에 명시된 규칙으로 통일.

---

## 7. 빌드·실행

### 7.1 빌드

```bash
cd omni_kit
colcon build --symlink-install
source install/setup.bash
```

### 7.2 시뮬 실행 (URSim 3.15.8 docker)

```bash
docker run --rm -it -p 5900:5900 -p 6080:6080 -p 29999:29999 \
  -p 30001-30004:30001-30004 universalrobots/ursim_cb3:3.15.8

ros2 launch ur5_voice_app sim.launch.py
```

### 7.3 실기 실행

```bash
ros2 launch ur5_voice_app real.launch.py robot_ip:=192.168.1.10
```

### 7.4 인터페이스 검증

```bash
ros2 interface list | grep voice_robot
```

### 7.5 외부 ROS2 의존성

외부 ROS2 패키지는 `omni_kit/src/external/`에 vcs import. 상세는 [`CONTRIBUTING.md`](./CONTRIBUTING.md) §6.

---
