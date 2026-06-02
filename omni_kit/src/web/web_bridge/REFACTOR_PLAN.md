# web_bridge 리팩토링 계획 (R1~R8)

> 이 문서는 **다음 세션이 즉시 시작**할 수 있도록 추천 구조 + 단계별 plan을 보존한다.
> 작성 시점: 2026-05-11.

## Context

`web_bridge/node.py`가 ~750줄로 비대. 한 클래스(`WebBridgeNode`)에 라우팅 + ROS 연결 + state 캐싱 + publish + handler가 모두 들어있어 도메인 경계(ROBOT/GRIPPER/JOB)가 흐림. 객체지향 분리 + 도메인별 handler로 재구성.

**핵심 목표**:
- node.py를 ~120줄 조립자로 축소
- ROBOT/GRIPPER/JOB 도메인별 handler 클래스 분리
- 각 handler가 mock으로 단위 테스트 가능
- 회귀 zero (49 PASS + smoke 12 PASS 유지)

## 추천 구조

```
web_bridge/
├── __init__.py
├── envelope.py              ⭐기존 — make/parse/MessageIdCache/validate_cmd
├── node.py                  🆕 조립자 (~120줄)
├── mqtt_link.py             🆕 MqttLink — paho client + LWT + subscribe
├── state_cache.py           🆕 StateCache — ROS topic 캐싱 + 전이 콜백
├── event_publisher.py       🆕 EventPublisher — evt/* publish + retain 정책
├── geometry.py              🆕 quaternion→RPY 변환
└── handlers/                🆕 도메인별
    ├── __init__.py
    ├── base.py              # BaseHandler ABC
    ├── robot.py             # RobotHandler — cmd/stop, cmd/move, cmd/freedrive
    ├── gripper.py           # GripperHandler — cmd/gripper (C1 placeholder)
    └── job.py               # JobHandler — cmd/execute_job (backend 협의 대기)
```

## 의존성 그래프

```
                  ┌──────────────────┐
                  │  WebBridgeNode   │  ← rclpy.Node, 조립만
                  │   (node.py)      │
                  └────────┬─────────┘
                           │ 생성 + 연결
        ┌──────────────────┼──────────────────┐
        ▼                  ▼                  ▼
  ┌───────────┐     ┌───────────┐     ┌──────────────┐
  │ MqttLink  │     │StateCache │     │EventPublisher│
  │ paho      │     │ROS sub들  │     │ envelope+pub │
  └──────┬────┘     └─────┬─────┘     └──────┬───────┘
         │                │                  │
         │ publish        │ read state       │ publish via mqtt
         └────────────────┴──────────────────┘
                          │
                          ▼
                ┌─────────────────────┐
                │  Handlers           │
                │ ┌─────────────────┐ │
                │ │ RobotHandler    │ │  ← cmd/stop, cmd/move, cmd/freedrive
                │ │  + ROS clients  │ │
                │ ├─────────────────┤ │
                │ │ GripperHandler  │ │  ← cmd/gripper (C1)
                │ ├─────────────────┤ │
                │ │ JobHandler      │ │  ← JOB-006 (backend 협의 대기)
                │ └─────────────────┘ │
                └─────────────────────┘
```

## 클래스 인터페이스

### `MqttLink` (~80줄)
```python
class MqttLink:
    """paho-mqtt 래퍼. publish + subscribe + LWT만 책임."""
    def __init__(
        self, host: str, port: int, client_id: str,
        lwt_topic: str, lwt_payload: bytes,
        on_connect_evt: Callable, on_message: Callable,
        keepalive: int = 30, username: str = "", password: str = "",
    ): ...
    def start(self) -> None: ...                          # connect_async + loop_start
    def stop(self, graceful_payload: Optional[bytes] = None) -> None: ...
    def publish(self, topic: str, payload: bytes, qos: int = 1, retain: bool = False) -> None: ...
    def subscribe(self, topic_filter: str, qos: int = 1) -> None: ...
```

### `StateCache` (~80줄)
```python
class StateCache:
    """ROS state subscribe → 캐싱 + 전이 시 callback."""
    def __init__(self, node, joint_topic, tcp_topic, motion_topic, safety_topic, cbg): ...

    @property
    def latest_pose_mm_deg(self) -> Optional[Tuple[float,...]]: ...  # x,y,z,roll,pitch,yaw
    @property
    def latest_joints_deg(self) -> Dict[str, float]: ...              # j1..j6
    @property
    def motion_state(self) -> str: ...
    @property
    def safety_mode_id(self) -> int: ...
    @property
    def has_robot_data(self) -> bool: ...                              # robotStatus 판단

    # 전이 콜백 (handler 또는 node가 등록)
    on_motion_change: List[Callable[[str, str], None]]                 # (prev, new)
    on_safety_change: List[Callable[[int, int], None]]                 # (prev_id, new_id)
```

