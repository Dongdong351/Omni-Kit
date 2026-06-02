# OnRobot 2FG7 그리퍼 사용 가이드

UR5 CB3 + ROS2 Humble 환경 기준.
OnRobot 드라이버는 `omni_kit/src/external/`에 통합되어 단일 워크스페이스(`omni_kit`)로 빌드된다.

> 단위·범위 정보는 드라이버 소스([`fg2_driver.cpp`](../../omni_kit/src/external/OnRobot_ROS2/onrobot_ros2_ws/src/onrobot_driver/src/fg2_driver.cpp), [`fg2_driver.hpp`](../../omni_kit/src/external/OnRobot_ROS2/onrobot_ros2_ws/src/onrobot_driver/include/onrobot_driver/fg2_driver.hpp))와 실측을 기준으로 작성됨. OnRobot 일반 카탈로그 수치(140N, 14~72mm 등)는 다른 모델/구성 기준이라 2FG7에는 그대로 적용되지 않는다.

---

## 빠른 시작

### 환경 설정

```bash
source omni_kit/install/setup.bash
```

### 드라이버 실행

```bash
ros2 launch onrobot_driver onrobot.launch.py gripper_type:=2fg7
```

### 동작 테스트

```bash
# open (50mm 외부 폭)
ros2 topic pub --once /fg_command onrobot_msgs/msg/FGCommand \
  "{command: 1, target_diameter: 50.0, target_force: 20.0}"

# close (30mm 외부 폭)
ros2 topic pub --once /fg_command onrobot_msgs/msg/FGCommand \
  "{command: 1, target_diameter: 30.0, target_force: 20.0}"
```

> `target_force` 상한은 **20N** (모델별 클램프). 100을 넣어도 펌웨어가 20으로 자른다.

---

## 2FG7 사양 (드라이버 기준)

| 항목 | 값 | 비고 |
|------|----|----|
| 파지 방식 | 평행 2-finger 전동 | External / Internal grip |
| 명령 가능 폭 (드라이버 클램프) | 0 ~ 70mm | `fg2_driver.cpp` 내 `max_width_=70` |
| 실제 가능 범위 | `min_diameter` ~ `max_diameter` (status 토픽) | 부착 핑거팁에 따라 변동 (예: 23~61mm) |
| 최대 파지력 | **20N** | `fg2_driver.cpp` 내 `max_force_=20` |
| 반복 정밀도 | ±0.1mm | OnRobot 공식 |
| 통신 | Modbus TCP (UR Tool I/O) | UR 드라이버가 먼저 실행되어야 통신 가능 |

---

## 단위 / `target_diameter` 의미

`target_diameter`는 **mm 단위**이고, 드라이버는 항상 **External grip 모드**(`CMD_GRIP_EXTERNAL = 0x0001`)로 명령을 보낸다.

| 명령 / 보고값 | 의미 |
|--------------|------|
| `target_diameter` (명령) | 펌웨어가 인식하는 외부 파지 폭 (mm) |
| `raw_diameter` (status) | 펌웨어가 보고하는 현재 외부 폭 (mm) — 캘리브레이션 안 된 경우 실제 손가락 안쪽 폭과 차이 발생 |
| `diameter_with_offset` (status) | 핑거팁 길이/오프셋을 반영한 실측 안쪽 폭 (mm) — `calibrated: true` 일 때만 유효 |

**실측 예 (캘리브레이션 미수행 / 핑거팁 부착)**:
- `target_diameter: 30.0` → `raw_diameter: 29.9mm` (펌웨어 OK)
- 캘리퍼 측정 안쪽 폭: **40mm** (핑거팁 두께 ~10mm 반영)

→ "내가 지정한 값 = 실제 안쪽 폭"으로 만들려면 펌웨어 캘리브레이션이 선행되어야 한다 (다음 섹션 참조).

---

## 캘리브레이션 / 핑거팁 설정 (정확도 핵심)

`/fg_status`에서 다음을 먼저 확인:

```bash
ros2 topic echo /fg_status --once
```

