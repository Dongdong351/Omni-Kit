# UR5 slot_runner — STT(음성 명령) 통합 가이드

> 대상: 음성 인식 노드를 만들어 `slot_runner`에 명령을 보내고 싶은 개발자
> 본 패키지: [omni_kit/src/robots/ur5/ur5_waypoint_controller/](../../omni_kit/src/robots/ur5/ur5_waypoint_controller/)
> 패키지 README: [README.md](../../omni_kit/src/robots/ur5/ur5_waypoint_controller/README.md) (전체 동작 흐름 / 파라미터 등)

---

## 1. 시스템 개요 (1분 요약)

`slot_runner`는 펜던트로 미리 측정한 8개 슬롯(pick 4 + place 4) 사이를 픽 & 플레이스하는 ROS2 노드입니다. **이 노드는 명령을 받기만 하면 모션 / IK / 그리퍼 제어를 모두 알아서** 처리합니다.

```
┌────────────────────┐
│ STT 노드 (당신)    │  음성 → 정규화된 명령 문자열
└─────────┬──────────┘
          │ /ur5_command  (std_msgs/String)   ← 권장 통합 지점
          ▼
┌────────────────────┐
│ slot_runner        │  슬롯 정의 / IK / 카르테시안 / 그리퍼 제어 모두 처리
│ (이 패키지)        │
└─────────┬──────────┘
          │ FollowJointTrajectory 액션 + /fg_command 토픽
          ▼
   UR5 + 그리퍼 (실제 동작)
```

STT 측에서 신경 써야 할 것은 **"음성 → 정해진 형식의 명령 문자열로 변환해서 토픽에 발행"** 단 한 가지뿐입니다.

---

## 2. 통합 방식 두 가지 — B 권장

### 방식 A: Python 클래스 교체 (간단, 같은 프로세스)
- `CommandSource` 추상 클래스를 상속해서 `STTCommandSource` 구현
- `slot_runner.py:main()`의 한 줄(`cmd = KeyboardCommandSource()`)을 교체
- STT 라이브러리가 `slot_runner` 프로세스에 끼임
- 빠르게 prototype할 때 적합

### 방식 B: ROS 토픽 기반 (분리, 권장)
- STT가 **별도 ROS 노드**로 동작
- 정규화된 명령 문자열을 `/ur5_command` (`std_msgs/String`) 토픽에 발행
- `slot_runner`는 그 토픽을 구독하는 `RosTopicCommandSource` 사용
- **장점**:
  - STT 라이브러리(Whisper / Vosk / Anthropic API 등) 의존성이 `slot_runner`에 안 끼임
  - STT 노드가 죽거나 재시작해도 `slot_runner`는 살아 있음
  - 같은 토픽으로 GUI / 스크립트 / 테스트 등 여러 명령 소스 공존 가능
  - 다른 사람이 만든 노드와 결합 자연스러움

→ **이후 본 가이드는 방식 B 기준**으로 설명. 방식 A 코드 예시도 README에 있음.

---

## 3. 명령 문자열 포맷 (STT가 발행해야 할 것)

토픽: `/ur5_command`
메시지 타입: `std_msgs/String`

발행 가능한 문자열 형식 4가지:

### 3-1. `<source><target>` — 픽 & 플레이스
두 자리 숫자. source 슬롯에서 잡아 target 슬롯에 놓기.

| 문자열 | 의미 |
|--------|------|
| `"15"` | pick_1 → place_1 |
| `"53"` | place_1 → pick_3 |
| `"82"` | place_4 → pick_2 |
| `"34"` | pick_3 → pick_4 (pick끼리 옮기기) |
| `"67"` | place_2 → place_3 (place끼리 옮기기) |

> 같은 키 두 번(`"11"`, `"55"` 등)은 source와 target이 같아 무시됩니다.

### 3-2. `m<slot>` — 슬롯으로 이동·정지 (측정·조정용)
`m` + 슬롯 키 한 자리.

| 문자열 | 의미 |
|--------|------|
| `"m1"` | pick_1 자세로 이동 후 정지 |
| `"m6"` | place_2 자세로 이동 후 정지 |

`m` 명령은 그리퍼를 작동시키지 않고 그 자세로 가서 멈춥니다. 사용자가 펜던트 Free Drive로 자세를 조정하거나 위치를 시각 검증할 때 사용.

### 3-3. `z` — Z+ offset 검증
`"z"` 또는 `"Z"`. 현재 위치에서 base frame z+ 방향으로 30mm 이동했다 복귀. 안전 검증용 (보통 첫 실행 후 한 번 쓰임).