### `EventPublisher` (~100줄)
```python
class EventPublisher:
    """evt/* publish + envelope 생성 + retain 정책."""
    def __init__(self, mqtt_link, topic_root, heartbeat_topic, robot_id): ...
    def publish_status(self, payload: dict) -> None: ...                       # retain=true, qos=0
    def publish_event(self, payload: dict, correlation_id: str = "") -> None:  # retain=false, qos=1
        ...
    def publish_freedrive(self, active: bool, reason: str,
                          correlation_id: str = "", remaining: Optional[float] = None) -> None: ...
    def publish_safety(self, mode_name: str, mode_id: int, prev_name: str) -> None: ...
    def publish_heartbeat(self, uptime_sec: float) -> None: ...
```

### `BaseHandler` (ABC, ~30줄)
```python
class BaseHandler(ABC):
    """도메인별 cmd handler 공통 ABC."""
    def __init__(self, node, events: EventPublisher, state: StateCache):
        self._node = node
        self._events = events
        self._state = state

    @property
    @abstractmethod
    def categories(self) -> List[str]: ...                # 처리하는 cmd category
    @abstractmethod
    def handle(self, category: str, payload: dict, correlation_id: str) -> None: ...
```

### `RobotHandler` (~250줄 — 가장 큰 handler)
```python
class RobotHandler(BaseHandler):
    @property
    def categories(self): return ["stop", "move", "freedrive"]

    def __init__(self, node, events, state, *,
                 estop_path, freedrive_path, move_action_path,
                 freedrive_timeout_default, cbg): ...

    def handle(self, category, payload, correlation_id): ...   # 내부 분기

    # private
    def _handle_stop(self, payload, correlation_id): ...
    def _handle_move(self, payload, correlation_id): ...
    def _handle_freedrive(self, payload, correlation_id): ...
    def _cancel_freedrive_timer(self): ...
    def _freedrive_auto_expire(self): ...
    def _on_move_result(self, fut, correlation_id, step_order): ...
    def _on_motion_change(self, prev, new): ...                # state.on_motion_change에 등록
```

### `GripperHandler` (~30줄 — C1 placeholder)
```python
class GripperHandler(BaseHandler):
    @property
    def categories(self): return ["gripper"]
    def handle(self, category, payload, correlation_id):
        self._node.get_logger().info(f"cmd/gripper (C1 미구현): payload={payload}")
        # C1에서: SetGripper.srv 호출 + evt/event 회신
```

### `JobHandler` (~30줄 — backend 협의 대기)
```python
class JobHandler(BaseHandler):
    @property
    def categories(self): return []  # backend 확정 시 ["execute_job"] 또는 비슷
    def handle(self, category, payload, correlation_id):
        self._node.get_logger().info(f"job cmd (미구현, backend 협의 대기): {category}")
```

### `WebBridgeNode` (~120줄 — 조립자)
```python
class WebBridgeNode(Node):
    def __init__(self):
        super().__init__("web_bridge_node")
        # 1. params 선언 (15개+)
        # 2. 구성요소 생성
        self._cbg = ReentrantCallbackGroup()
        self._msg_id_cache = MessageIdCache(...)
        self._state = StateCache(self, joint_topic, tcp_topic, motion_topic, safety_topic, self._cbg)
        self._mqtt = MqttLink(broker_host, broker_port, ..., on_message=self._on_mqtt_message)
        self._events = EventPublisher(self._mqtt, topic_root, heartbeat_topic, robot_id)
        # 3. handlers
        self._handlers = [
            RobotHandler(self, self._events, self._state, ...),
            GripperHandler(self, self._events, self._state),
            JobHandler(self, self._events, self._state),
        ]
        # 4. dispatch table: category → handler
        self._dispatch = {cat: h for h in self._handlers for cat in h.categories}
        # 5. state 전이 → evt 연결
        self._state.on_safety_change.append(self._publish_safety_evt)
        # 6. timers (status + heartbeat)
        self._start_time = time.monotonic()
        self.create_timer(1/status_rate, self._tick_status, callback_group=self._cbg)
        self.create_timer(1.0, self._tick_heartbeat, callback_group=self._cbg)
        # 7. mqtt start
        self._mqtt.start()

    def _on_mqtt_message(self, msg):
        result = validate_cmd(msg.payload, msg.topic, self._msg_id_cache)
        if result.status != "accepted":
            self._log_rejection(msg.topic, result)
            return
        handler = self._dispatch.get(result.category)
        if handler is None:
            self.get_logger().warn(f"unknown cmd category: {result.category}")
            return
        handler.handle(result.category, result.payload, result.correlation_id)

    def _tick_status(self): ...                                # state 합성 → events.publish_status
    def _tick_heartbeat(self): ...
    def _publish_safety_evt(self, prev_id, new_id): ...        # state.on_safety_change 콜백
    def _log_rejection(self, topic, result): ...
    def shutdown(self): ...
```