| 필드 | 미캘리브레이션 상태 | 캘리브레이션 후 |
|------|-----|-----|
| `calibrated` | `false` | `true` |
| `fingertip_offset` | `0.0` | 핑거팁 한쪽 두께 (mm) |
| `finger_length` | `0.0` | 핑거 길이 (mm) |
| `finger_position` | `0` | 1, 2, 3 중 하나 |
| `diameter_with_offset` | `0.0` | 실측 안쪽 폭 (mm) |
| `min_diameter` / `max_diameter` | 펌웨어 기본값 | 핑거팁 반영 범위 |

### 절차 (Polyscope3 / URCap)

1. UR 펜던트(Polyscope3)에서 **Installation → URCaps → OnRobot 2FG7** 메뉴 진입
2. **Calibrate** 실행 (그리퍼가 풀 스트로크 자가 점검)
3. **Fingertip type / length / position**를 실제 부착 상태에 맞게 등록
4. 변경 적용 후 ROS 측에서 `ros2 topic echo /fg_status`로 `calibrated: true` 와 `fingertip_offset > 0` 확인
5. 같은 명령(예: `target_diameter: 30.0`)이 실측 안쪽 폭 30mm와 일치하는지 캘리퍼로 검증

### 임시 보정 (캘리브레이션 미수행 시)

ROS 단에서 일정 오프셋을 빼서 보낸다:

```python
# 측정으로 확인된 양쪽 핑거팁 두께 합 (mm)
FINGERTIP_OFFSET_MM = 10.0

def grip(desired_inner_width_mm: float, force_n: float = 20.0):
    msg.target_diameter = desired_inner_width_mm - FINGERTIP_OFFSET_MM
    ...
```

> 핑거팁이 비대칭이거나 부착이 바뀌면 보정값도 바뀐다. 정공법은 항상 펌웨어 캘리브레이션.

---

## 토픽 레퍼런스

### 명령 토픽: `/fg_command`

메시지 타입: `onrobot_msgs/msg/FGCommand`

| 필드 | 타입 | 설명 |
|------|------|------|
| `command` | uint8 | `1` = GRIP, `3` = STOP (그 외는 무시) |
| `target_diameter` | float32 | 외부 파지 폭 (mm). 0~70 범위로 클램프 |
| `target_force` | float32 | 파지 힘 (N). **0~20 범위로 클램프** |
| `grip_type` | uint8 | **2FG 드라이버에서 무시됨** — 항상 External grip 사용 |

> `FGCommand.msg`의 주석에는 `target_force`가 percentage로 적혀있으나 드라이버 구현은 N 단위. 메시지 주석이 잘못된 것이고 드라이버 코드가 정답이다.

### 상태 토픽: `/fg_status`

```bash
ros2 topic echo /fg_status
```

| 필드 | 단위 | 설명 |
|------|------|------|
| `busy` | bool | 동작 중 여부 |
| `grip_detected` | bool | 물체 파지 감지 여부 |
| `force_grip_detected` | bool | 2FG에서는 `grip_detected`와 동일 |
| `calibrated` | bool | 펌웨어 캘리브레이션 여부 |
| `raw_diameter` | mm | 펌웨어 기준 외부 폭 (보정 전) |
| `diameter_with_offset` | mm | 핑거팁 보정된 안쪽 폭 (캘리브레이션 시) |
| `force_applied` | N | 현재 가해지는 힘 (정지 상태에서 65530 같은 값은 uint16 음수 표시 — 정상) |
| `fingertip_offset` / `finger_length` / `finger_position` | mm / mm / int | 등록된 핑거팁 정보 |
| `min_diameter` / `max_diameter` | mm | 현재 핑거팁 기준 동작 범위 |

---

## Python 연동 예제

### 기본 사용

```python
from onrobot_msgs.msg import FGCommand

self.gripper_pub = self.create_publisher(FGCommand, "/fg_command", 10)

def gripper_send(self, diameter_mm: float, force_n: float = 20.0):
    msg = FGCommand()
    msg.command = 1
    msg.target_diameter = diameter_mm   # 외부 폭 (캘리브레이션 후엔 안쪽 폭과 일치)
    msg.target_force = force_n          # 0~20N
    self.gripper_pub.publish(msg)
```

### 파지 완료 대기 (상태 구독)

