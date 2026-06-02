# ur5_waypoint_controller

UR5 CB3 로봇의 슬롯 기반 Pick & Place 노드 (`slot_runner`).

- ROS 표준 `FollowJointTrajectory` 액션 한 채널만 사용 (권장 컨트롤러: `passthrough_trajectory_controller`)
- 큰 이동: MoveIt2 IK 풀이 → joint motion (모터 부담 적음)
- 픽/플레이스 직전 30mm 하강·상승: MoveIt2 `compute_cartesian_path`로 직선 풀이 후 단일 segment trajectory로 압축 (controller cubic 보간으로 부드러움)
- OnRobot 2FG7 그리퍼 연동
- 명령 소스(키보드/STT/외부 토픽) 교체 가능한 구조

---

## 패키지 구조

```
ur5_waypoint_controller/
├── ur5_waypoint_controller/
│   ├── slot_runner.py        # 메인 노드 (8 슬롯 픽플레이스)
│   ├── slot_loader.py        # slots.yaml 파서 + JOINT_NAMES 상수
│   ├── cartesian_motion.py   # MoveIt2 FK / IK / compute_cartesian_path 클라이언트
│   ├── command_source.py     # 명령 소스 추상화 (STT 교체 지점)
│   └── capture_slot.py       # /joint_states → slots.yaml 자동 기록 CLI
├── launch/
│   └── slot_runner.launch.py
├── config/
│   └── slots.yaml            # 8 슬롯 정의 (펜던트로 측정한 joint 자세)
├── package.xml
└── setup.py
```

---

## 실행 순서

### 사전 준비

UR5 외부 패키지(UR 드라이버, OnRobot 드라이버, MoveIt config 등)는 `omni_kit/src/external/`에 통합되어 단일 워크스페이스로 빌드된다.

```bash
source omni_kit/install/setup.bash
```

> 실물 로봇은 Polyscope3에서 사전 세팅(External Control URCap, 페이로드, TCP offset 등)이 완료된 상태여야 한다.

### 1. UR5 드라이버 (`passthrough_trajectory_controller` 활성)

```bash
ros2 launch ur_robot_driver ur_control.launch.py \
  ur_type:=ur5 \
  robot_ip:=192.168.1.102 \
  launch_rviz:=true \
  initial_joint_controller:=passthrough_trajectory_controller
```

> `initial_joint_controller`를 생략하면 `scaled_joint_trajectory_controller`가 활성. 그 경우 `slot_runner`의 `action_server`를 거기에 맞춰 설정.

### 2. 그리퍼 드라이버

```bash
ros2 launch onrobot_driver onrobot.launch.py gripper_type:=2fg7
```

### 3. MoveIt2

`slot_runner`는 MoveIt2의 `/compute_fk`, `/compute_ik`, `/compute_cartesian_path` 서비스를 사용한다.

```bash
ros2 launch ur_moveit_config ur_moveit.launch.py ur_type:=ur5
```

### 4. slot_runner

키보드 모드 (기본):
```bash
ros2 launch ur5_waypoint_controller slot_runner.launch.py
```

토픽 모드 (STT / GUI / 스크립트 통합):
```bash
ros2 launch ur5_waypoint_controller slot_runner.launch.py command_source:=topic
```

토픽 모드에서 직접 명령 발행해서 동작 확인:
```bash
# pick_1 자세로 이동
ros2 topic pub --once /ur5_command std_msgs/msg/String "{data: 'm1'}"

# pick_1 → place_1 픽플레이스
ros2 topic pub --once /ur5_command std_msgs/msg/String "{data: '15'}"

# +z 검증
ros2 topic pub --once /ur5_command std_msgs/msg/String "{data: 'z'}"

# 종료
ros2 topic pub --once /ur5_command std_msgs/msg/String "{data: 'q'}"
```

---

## 슬롯 정의 ([config/slots.yaml](config/slots.yaml))