## 라인 수 비교 (예상)

| 파일 | 라인 |
|---|---|
| **현재** node.py | ~750 |
| **R8 후** node.py | ~120 |
| mqtt_link.py | ~80 |
| state_cache.py | ~80 |
| event_publisher.py | ~100 |
| geometry.py | ~30 |
| handlers/base.py | ~30 |
| handlers/robot.py | ~250 |
| handlers/gripper.py | ~30 |
| handlers/job.py | ~30 |
| **합계** | ~750 |

총 라인 동일, **한 파일당 평균 < 100줄**. 도메인별 격리 + 테스트 격리.

## 단계별 plan (회귀 zero 보장)

각 단계 끝에 회귀 검증 → 통과해야 다음. 한 단계라도 깨지면 즉시 stop + 디버깅.

| 단계 | 작업 | 회귀 검증 |
|---|---|---|
| **R1** | `geometry.py` 분리 (`_quat_to_rpy_deg`) | smoke 12 PASS + pytest 49 PASS |
| **R2** | `event_publisher.py` 분리 — publish 메서드 4개 + heartbeat 이관 | 동일 |
| **R3** | `state_cache.py` 분리 — subscribers + 캐시 + 전이 콜백 | 동일 |
| **R4** | `mqtt_link.py` 분리 — paho client + LWT + connect/disconnect | 동일 |
| **R5** | `handlers/base.py` + `handlers/robot.py` 분리 — cmd 3개 + ROS clients | 동일 |
| **R6** | `handlers/gripper.py` + `handlers/job.py` placeholder | 동일 |
| **R7** | `node.py` 조립자로 압축 — params + 구성요소 생성 + dispatch | 동일 |
| **R8** | handler unit tests 추가 (mock 기반) — `test/handlers/test_robot_handler.py` 등 | + 새 tests PASS |

R1~R7은 코드 이동 + import 정리만 (회귀 zero). R8은 안전망 확장.

## 회귀 검증 (각 단계 끝)

```bash
# 한 명령
./scripts/smoke_web_bridge.sh

# 또는 빠르게 (build/unit만 또는 smoke만)
./scripts/smoke_web_bridge.sh --skip-build
docker exec voice_robot bash -lc \
  "cd /workspace/omni_kit/src/web/web_bridge && python3 -m pytest test/ -p no:anyio -q"
```

## 단위 테스트 구조 (R8 후)

```
test/
├── test_envelope.py          ⭐기존 22 PASS — 변경 없음
├── test_routing.py            ⭐기존 27 PASS — 변경 없음
├── test_event_publisher.py    🆕 EventPublisher (mock MqttLink)
├── test_state_cache.py        🆕 StateCache (mock subscriber)
└── handlers/
    ├── test_robot_handler.py  🆕 RobotHandler (mock service/action client)
    ├── test_gripper_handler.py 🆕 GripperHandler placeholder
    └── test_job_handler.py    🆕 JobHandler placeholder
```

## 다음 세션 시작 명령

```bash
# 1. branch + develop 흡수
git switch feat/web_mqtt_bridge
git fetch origin && git merge --ff-only origin/develop

# 2. 환경 살아있는지 확인
./scripts/smoke_web_bridge.sh --skip-build --skip-unit

# 3. R1부터 시작
# (Claude에게 "REFACTOR_PLAN.md 봤어. R1부터 시작해줘" 요청)
```

## 함정 주의 (작업 중)

- **잔존 process**: 리팩토링 중 launch 재기동 시 `docker exec <container> pkill -f web_bridge_node` 필수
- **symlink-install**: 코드 수정만 하면 rebuild 불필요. 단 새 파일 추가/import 변경 시 `colcon build --packages-select web_bridge` 필요
- **handler test mock**: ROS service client `service_is_ready()` + `call_async()` mock — `unittest.mock.MagicMock` 사용. `Future` return은 `concurrent.futures.Future` 또는 `rclpy.task.Future` mock
- **callback group**: 새 노드/client 생성 시 ReentrantCallbackGroup 명시 (기존 패턴 유지)
- **회귀 검증 잊지 말기**: 한 단계 끝마다 smoke + pytest. 한 번 빠뜨리면 어느 단계에서 깨졌는지 추적 어려움

## 참고 — 현재 동작 검증된 상태 (2026-05-11)

- envelope 22 PASS / routing 27 PASS (총 49)
- smoke test 12 PASS (env-dependent freedrive 1 SKIP)
- cmd/stop / cmd/move / cmd/freedrive 라운드트립 정상
- evt/status 10Hz, heartbeat 1Hz, idempotency dedup 동작

이 상태에서 시작 → R1~R7 끝나도 같은 검증 통과해야.