```python
import time
from onrobot_msgs.msg import FGCommand, FGStatus

class GripperNode(Node):
    def __init__(self):
        super().__init__("gripper_node")
        self._pub = self.create_publisher(FGCommand, "/fg_command", 10)
        self._status = None
        self.create_subscription(FGStatus, "/fg_status", self._on_status, 10)

    def _on_status(self, msg):
        self._status = msg

    def grip(self, diameter_mm: float, force_n: float = 20.0, timeout: float = 5.0):
        msg = FGCommand()
        msg.command = 1
        msg.target_diameter = diameter_mm
        msg.target_force = force_n
        self._pub.publish(msg)

        deadline = time.time() + timeout
        while time.time() < deadline:
            rclpy.spin_once(self, timeout_sec=0.05)
            if self._status and not self._status.busy:
                return True
        self.get_logger().warn("Gripper timeout")
        return False
```

### ur5_waypoint_controller에서의 사용 방식

`waypoint_mover.py`는 `time.sleep(gripper_wait)`으로 고정 대기한다.
상태 토픽 `busy` 폴링으로 교체하면 더 정확하게 동작한다.

```python
# 현재 (고정 대기)
time.sleep(self._gripper_wait)

# 개선: busy 해제 대기
def _wait_gripper(self, timeout=5.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        rclpy.spin_once(self, timeout_sec=0.05)
        if self._gripper_status and not self._gripper_status.busy:
            return
```

---

## 파라미터 튜닝 가이드

### target_diameter

캘리브레이션 후 기준. 물체 직경보다 **2~5mm 작게** 설정하면 적절한 파지력이 나온다.

```
물체 직경 35mm → target_diameter: 30~33mm
```

캘리브레이션 전이라면 위 보정 오프셋(예: 10mm)을 추가로 빼야 한다.

### target_force (2FG7 한정)

| 물체 종류 | 권장 힘 |
|-----------|---------|
| 매우 가벼운 / 변형 가능 (스펀지, 박스) | 3~7N |
| 일반 플라스틱 / 가벼운 부품 | 7~12N |
| 단단한 / 약간 무거운 부품 | 12~20N |
| 최대 (펌웨어 클램프) | 20N |

> **2FG7 펌웨어는 20N에서 클램프**한다. 더 큰 파지력이 필요하면 2FG14 또는 RG2/RG6 모델 검토.

힘이 너무 크면 물체 변형, 너무 작으면 낙하 위험. **낮게 시작해서 올리는 방식**으로 튜닝.

### gripper_wait (ur5_waypoint_controller 파라미터)

2FG7의 평균 동작 시간:
- open: ~0.5~1.0초
- close (물체 파지): ~0.5~1.5초 (물체 위치에 따라 다름)

기본값 `2.0`초는 충분한 마진이다. 빠른 사이클이 필요하면 `1.0`으로 낮추거나, 위의 `busy` 폴링으로 교체.

---

## 런치 파라미터

```bash
ros2 launch onrobot_driver onrobot.launch.py \
  gripper_type:=2fg7 \
  robot_ip:=192.168.1.1    # 기본값. 변경 시 명시
```

---

## 디버깅

```bash
# 상태 모니터링
ros2 topic echo /fg_status

# 단발 확인
ros2 topic echo /fg_status --once

# 명령 수신 확인
ros2 topic echo /fg_command

# 토픽 주기 확인
ros2 topic hz /fg_status

# 노드 파라미터 목록
ros2 param list /onrobot_node
```

명령과 실측이 어긋날 때 점검 순서:
1. `calibrated: true` 인가? → false면 펌웨어 캘리브레이션 선행
2. `fingertip_offset`이 부착된 핑거팁과 일치하는가?
3. `min_diameter`/`max_diameter`가 합리적 범위인가? (예: 23~61mm)
4. `target_force`를 20 이하로 보내고 있는가?

---

## 주의사항

- 드라이버 실행 직후 첫 명령은 **1~2초 지연** 후 보낼 것 (초기화 시간)
- `target_diameter`가 현재 폭보다 크면 open, 작으면 close 방향으로 동작
- 물체 없이 close 명령 시 `min_diameter`까지 닫힘 — 손가락/핑거팁 충돌 주의
- UR Tool I/O 커넥터를 통해 전원 공급되므로 **UR 드라이버가 먼저 실행되어야** 통신 가능
- `target_force > 20`은 무의미 (펌웨어 클램프). 메시지 주석에 percentage라 적힌 건 오기.
- `grip_type` 필드는 2FG에서 무시됨 (항상 External grip)