### 3-4. `q` — 종료
`"q"` 또는 `"quit"`. slot_runner 노드 종료.

---

## 4. 슬롯 키 매핑 (외워둘 것)

| 키 | 슬롯 이름 | 의미 |
|----|----------|------|
| `1` | `pick_1` | 픽업 위치 1 |
| `2` | `pick_2` | 픽업 위치 2 |
| `3` | `pick_3` | 픽업 위치 3 |
| `4` | `pick_4` | 픽업 위치 4 |
| `5` | `place_1` | 놓는 위치 1 |
| `6` | `place_2` | 놓는 위치 2 |
| `7` | `place_3` | 놓는 위치 3 |
| `8` | `place_4` | 놓는 위치 4 |

`pick_1~4`는 보통 물체가 놓여 있을 슬롯, `place_1~4`는 옮길 자리. 단 `slot_runner`는 양방향 자유 — 어느 슬롯에서든 어느 슬롯으로든 옮길 수 있으므로 STT는 단지 "어디에서 어디로"만 변환하면 됩니다.

---

## 5. 자연어 → 명령 문자열 변환 가이드

STT가 인식한 한국어/영어 문장을 위 4가지 포맷 중 하나로 정규화하면 됩니다.

| 발화 | 정규화 결과 | 동작 |
|------|------------|------|
| "1번에서 5번으로 옮겨줘" | `"15"` | pick_1 → place_1 |
| "픽3에서 픽1로" | `"31"` | pick_3 → pick_1 |
| "플레이스1을 픽3으로 다시 가져와" | `"53"` | place_1 → pick_3 |
| "1번 위치로 이동해" | `"m1"` | pick_1 자세로 이동 |
| "6번 자리로 가" | `"m6"` | place_2 자세로 이동 |
| "위로 한번 띄워봐" / "z 테스트" | `"z"` | +z offset 검증 |
| "종료" / "그만" / "stop" | `"q"` | 노드 종료 |

> 자연어 파서는 STT 측에서 자유롭게 구현. 복잡한 발화도 결국 위 표 4가지 중 하나로 떨어지면 됩니다.

### 권장 정규화 절차

1. 음성 → 텍스트 (Whisper / Anthropic / Vosk 등)
2. 텍스트에서 슬롯 번호 / 의도(픽플레이스 / 이동 / 테스트 / 종료) 추출
3. 정규화된 문자열을 `/ur5_command`에 발행
4. **잘못된 형식이거나 의도 파악 실패 시: 발행하지 말고 STT 측에서 사용자에게 재질문**

---

## 6. 통합 코드 예시

### 6-1. STT 노드 (당신이 만들 것)

```python
import rclpy
from rclpy.node import Node
from std_msgs.msg import String


class STTPublisher(Node):
    def __init__(self):
        super().__init__("stt_publisher")
        self._pub = self.create_publisher(String, "/ur5_command", 10)
        # ... STT 엔진 초기화 (Whisper / Anthropic / Vosk 등) ...

    def on_speech_recognized(self, text: str):
        """음성 인식 결과(text)를 받아 정규화 후 발행."""
        normalized = self._normalize(text)
        if normalized is None:
            self.get_logger().warn(f"파싱 실패 (사용자에게 재질문 권장): {text!r}")
            return
        self._pub.publish(String(data=normalized))
        self.get_logger().info(f"명령 발행: {normalized}")

    @staticmethod
    def _normalize(text: str):
        """자연어 → 정규화 문자열. 본 함수가 이 통합의 핵심."""
        # 예시 구현:
        text_low = text.strip().lower()

        # 종료 의도
        if any(kw in text_low for kw in ("종료", "그만", "stop", "quit")):
            return "q"

        # Z 테스트
        if "z" in text_low or "지" in text or "테스트" in text:
            return "z"

        # 슬롯 번호 추출 (예: "1번", "픽1", "place3")
        slot_keys = _extract_slot_keys(text_low)   # 사용자 구현
        if "이동" in text_low or "가" in text_low:
            if len(slot_keys) >= 1:
                return f"m{slot_keys[0]}"
        if len(slot_keys) >= 2:
            return f"{slot_keys[0]}{slot_keys[1]}"
        return None
```

### 6-2. slot_runner 측에서 받는 코드 — 이미 패키지에 포함됨

[command_source.py](../../omni_kit/src/robots/ur5/ur5_waypoint_controller/ur5_waypoint_controller/command_source.py)에 `RosTopicCommandSource`가 포함되어 있습니다. launch 인자 한 줄로 키보드 ↔ 토픽 전환:

```bash
# 토픽 모드 (STT 통합용)
ros2 launch ur5_waypoint_controller slot_runner.launch.py command_source:=topic

# 토픽 이름 변경
ros2 launch ur5_waypoint_controller slot_runner.launch.py \
  command_source:=topic command_topic:=/my_voice_command
```

기본값은 `keyboard`. `topic`으로 띄우면 `/ur5_command` (`std_msgs/String`)을 구독.

---

## 7. 실행 순서 (전체 시스템)

```bash
# 터미널 1: UR5 드라이버
ros2 launch ur_robot_driver ur_control.launch.py \
  ur_type:=ur5 robot_ip:=192.168.1.11 launch_rviz:=true \
  initial_joint_controller:=passthrough_trajectory_controller

# 터미널 2: 그리퍼
ros2 launch onrobot_driver onrobot.launch.py gripper_type:=2fg7

# 터미널 3: MoveIt2 (IK / cartesian path 서비스)
ros2 launch ur_moveit_config ur_moveit.launch.py ur_type:=ur5

# 터미널 4: slot_runner (토픽 명령 모드)
ros2 launch ur5_waypoint_controller slot_runner.launch.py command_source:=topic

# 터미널 5: 당신의 STT 노드
ros2 run <your_stt_package> stt_publisher
```

`command_source` 기본값은 `keyboard`. `topic`으로 바꾸면 `/ur5_command` 토픽 구독 모드로 동작. 두 launch 인자 사용 가능:
- `command_source:=keyboard` (기본) — 단말 raw key 입력
- `command_source:=topic` — `std_msgs/String` 토픽 구독
- `command_topic:=/ur5_command` — 구독 토픽 이름 변경 가능

---

## 8. 시스템 내부 구조 (참고용)

STT 통합에는 직접 필요 없지만 시스템 이해에 도움. 자세한 내용은 [control_architecture.md](control_architecture.md) 참조 — ROS+MoveIt이 IK·궤적을 미리 풀이해서 joint 시퀀스로 만든 뒤 UR 컨트롤러에 넘기는 구조 설명.

### `"15"` (pick_1 → place_1) 명령 수신 시 흐름 요약

```
1. 시작점이 슬롯 자세이면 → 그 위치로 cartesian ascent (안전)
2. pick_1_above로 joint motion           (큰 이동, MoveIt IK 풀이)
3. pick_1으로 cartesian descent           (직선 하강)
4. 그리퍼 close
5. pick_1_above로 cartesian ascent        (직선 상승)
6. place_1_above로 joint motion           (큰 이동)
7. place_1으로 cartesian descent          (직선 하강)
8. 그리퍼 open
9. place_1_above로 cartesian ascent
10. PICK_READY로 joint motion
```

각 슬롯 위(`*_above`)는 **별도 측정 안 함** — 슬롯 pose에 base frame z+ 30mm 더한 위치를 MoveIt이 매번 IK로 풀이.

### STT 통합 관점에서

STT 측은 이 모든 모션 디테일을 **신경 쓰지 않아도 됨**:
- "어느 슬롯 → 어느 슬롯" 의도만 정규화 문자열로 발행하면 끝
- 안전 / 모터 부담 / IK 분기 / cartesian 직선 모두 `slot_runner`가 처리

---

## 9. 자주 묻는 질문 / 실패 시나리오

### Q. STT 노드가 잘못된 형식의 문자열을 발행하면?
A. `slot_runner`의 `RosTopicCommandSource._parse`가 `None`을 반환하고 무시. 로그에 `파싱 실패: <text>` 경고. 모터는 움직이지 않음.

### Q. 같은 명령을 두 번 빠르게 발행하면?
A. `slot_runner`는 한 번에 하나씩 처리(blocking). 큐에 쌓여 순차 실행됩니다. 두 번째 명령이 들어오는 시점에 이미 첫 번째가 진행 중이면 큐에 들어감.

### Q. slot_runner가 멈춘 상태에서 명령을 보내면?
A. 토픽 발행 자체는 성공하지만 처리할 노드가 없어 무시됨. STT 측에서 `slot_runner` 노드가 살아있는지 (예: `/joint_states` 수신) 확인 후 발행 권장.

### Q. STT가 잘못된 슬롯을 발화하면? (예: "9번으로 가")
A. 정규화 단계에서 STT 측이 거부 → 사용자 재질문. 만약 그래도 무시되어 발행됐다면 `slot_runner`가 `잘못된 입력` 로그 + 무시.

