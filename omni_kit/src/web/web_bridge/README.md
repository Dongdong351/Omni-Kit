# web_bridge

Spring Boot backend ↔ UR5 robot 통신을 위한 **ROS2 ↔ MQTT 게이트웨이 노드**.

웹팀 spec 단일 진실: [`web/docs/spec/API명세서.md`](../../../../web/docs/spec/API명세서.md) **§13** (MQTT 통신 규격).

## 토픽 구조 (§13.1)

```
omnikit/{robot_id}/{cmd|evt}/{category}
omnikit/system/heartbeat
```

`robot_id`는 ROS param. 단일 robot은 `2019350996` (default), multi-robot 확장은 후속 작업.

## ROS ↔ MQTT 매핑

| MQTT topic | 우리 ROS interface | 비고 |
|---|---|---|
| `cmd/move` | `/ur5/move_to_pose` (Action) | actionType=HOME → frame="home" PTP / 그 외 → frame="base" + motionType MOVE_L→LIN, MOVE_J→PTP |
| `cmd/stop` | `/ur5/ext/emergency_stop` | reason → source. graceful 누락 시 false (hard) |
| `cmd/freedrive` | `/ur5/ext/set_freedrive` + bridge timer | `timeoutSeconds` 만료 시 자동 disable |
| `cmd/gripper` | (C1 미구현) | v2 SetGripper.srv wire 후 |
| `cmd/io` | (C3 미구현) | URScript 또는 SetIO |
| `evt/status` (10–20Hz) | `/joint_states` + `/tcp_pose_broadcaster/pose` + `/ur5/motion_state` 합성 | retain=true |
| `evt/event` | `/ur5/move_to_pose` action result + motion_state 전이 + cmd/stop 회신 | STEP_*/EXECUTION_*/STOP_TRIGGERED/RECONNECTED/DISCONNECTED |
| `evt/safety` | `/io_and_status_controller/safety_mode` | retain=true. NORMAL/PROTECTIVE_STOP/...전이 시 |
| `evt/freedrive` | set_freedrive 응답 + 자동 만료 | retain=true. active/reason/remainingSeconds |
| `system/heartbeat` (1Hz) | bridge 자체 | uptimeSec, robotId |

## Envelope (§13.2)

모든 메시지는 JSON UTF-8.

```json
{
  "messageId": "uuid v7 (bridge 발급 또는 web backend 발급)",
  "timestamp": "ISO 8601 with timezone",
  "correlationId": "executionId / idempotencyKey (cmd 발급, evt에서 echo)",
  "payload": { ... }
}
```

- `messageId` 누락 cmd → bridge가 거부 (warn 로그).
- 동일 `messageId` 두 번째부터 dropped (§13.4 idempotency, LRU 1024).
- `correlationId`는 cmd 시점 web 발급 → bridge가 evt 회신에 그대로 echo (request-response 매칭).

## LWT + heartbeat

- bridge가 비정상 종료되면 broker가 LWT로 `evt/event {eventType:"DISCONNECTED", reason:"bridge_lwt"}` 자동 publish.
- 정상 connect 시 `evt/event {eventType:"RECONNECTED"}` publish.
- 정상 종료 시 `evt/event {eventType:"DISCONNECTED", reason:"bridge_shutdown"}` publish.
- 1Hz `system/heartbeat`로 uptime 보고.

## 빠른 시작

### 1. broker 기동

```bash
cd /home/sf/S14P31S303
docker compose -f docker-compose.yml up -d mosquitto
docker compose -f docker-compose.yml ps mosquitto
```

mosquitto.conf: `listener 1883`, `allow_anonymous true`, ACL은 `mosquitto/config/acl.conf`. 1차 dev는 `omnikit/#` anonymous + omnikit user 둘 다 허용 — 운영(C7)에서 ACL 강화.

### 2. 컨테이너 paho-mqtt 의존성

`omni_kit/requirements.txt`에 추가됨 (`paho-mqtt>=2.0,<3`). image rebuild 시 자동 설치.

기존 컨테이너에 임시 설치:
```bash
docker exec voice_robot pip install --no-cache-dir "paho-mqtt>=2.0,<3"
```

### 3. 패키지 빌드

```bash
docker exec voice_robot bash -lc \
  "cd /workspace/omni_kit && colcon build --symlink-install --packages-select web_bridge"
```

### 4. bridge 노드 launch