```yaml
approach_offset_m: 0.03   # 픽/플레이스 직전 approach 높이 (base frame z+, m)

pick_slots:
  pick_1:
    joint: [j0, j1, j2, j3, j4, j5]   # rad, JOINT_NAMES 순서
  pick_2: ...
  pick_3: ...
  pick_4: ...

place_slots:
  place_1: { joint: [...] }
  place_2: { joint: [...] }
  place_3: { joint: [...] }
  place_4: { joint: [...] }
```

`JOINT_NAMES` 표준 순서: `[shoulder_pan, shoulder_lift, elbow, wrist_1, wrist_2, wrist_3]`. `/joint_states`의 alphabetical 순서와 다르므로 [capture_slot](#슬롯-측정-도우미)을 쓰면 자동 재배열.

---

## 키보드 입력 형식

기본 명령 소스([`KeyboardCommandSource`](ur5_waypoint_controller/command_source.py))는 `/dev/tty`를 raw mode로 직접 읽어 단일 키 / 두 자리 입력을 받는다.

### 슬롯 키 매핑

| 키 | 슬롯 |
|----|------|
| `1` ~ `4` | pick_1 ~ pick_4 |
| `5` ~ `8` | place_1 ~ place_4 |

### 명령

| 입력 | 동작 | 반환 클래스 |
|------|------|----|
| 두 자리 숫자 `<source><target>` | source 슬롯에서 잡아 target 슬롯에 놓기 | `SlotCommand(source=..., target=...)` |
| `m<slot>` | 해당 슬롯 자세로 직접 이동 후 정지 (측정·조정용) | `MoveToSlotCommand(slot=...)` |
| `z` / `Z` | 현재 위치에서 +z offset 만큼 cartesian 이동 후 복귀 | `TestZOffsetCommand()` |
| `q` / Ctrl-C | 종료 | `None` |

예시:
- `15` = pick_1 → place_1
- `53` = place_1 → pick_3
- `82` = place_4 → pick_2
- `m1` = pick_1 자세로 이동
- `m6` = place_2 자세로 이동
- 같은 키 두 번(`11`)은 무시

---

## 명령 소스 교체 (STT 등 외부 명령 통합)

`KeyboardCommandSource`를 다른 구현체로 갈아끼우면 입력 방식만 바뀌고 모션 로직은 동일하게 동작한다. 외부 STT/UI/네트워크에서 명령을 받을 때 두 가지 방식 중 하나를 권장.

### 방식 A — Python 클래스 교체 (가장 단순)

같은 프로세스 안에서 동작하는 STT/파서를 만든 뒤 `CommandSource` 추상 클래스를 상속한다.

#### A-1. `CommandSource` 인터페이스

[command_source.py](ur5_waypoint_controller/command_source.py)에 정의:

```python
class CommandSource(ABC):
    @abstractmethod
    def wait_for_command(self, logger) -> Optional[Command]:
        """다음 명령을 받을 때까지 블로킹. None이면 종료."""
```

반환은 다음 dataclass 중 하나:

| 클래스 | 필드 | 의미 |
|--------|------|------|
| `SlotCommand` | `source: str`, `target: str` | source 슬롯에서 잡아 target 슬롯에 놓기. 슬롯 이름은 `pick_1`~`pick_4` / `place_1`~`place_4` |
| `MoveToSlotCommand` | `slot: str` | 해당 슬롯 자세로 이동 후 정지. 그리퍼 상태 유지 |
| `TestZOffsetCommand` | (없음) | 현재 위치에서 +z offset 이동/복귀 (방향 검증) |

```python
# command_source.py에 추가
class STTCommandSource(CommandSource):
    def __init__(self, stt_engine):
        self._stt = stt_engine   # 사용자 STT 라이브러리 (Whisper / Vosk / Anthropic 등)

    def wait_for_command(self, logger) -> Optional[Command]:
        text = self._stt.listen_once()    # 예: "1번에서 5번으로 옮겨줘"
        return self._parse(text, logger)

    def _parse(self, text: str, logger) -> Optional[Command]:
        # 슬롯 이름 추출 → SlotCommand / MoveToSlotCommand / TestZOffsetCommand 반환
        # 종료 의도 감지 시 None 반환
        ...
```

#### A-2. main()에서 한 줄 교체

[slot_runner.py:main](ur5_waypoint_controller/slot_runner.py)에서:

```python
# 현재
cmd = KeyboardCommandSource()

# STT로 교체
cmd = STTCommandSource(stt_engine=...)
```

다른 코드는 변경 없음. `slot_runner`의 main 루프가 `cmd.wait_for_command(...)` 결과를 보고 자동으로 알맞은 동작 분기.

### 방식 B — ROS 토픽 기반 (프로세스 분리, 권장 — 패키지에 기본 포함)

STT 노드를 **별도 ROS 노드**로 두고 `slot_runner`는 토픽으로 명령을 받는 구조. 장점:

- STT 라이브러리 의존성이 `slot_runner`에 끼지 않음
- STT 노드가 죽어도 `slot_runner`는 살아 있음 (디버깅 단순)
- 같은 토픽으로 STT/UI/스크립트/테스트 등 여러 명령 소스가 공존 가능

#### B-1. launch 인자로 활성화 (코드 변경 불필요)

```bash
# 토픽 모드
ros2 launch ur5_waypoint_controller slot_runner.launch.py command_source:=topic

# 토픽 이름 변경
ros2 launch ur5_waypoint_controller slot_runner.launch.py \
  command_source:=topic command_topic:=/my_voice_command
```

기본값은 `keyboard`. `topic`으로 띄우면 [`RosTopicCommandSource`](ur5_waypoint_controller/command_source.py)가 활성화되어 `/ur5_command` (`std_msgs/String`) 구독.

#### B-2. 명령 토픽 사양

| 토픽 | 메시지 | 역할 |
|------|-------|------|
| `/ur5_command` | `std_msgs/String` | 명령 문자열 (예: `"15"`, `"m1"`, `"z"`, `"q"`) — 키보드 입력과 동일 포맷 |

STT 노드는 인식 결과를 위 4가지 형식 문자열 중 하나로 정규화해서 토픽에 발행만 하면 됨. 자세한 통합 가이드는 [docs/ur5_waypoint/stt_integration.md](../../../../../docs/ur5_waypoint/stt_integration.md).

#### B-3. STT 노드 측 (다른 개발자가 작성) — 자연어 → 명령 문자열

```python
class STTPublisher(Node):
    def __init__(self):
        super().__init__("stt_publisher")
        self._pub = self.create_publisher(String, "/ur5_command", 10)
        # ... STT 엔진 초기화 ...

    def on_speech_recognized(self, text: str):
        normalized = self._normalize(text)   # "1번에서 5번으로" → "15"
        if normalized:
            self._pub.publish(String(data=normalized))
```

자연어 → 정규화 매핑 예시:

| 발화 | 결과 | slot_runner 동작 |
|------|------|-----------------|
| "1번에서 5번으로 옮겨줘" | `"15"` | pick_1 → place_1 |
| "1번 위치로 이동해" | `"m1"` | pick_1 자세로 이동 후 정지 |
| "위로 한번 띄워봐" | `"z"` | +z offset 검증 |
| "그만" / "종료" | `"q"` | 노드 종료 |

발행만 하면 `slot_runner`가 알아서 모션/그리퍼 처리. 자세한 가이드는 [docs/ur5_waypoint/stt_integration.md](../../../../../docs/ur5_waypoint/stt_integration.md).

---

## 슬롯 측정 도우미

펜던트 Free Drive로 그리퍼를 슬롯 위에 정확히 위치시킨 뒤, 한 명령으로 `slots.yaml`에 자동 기록:

```bash
ros2 run ur5_waypoint_controller capture_slot pick_1
ros2 run ur5_waypoint_controller capture_slot place_2
# ...
```

`/joint_states`의 alphabetical 순서를 자동으로 표준 순서로 재배열해서 yaml에 기록.

### `m` 명령 + capture_slot 결합 워크플로우 (재측정 시)

1. `slot_runner` 실행 중 `m1` 입력 → pick_1 측정 자세로 이동 후 정지
2. 펜던트에서 Free Drive 모드로 정확한 자세로 손으로 미세 조정
3. 별도 터미널에서 `ros2 run ur5_waypoint_controller capture_slot pick_1` → 새 측정값이 yaml에 기록됨
4. `colcon build --symlink-install --packages-select ur5_waypoint_controller` 후 slot_runner 재실행

### `approach_offset_m` 변경 시

approach 자세는 코드에 명시되지 않고 MoveIt이 슬롯 pose + z offset으로 매번 계산하므로, **슬롯 자세는 그대로 두고 yaml의 `approach_offset_m`만 갱신**하면 된다.

### Z 검증 (첫 실행 시 권장)

PICK_READY 도착 후 `z`를 한 번 눌러 base frame z+가 실제로 "위쪽"인지 확인. 위로 올라갔다 복귀하면 OK. 만약 아래로 내려가면 `approach_offset_m` 부호를 반대로 설정해야 함. PICK_READY 자세는 위/아래 모두 충돌 위험 없는 안전 자세이므로 검증에 적합.

---

## 노드 구조와 데이터 흐름

### Trajectory 개념

ROS에서 로봇 모션 명령의 표준 단위는 **trajectory** — "시간에 따라 6개 관절이 어디에 있어야 하는지"를 적어둔 시간표.

```
joint_names: [shoulder_pan, shoulder_lift, elbow, wrist_1, wrist_2, wrist_3]
points:
  - positions: [0,    -90,  90, -90, -90, 0]    time_from_start: 0.0s   ← 시작
  - positions: [10,   -83,  92, -100, -90, 10]  time_from_start: 1.0s
  - positions: [22,   -75,  96, -112, -90, 22]  time_from_start: 2.0s
  - positions: [35,   -67, 100, -125, -90, 35]  time_from_start: 4.0s   ← 도착
```

메시지 타입은 `trajectory_msgs/JointTrajectory`. ROS 표준이라 UR이든 KUKA든 Franka든 같은 형식 사용 → 로봇이 바뀌어도 application 코드는 그대로.

### 노드 다이어그램

```
                            ┌───────────────────────┐
                            │ STT / GUI / 키보드 등 │ (선택, 외부 명령 소스)
                            └──────────┬────────────┘
                                       │ /ur5_command (방식 B)
                                       ▼
┌──────────────────────────────────────────────────────────────────┐
│ slot_runner_node  (애플리케이션 — 명령 → 슬롯 시퀀스)              │
│   - command_source.wait_for_command()  → SlotCommand 등           │
│   - run_pick_place / move_to_slot / test_z_offset                 │
└──────┬──────────────────────────┬───────────────────────┬────────┘
       │ FollowJointTrajectory    │ /compute_fk /compute_ik│ /fg_command
       │ action                   │ /compute_cartesian_path│
       ▼                          ▼                        ▼
┌───────────────────┐    ┌──────────────────┐    ┌──────────────────┐
│ ur_control_node   │    │ MoveGroup        │    │ onrobot_node     │
│ (passthrough_     │    │ (ur_moveit_config│    │                  │
│  trajectory_ctrl) │    │  서비스 제공)    │    │                  │
└──────┬────────────┘    └──────────────────┘    └──────┬───────────┘
       │ RTDE                                           │ Modbus TCP
       ▼                                                ▼
   [UR5 컨트롤러]                                  [OnRobot 컴퓨트박스]
   ext_ctrl.urp                                    그리퍼 모터/센서
```

### 노드별 역할

#### `slot_runner` (애플리케이션, 본 패키지)

비즈니스 로직. 시퀀스 결정과 상위 제어.

- `CommandSource`로부터 명령 수신 (키보드 또는 STT/토픽)
- 슬롯 정의 로드 + 시퀀스 trajectory 생성
- `FollowJointTrajectory` 액션에 송출 + 완료 대기
- 그리퍼 명령 publish

#### `ur_control` (UR5 드라이버)

ROS와 UR 로봇 사이의 번역기.

- ROS → UR: trajectory를 UR controller로 전달 (passthrough 모드)
- UR → ROS: 현재 joint 각도/속도/토크를 `/joint_states`로 발행

#### `MoveGroup` (`ur_moveit_config`)

운동학 서비스 제공.

- `/compute_fk`: joint → TCP pose
- `/compute_ik`: pose → joint (seed 근처 해)
- `/compute_cartesian_path`: 두 pose 사이 카르테시안 직선 trajectory

#### `onrobot_driver` (그리퍼)

`/fg_command`(`FGCommand`) 토픽으로 받은 명령을 Modbus TCP로 그리퍼에 전달.

### Action 통신

`slot_runner` ↔ `ur_control` 사이는 **ROS Action** (`FollowJointTrajectory`). 비동기 + 진행/완료 신호 필요한 trajectory 실행에 적합.

| 통신 방식 | 비유 | 예시 |
|----------|------|------|
| Topic | 라디오 방송 | `/joint_states`, `/fg_command`, `/ur5_command` |
| Service | 동기 함수 호출 | `/compute_fk`, `/compute_ik` |
| Action | 비동기 작업 + 진행 + 완료 | trajectory 실행 |

### External Control 모드

UR을 ROS에서 제어하는 표준 방식. 펜던트의 작은 Polyscope 프로그램(`ext_ctrl.urp`)이 무한 루프로 ROS 명령을 받아 servo 이동.

요약: ROS = 두뇌, UR = servo motor.

> External Control 모드 중에 외부에서 별도 URScript를 끼워 넣으면 (`/urscript_interface/script_command` 토픽 등) `ext_ctrl.urp`가 강제 종료되고 RTDE 단절 → **protective stop**. 두 제어 채널을 동시에 쓰지 말 것.

### 컨트롤러 선택

`ur_control` 안의 컨트롤러 중 하나만 활성 (`initial_joint_controller` 인자).

| | `scaled_joint_trajectory_controller` | `passthrough_trajectory_controller` (권장) |
|---|---|---|
| 인터페이스 | `FollowJointTrajectory` | `FollowJointTrajectory` (동일) |
| 실행 방식 | ROS가 50ms마다 servoj 스트리밍 | trajectory를 UR에 통째로, UR이 자체 motion 실행 |
| 모터 부담 | trajectory 품질에 의존 | UR이 자체 최적화 |
| 외부 명령 충돌 | 큼 | 작음 |

비유: scaled = "내비게이션이 50m마다 핸들 각도를 알려줌", passthrough = "주소만 던져주고 운전사가 알아서 운전".

---

## 픽플레이스 시퀀스 흐름

```
HOME (8s, 고정 시간) → PICK_READY → gripper open
  │
  ▼  [입력 대기]
SlotCommand(source, target)
  │
  ▼
1. PICK_READY → src_above       ← move_pose_via_joint (IK + joint motion)
2. src_above  → src             ← move_cartesian (직선 하강, 단일 segment)
3. gripper close
4. src        → src_above       ← move_cartesian (직선 상승)
5. src_above  → tgt_above       ← move_pose_via_joint (IK + joint motion)
6. tgt_above  → tgt             ← move_cartesian (직선 하강)
7. gripper open
8. tgt        → tgt_above       ← move_cartesian (직선 상승)
9. tgt_above  → PICK_READY      ← move_single (joint motion)
  │
  ▼
gripper open → [입력 대기] → 반복
```

- `*_above` = 해당 슬롯 pose에 base frame z+ `approach_offset_m` 더한 위치 (별도 측정 불필요, MoveIt이 IK로 매번 계산)
- 큰 이동(1, 5, 9)은 joint motion → 부드럽고 빠름
- 픽/플레이스 직전 30mm(2, 4, 6, 8)은 cartesian 직선 → 정확한 수직 이동
- 떨림 방지를 위해 cartesian descent는 단일 segment trajectory로 압축 후 controller cubic 보간에 맡김

---

## 이동 메서드 ([slot_runner.py](ur5_waypoint_controller/slot_runner.py))

| 메서드 | 용도 | 인터페이스 |
|--------|------|-----------|
| `move_single(target_q, ...)` | HOME / PICK_READY / 슬롯 이동 (`m` 명령) / 큰 이동 후 PICK_READY 복귀 | `FollowJointTrajectory` 단일 segment, controller cubic 보간 |
| `move_pose_via_joint(pose, seed_joint, ...)` | 슬롯 사이 큰 이동 — pose의 IK를 seed 근처에서 풀고 joint motion | `/compute_ik` + `move_single` |
| `move_cartesian(pose, ..., velocity)` | 픽/플레이스 직전 직선 하강·상승 | `/compute_cartesian_path` (검증·IK용) + `move_single`로 단일 segment 송출 |
| `test_z_offset()` | +z 검증 (`z` 명령) | `move_cartesian` 두 번 (위로 → 복귀) |
| `move_to_slot(slot)` | `m` 명령 — 슬롯 자세로 직접 이동 | `move_single` |

`urscript_interface` 같은 UR 전용 채널은 사용하지 않음 (External Control 충돌로 protective stop 위험).

---

## 파라미터 레퍼런스

| 파라미터 | 기본값 | 설명 |
|----------|--------|------|
| `action_server` | `/passthrough_trajectory_controller/follow_joint_trajectory` | FollowJointTrajectory 액션 서버 |
| `slots_yaml` | 패키지 share/config/slots.yaml | 슬롯 정의 YAML 경로 |
| `command_source` | `keyboard` | 명령 소스: `keyboard` (단말 raw key) 또는 `topic` (`/ur5_command` 구독, STT 통합용) |
| `command_topic` | `/ur5_command` | `command_source=topic`일 때 구독할 토픽 (`std_msgs/String`) |
| `gripper_open_diameter` | `38.5` | 그리퍼 open 외부 폭 (mm) |
| `gripper_close_diameter` | `28.2` | 그리퍼 close 외부 폭 (mm) |
| `gripper_force` | `20.0` | 파지 힘 (N). 2FG7 펌웨어 상한 20N |
| `gripper_wait` | `2.0` | 그리퍼 동작 완료 대기 (초) |
| `cartesian_step_m` | `0.005` | compute_cartesian_path 보간 간격 (m) |
| `cartesian_jump_thresh` | `5.0` | IK 분기 점프 제한 (0이면 비활성) |
| `transit_velocity_m_s` | `0.20` | 큰 이동 cartesian 속도 (m/s, 현재 joint motion이라 사용 안 함) |
| `approach_velocity_m_s` | `0.05` | 픽/플레이스 직전 30mm 하강·상승 속도 (m/s) |
| `cartesian_min_seg_sec` | `1.0` | segment 최소 시간 — 가속/감속이 시각적으로 보이도록 |

> 그리퍼 폭 정확도는 펌웨어 캘리브레이션 상태에 따라 달라진다 — 자세한 내용은 [docs/onrobot_gripper/onrobot_2fg7_guide.md](../../../../../docs/onrobot_gripper/onrobot_2fg7_guide.md) 참조.

코드 내 모션 상수 ([slot_runner.py](ur5_waypoint_controller/slot_runner.py)):

| 상수 | 기본값 | 설명 |
|------|--------|------|
| `MAX_JOINT_VELOCITY` | `45°/s` | 큰 이동 joint 최대 속도 |
| `INITIAL_MAX_VELOCITY` | `25°/s` | HOME / PICK_READY / 슬롯 이동 속도 (보수적) |
| `MIN_SEGMENT_TIME` | `2.0s` | joint motion segment 최소 시간 |

> **펜던트 speed slider 권장**: 50% 유지. 코드 속도 기준으로 튜닝 후 익숙해지면 100%로 올리고 코드 값을 조정.

---

## 빌드

```bash
cd omni_kit
colcon build --symlink-install --packages-select ur5_waypoint_controller
source install/setup.bash
```

전체 워크스페이스 (외부 의존성 포함) 빌드:

```bash
cd omni_kit
colcon build --symlink-install
```

의존성: `rclpy`, `control_msgs`, `trajectory_msgs`, `builtin_interfaces`, `geometry_msgs`, `sensor_msgs`, `moveit_msgs`, `python3-yaml`, `onrobot_msgs`.