### Q. 픽 & 플레이스 도중 사용자가 종료(`q`)를 발화하면?
A. 현재 동작 중인 trajectory는 끝까지 실행되고, 직후 슬롯 시퀀스가 abort되어 노드 종료. 즉시 정지 필요 시 펜던트의 e-stop 사용.

### Q. STT 결과를 어떻게 검증하지? (잘못 인식 가능성)
A. STT 측에서 confidence threshold + 사용자에게 "1번에서 5번으로 옮길까요? 네/아니요" 식 재확인을 권장. 한 번 발행하면 로봇이 즉시 움직이므로 안전 위해 confirm 단계 필요.

---

## 10. STT 측 통합 체크리스트

- [ ] ROS2 노드 작성 (`std_msgs/String` publisher, 토픽 `/ur5_command`)
- [ ] 음성 인식 엔진 연결 (Whisper, Vosk, Anthropic API 등 자유 선택)
- [ ] 자연어 → 정규화 문자열 변환 함수 작성 (위 표 5절 참조)
- [ ] confidence threshold + 사용자 confirm 단계 (안전 위해 권장)
- [ ] 잘못된 형식 / 의도 파악 실패 시 재질문 로직
- [ ] 종료 명령 처리 (`q` 발행)
- [ ] 테스트 — 키보드 명령(`KeyboardCommandSource`)과 동일한 동작 확인

---

## 부록 A — RosTopicCommandSource 구현 (참고용)

이미 [command_source.py](../../omni_kit/src/robots/ur5/ur5_waypoint_controller/ur5_waypoint_controller/command_source.py)에 포함되어 있는 클래스의 핵심 코드. 외부에서 어떻게 동작하는지 이해하는 용도.

```python
# command_source.py에 추가될 코드
import threading
from queue import Queue, Empty
from std_msgs.msg import String


class RosTopicCommandSource(CommandSource):
    """/ur5_command (std_msgs/String) 토픽 구독.
    문자열 포맷은 KeyboardCommandSource와 동일: "<src><tgt>", "m<slot>", "z", "q"."""

    def __init__(self, node, topic: str = "/ur5_command"):
        self._node = node
        self._queue: Queue = Queue()
        node.create_subscription(String, topic, self._on_msg, 10)

    def _on_msg(self, msg: String):
        text = msg.data.strip().lower()
        self._queue.put(text)

    def wait_for_command(self, logger) -> Optional[Command]:
        logger.info(f"명령 토픽 대기 중: /ur5_command")
        while True:
            try:
                text = self._queue.get(timeout=0.2)
            except Empty:
                # 노드가 spin하지 않으면 토픽 콜백이 안 올 수 있음 — main 루프에서 spin 필요
                continue

            if text in ("q", "quit"):
                return None
            cmd = self._parse(text, logger)
            if cmd is not None:
                return cmd

    @staticmethod
    def _parse(text: str, logger) -> Optional[Command]:
        if text == "z":
            return TestZOffsetCommand()
        if len(text) == 2 and text[0] == "m" and text[1] in SLOT_KEY_MAP:
            return MoveToSlotCommand(slot=SLOT_KEY_MAP[text[1]])
        if len(text) == 2 and text[0] in SLOT_KEY_MAP and text[1] in SLOT_KEY_MAP:
            if text[0] == text[1]:
                logger.warn(f"source==target: {text!r}")
                return None
            return SlotCommand(source=SLOT_KEY_MAP[text[0]],
                               target=SLOT_KEY_MAP[text[1]])
        logger.warn(f"파싱 실패: {text!r}")
        return None
```

`slot_runner.py:main()`에 launch 인자로 분기:

```python
def main():
    rclpy.init()
    node = SlotRunner()

    # launch 인자로 명령 소스 선택 (추후 추가 예정)
    src_param = node.declare_parameter("command_source", "keyboard").value
    if src_param == "topic":
        cmd = RosTopicCommandSource(node)
    else:
        cmd = KeyboardCommandSource()

    # ... 기존 main 로직 ...
```

이렇게 추가되면 launch 인자 한 줄로 키보드 ↔ STT 토픽 전환 가능:
```bash
ros2 launch ur5_waypoint_controller slot_runner.launch.py command_source:=topic
```

---

## 11. 연락 / 질문

- 이 통합 가이드 / `slot_runner` 동작 관련: 본 패키지 작성자
- 본 패키지 README: [omni_kit/src/robots/ur5/ur5_waypoint_controller/README.md](../../omni_kit/src/robots/ur5/ur5_waypoint_controller/README.md)
- 작업 진행 메모: [next_steps.md](next_steps.md)

진행하다가 막히는 부분 있으면 패키지 README의 "노드 구조와 데이터 흐름" 섹션 참조 권장.