```bash
docker exec voice_robot bash -lc \
  "source /workspace/omni_kit/install/setup.bash && \
   ros2 launch web_bridge web_bridge.launch.py \
     broker_host:=localhost robot_id:=2019350996"
```

voice_robot 컨테이너는 host network이라 broker_host=`localhost`. multi-network면 `mosquitto`.

ext_control_node는 별도 launch (`ros2 launch ur5_ext_control bringup.launch.py`).

## 검증 명령

### evt/status 흐름 관찰
```bash
docker exec omnikit-mosquitto mosquitto_sub -h localhost -t 'omnikit/#' -v
```

### cmd/stop 시도
```bash
docker exec omnikit-mosquitto mosquitto_pub -h localhost \
  -t 'omnikit/2019350996/cmd/stop' -q 1 \
  -m '{"messageId":"x1","correlationId":"c1","payload":{"reason":"USER_REQUEST","graceful":false}}'
```

→ `omnikit/2019350996/evt/event` 토픽에 `STOP_TRIGGERED, correlationId:"c1"` 회신.

### cmd/freedrive 시도 (3초 자동 만료)
```bash
docker exec omnikit-mosquitto mosquitto_pub -h localhost \
  -t 'omnikit/2019350996/cmd/freedrive' -q 1 \
  -m '{"messageId":"x2","correlationId":"c2","payload":{"enabled":true,"timeoutSeconds":3}}'
```

→ `evt/freedrive {active:true, remainingSeconds:3}` 즉시, 3초 후 `{active:false, reason:"timeout"}`.

### cmd/move dry_run 시도
```bash
docker exec omnikit-mosquitto mosquitto_pub -h localhost \
  -t 'omnikit/2019350996/cmd/move' -q 1 \
  -m '{"messageId":"x3","correlationId":"c3","payload":{"stepOrder":1,"actionType":"MOVE","motionType":"MOVE_J","posX":-295,"posY":102,"posZ":349,"rotX":179,"rotY":0,"rotZ":89,"speed":0.1,"acceleration":0.1,"dryRun":true}}'
```

→ `evt/event STEP_STARTED` 즉시, plan 후 `STEP_COMPLETED, result:"SUCCESS"`.

### idempotency 검증
동일 `messageId`로 두 번 publish → 첫 호출만 처리, 두 번째 dropped + 노드 로그에 "duplicate ... dropped".

## 함정 (자주 만남)

- **노드 재기동 시 잔존 프로세스**: `docker exec` 부모만 죽이면 컨테이너 안 자식이 살아남아 같은 client_id로 broker에 동시 connect → 무한 disconnect 루프. 재기동 전 `docker exec voice_robot pkill -f web_bridge_node` 필수.
- **paho-mqtt 2.x callback signature**: legacy v3 시그니처 사용 시 `callback_api_version=mqtt.CallbackAPIVersion.VERSION1` 명시 필요. 명시 안 하면 disconnect rc 위치가 다른 인자로 들어가 진짜 사유 무시.
- **`/tcp_pose_broadcaster/pose` 부하**: ext_control_node 메모와 동일. BEST_EFFORT + depth=1로 backlog 방지.
- **anonymous + ACL**: 1차 dev anonymous 허용 + `omnikit/#` 권한. 운영은 C7에서 password/TLS/ACL 분리.

## 미구현 영역 (plan C1–C7 참조)

- C1: cmd/gripper (v2 SetGripper.srv wire 후)
- C2: multi-robot 정합 (`config/web_bridge_robots.yaml`)
- C3: cmd/io (URScript or SetIO)
- C4: unit + integration tests
- C5: §13 cmd/move payload에 `frame` 필드 추가 제안 (web팀 합의)
- C6: `voice_robot_interfaces` srv에 `request_id` 필드 → recipe_log 매핑
- C7: TLS + ACL 운영 보안

## 핵심 파일

- [`web_bridge/node.py`](web_bridge/node.py) — `WebBridgeNode` 메인 (sub/pub + cmd 라우팅 + ROS service/action client + heartbeat)
- [`web_bridge/envelope.py`](web_bridge/envelope.py) — JSON envelope helper + `MessageIdCache` (LRU)
- [`config/web_bridge_params.yaml`](config/web_bridge_params.yaml) — broker / 토픽 경로 / publish rate
- [`launch/web_bridge.launch.py`](launch/web_bridge.launch.py) — 단독 launch (인자: broker_host/port/robot_id)
