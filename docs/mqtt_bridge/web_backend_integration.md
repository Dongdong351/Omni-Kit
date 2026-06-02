# Web Backend ↔ Robot Adapter 통합 가이드

API 명세서(`web/docs/spec/API명세서_수정본.md`)의 §4 ROBOT, §8 JOB 도메인 각 API를
로봇 어댑터(`omni_kit/src/web/web_bridge/`)가 **어디까지 어떤 방식으로 구현했는지**
정리한 backend 팀 대상 가이드.

> **상태**: 1차 MVP 단일 step + pickplace 시퀀스 완성. backend 측은 미구현.
> 본 문서를 backend 구현 spec으로 사용.
>
> 통신 layer 상세는 [`docs/web_mqtt_bridge.md`](web_mqtt_bridge.md) 참조.
> 작성: 2026-05-13 / 마지막 갱신: 2026-05-13

---

## 0. 한 눈에 흐름

```
[Frontend HTTP request]
       │
       ▼
[Backend (Spring Boot)]
   1. 권한/스코프 검증
   2. DB 작업 (recipe_log INSERT, robot_status UPDATE 등)
   3. cmd/* MQTT publish (correlationId = executionId/idempotencyKey)
       │
       ▼
[Mosquitto broker]
       │
       ▼
[Robot Adapter = web_bridge ROS2 노드]
   1. envelope validate + dedup
   2. category별 handler dispatch
   3. ROS service/action 호출 (ext_control)
   4. evt/* publish (결과 + correlationId echo)
       │
       ▲ subscribe
[Backend]
   5. evt 수신 → DB 갱신 + WebSocket 브로드캐스트
       │
       ▼
[Frontend WebSocket update]
```

backend는 **HTTP 응답 시점**과 **MQTT evt 도착 시점**이 분리되어 있음:
- HTTP 응답: 명령 접수만 즉시 응답 (`status: RUNNING`, `executionId` 반환)
- 최종 결과: evt/event를 통해 비동기 수신 → WebSocket으로 frontend 알림

---

## 1. §4 ROBOT 매핑

### 1.1 매핑 매트릭스

| API ID | HTTP | 우리 매핑 방식 | 회신 evt | 상태 |
|---|---|---|---|---|
| ROBOT-001 | GET `/robots` | DB만 | — | adapter 무관 |
| ROBOT-002 | GET `/robots/{id}` | DB + model JOIN | — | adapter 무관 |
| ROBOT-003 | GET `/robots/{id}/status` | adapter가 `evt/status` retain=true 10Hz push. backend가 cache 후 HTTP에 반환 | `evt/status` | ✅ 검증 완료 |
| ROBOT-004 | POST `/robots/{id}/commands` | commandType별 다른 cmd 토픽으로 변환 (§1.2 참조) | 각 회신 | 🟡 partial |
| ROBOT-005 | POST `/robots/{id}/gripper/commands` | `cmd/gripper {width, force}` | `evt/event GRIPPER_DONE/FAILED` | ✅ C1 완료 |
| ROBOT-006 | POST `/robots/{id}/stop` | `cmd/stop {reason, graceful: true}` | `evt/event STOP_TRIGGERED` | ✅ 검증 완료 |
| ~~ROBOT-007~~ | POST `/robots` | — | — | 폐기 (명세 §4 기준) |
| ROBOT-008 | PUT `/robots/{id}` | DB만 | — | adapter 무관 |
| ROBOT-009 | DELETE `/robots/{id}` | DB만 | — | adapter 무관 |
| ROBOT-010 | POST `/admin/robots` | DB만. multi-robot 도입 시 adapter 측 robot_id param 매핑 필요 | — | 1차 MVP 단일 robot 한정 |
| ROBOT-011 | PUT `/admin/robots/{id}` | DB만 | — | adapter 무관 |
| ROBOT-012 | POST `/robots/batch/commands` | backend가 robotIds별로 cmd 발행 — adapter 변경 없음 | 각 robot별 회신 | 자동 지원 |
| ROBOT-013 | POST `/robots/batch/stop` | 위와 동일 | 각 robot별 회신 | 자동 지원 |
| ROBOT-014 | POST `/admin/robots/simulated` | SIMULATED 어댑터(`mqtt_topic=NULL`) — 실 MQTT 발행 안 함, backend 내부 시뮬레이터 | — | 명세 §13.5 정책 |
| ROBOT-015 | POST `/robots/{id}/free-drive/enable` | `cmd/freedrive {enabled:true, timeoutSeconds}` | `evt/freedrive` retain | ✅ 검증 완료 |
| ROBOT-016 | POST `/robots/{id}/free-drive/disable` | `cmd/freedrive {enabled:false}` | `evt/freedrive` retain | ✅ |
| ROBOT-017 | GET `/robots/{id}/free-drive` | adapter가 `evt/freedrive` retain=true push. backend가 cache | `evt/freedrive` | ✅ |
| **ROBOT-018** | POST `/robots/{id}/maintenance/enter` | **backend가 robot_status.operation_status='MAINTENANCE' UPDATE + 후속 cmd 발행 차단**. adapter 측 변경 없음 | — | backend 정책 |
| **ROBOT-019** | POST `/robots/{id}/maintenance/exit` | **backend가 `cmd/recover {reason:"MAINTENANCE_EXIT"}` 자동 발행 + operation_status='IDLE' UPDATE** | `evt/event RECOVER_DONE/FAILED` | ✅ cmd/recover 구현 완료 |
| SAFETY-001~007 | safety_limits | — | — | 1차 MVP 폐기 |
| PRESET-001~007 | preset positions | — | — | 1차 MVP 폐기 |
| TOOL, IO, DEVICE, MODEL, FEATURE, GRIPPER-MODEL, GRIPPER-001~008 | — | — | — | 1차 MVP 폐기 또는 DB만 |
| GRIPPER-009 | GET `/grippers/{id}/status` | 향후 evt/status에 gripper 필드 통합 시 push | (`evt/status` 확장) | C8 (1차 MVP 이후) |

### 1.2 ROBOT-004 commandType별 매핑

명세 §4 ROBOT-004의 `commandType`별로 다른 cmd 토픽으로 변환됨. **backend가 HTTP 요청 받으면 commandType을 보고 어느 토픽으로 publish할지 결정**.

| commandType | 매핑 cmd 토픽 | payload 변환 | 회신 evt |
|---|---|---|---|
| `STOP` | `cmd/stop` | `{reason: parameters.reason, graceful: true}` | `STOP_TRIGGERED` |
| `EMERGENCY_STOP` | `cmd/stop` | `{reason: parameters.reason, graceful: false}` | `STOP_TRIGGERED` |
| `MOVE_HOME` | `cmd/move` | `{actionType:"HOME", homeName: parameters.homeName ?? "default", speed: parameters.speed, acceleration: parameters.acceleration}` | `STEP_STARTED` → `STEP_COMPLETED`/`STEP_FAILED` |
| `START` | `cmd/recover` | `{reason: parameters.reason ?? "USER_REQUEST"}` | `RECOVER_DONE`/`RECOVER_FAILED` |
| ~~`PAUSE`~~ | — | — | 폐기 (1차 MVP) |
| ~~`RESUME`~~ | — | — | 폐기 (1차 MVP) |

`parameters.speed` 같은 추가 인자는 commandType별로 schema가 다름:
- `MOVE_HOME`: `speed`/`acceleration` 의미 있음
- `START`/`STOP`/`EMERGENCY_STOP`: `reason`만. `speed` 없음
- `parameters`는 commandType과 1:1 매칭. 일반화 가정 금지

---

## 2. §8 JOB 매핑

### 2.1 매핑 매트릭스

| API ID | HTTP | 우리 매핑 방식 | 회신 evt | 상태 |
|---|---|---|---|---|
| JOB-001~005 | CRUD | DB만 (recipe + recipe_step) | — | adapter 무관 |
| **JOB-006** | POST `/jobs/{id}/execute` | `cmd/run_program` (§2.2 변환 규칙) | `evt/event JOB_STARTED` 즉시 + `JOB_COMPLETED`/`JOB_FAILED` 최종 1회 | ✅ pickplace 패턴 완료 |
| JOB-007 | POST `/jobs/{id}/validate` | backend schema 검증만 (actionType/motionType/range). adapter 측 plan 검증 1차 MVP 미포함 | — | adapter 무관 |
| JOB-008 | POST `/jobs/{id}/execute/batch` | backend가 robotIds별로 JOB-006 동등 호출 | 각 robot별 회신 | 자동 지원 |
| JOB-009 | POST `/jobs/{id}/preview` | DB 조회 + step 반환 | — | adapter 무관 |
| JOB-010/011/012 | smart-skill toggle/list | DB만 | — | adapter 무관 |

### 2.2 JOB-006 실행 변환 규칙 (가장 중요)

명세 §8의 step 배열 model을 **1차 MVP는 pickplace 패턴(source → target)으로 제한**.
backend가 DB는 명세 §8 그대로 유지하되, JOB-006 실행 시점에 step 배열에서 다음 정보를 추출해 `cmd/run_program` payload 생성:

```json
cmd/run_program {
  "messageId": "{uuid}",
  "correlationId": "{executionId}",
  "payload": {
    "jobId": 401,
    "jobName": "포장 시나리오 A",
    "source": { "posX": 300.0, "posY": -200.0, "posZ": 50.0,
                "rotX": 180.0, "rotY": 0.0, "rotZ": 90.0 },
    "target": { "posX": -300.0, "posY": -200.0, "posZ": 50.0,
                "rotX": 180.0, "rotY": 0.0, "rotZ": -90.0 },
    "homeName": "home",
    "approachOffsetZ": 100.0,
    "speed": 0.3,
    "acceleration": 0.3,
    "gripWidth": 37.5,
    "releaseWidth": 55.0,
    "gripForce": 40.0,
    "repeatCount": 1
  }
}
```

### 명세 §8 step 배열 → cmd/run_program payload 변환

| §8 step 필드 | cmd/run_program 필드 |
|---|---|
| `recipe_step[?].actionType="PICK"`의 `posX/Y/Z + rotX/Y/Z` | `source.{posX/Y/Z, rotX/Y/Z}` |
| `recipe_step[?].actionType="PLACE"`의 `posX/Y/Z + rotX/Y/Z` | `target.{posX/Y/Z, rotX/Y/Z}` |
| `recipe_step[?].actionType="HOME"`의 homeName (또는 첫/마지막 step에 명시) | `homeName` (default: `"home"`) |
| `recipe_step[PICK].speed/acceleration` (또는 program-level default) | `speed`, `acceleration` |
| `recipe_step[PICK].gripAction=CLOSE`의 width | `gripWidth` (default: 37.5) |
| `recipe_step[PLACE].gripAction=OPEN`의 width | `releaseWidth` (default: 55.0) |
| step 별도 필드 또는 metadata | `gripForce` (default: 40.0), `approachOffsetZ` (default: 100.0) |
| recipe-level 반복 (backend 신규 필드) | `repeatCount` (default: 1) |

### 1차 MVP 제약

backend가 DB에 자유 step 배열을 저장하더라도 **JOB-006 실행 시 다음 형태만 허용**:
- 정확히 `PICK` 1개 + `PLACE` 1개 (+ optional `HOME` 시작/종료)
- 단일 PICK→PLACE 쌍만. 멀티 PICK 또는 중간 MOVE 등은 1차 MVP 폐기
- 자유 step 시퀀스(여러 PICK/PLACE/MOVE 혼합)는 2차 MVP

검증 실패 시 backend가 JOB-007 단계에서 거부 (`JOB_004`).

### 진행률 추적

1차 MVP는 **JOB 시작/종료만 evt로 회신**. 중간 step별 STEP_STARTED는 미발행. 진행 중 motion_state는 `evt/status`의 `motionState` 필드로 간접 확인 가능:
- `motionState: "idle"` → 시작 전 또는 종료
- `motionState: "running_program"` → 실행 중
- `motionState: "error"` → 실패

backend가 recipe_log step별 진행률을 추적하려면 2차 MVP에서 RunProgram을 action으로 변환 + feedback 채널 추가 (현 1차 MVP 외).

---

## 3. Backend 구현 권고 사항

### 3.1 envelope 생성 규칙

매 cmd publish마다:
```json
{
  "messageId": "{UUID v7}",
  "timestamp": "{ISO 8601 + tz}",
  "correlationId": "{executionId 또는 idempotencyKey}",
  "payload": { ... }
}
```

- `messageId`: **재송신 시 같은 ID 유지**. 새 UUID 생성하면 adapter dedup 못 함 → robot 이중 처리 위험
- `correlationId`: HTTP `Idempotency-Key` 헤더를 그대로 사용 가능. evt에 echo되므로 recipe_log 매핑 키

### 3.2 evt subscribe 패턴

backend는 다음 토픽을 항상 subscribe:
- `omnikit/+/evt/event` (cmd 회신 + 이벤트)
- `omnikit/+/evt/status` (retain=true — connect 직후 latest state 1개 자동 도착)
- `omnikit/+/evt/safety` (retain=true — 동일)
- `omnikit/+/evt/freedrive` (retain=true — 동일)
- `omnikit/system/heartbeat` (1Hz — adapter 살아있음 확인)

retain=true 토픽은 backend가 connect한 직후 1개 메시지가 자동 도착함 — **"방금 발생한 이벤트"가 아니라 "현재 상태 snapshot"으로 처리**.

### 3.3 명령 접수 vs 최종 결과 — backend 비동기 처리 권고

> **본 섹션은 adapter와 무관. backend 내부 패턴 권고**. adapter는 MQTT만 다루고 HTTP는 backend ↔ frontend 구간 책임이지만, MQTT 비동기 특성 때문에 backend가 frontend HTTP 응답을 어떻게 구성할지에 영향을 줌.

**문제**: cmd publish 후 robot 실제 동작 완료(STEP_COMPLETED 등)까지 수십 ms ~ 수십 초 걸림. backend가 그동안 frontend HTTP를 block하고 기다리면 timeout 위험 + 사용자 경험 나쁨.

**권장 패턴**: 두 시점을 분리.

1. **명령 접수 응답 (HTTP)** — backend가 MQTT publish 직후 즉시 HTTP 200 반환. 응답 body에 추적 ID(executionId 등)만 담음. 의미: "명령을 robot에 보냈음. 결과는 별도로 받게 될 것"

2. **최종 결과 통지 (WebSocket)** — adapter가 evt/event 발행 → backend가 그걸 받아서 frontend로 WebSocket broadcast (`robot.command.completed` 등). 이때 비로소 frontend가 실제 결과 표시

각 cmd가 발행하는 최종 결과 evt eventType:

| cmd 토픽 | 최종 결과 eventType (correlationId echo) |
|---|---|
| `cmd/stop` | `STOP_TRIGGERED` |
| `cmd/move` (HOME 포함) | `STEP_COMPLETED` / `STEP_FAILED` |
| `cmd/recover` | `RECOVER_DONE` / `RECOVER_FAILED` |
| `cmd/gripper` | `GRIPPER_DONE` / `GRIPPER_FAILED` |
| `cmd/freedrive` | `evt/freedrive` (retain, eventType 없이 active/reason 필드) |
| `cmd/run_program` | `JOB_STARTED` 즉시 + `JOB_COMPLETED` / `JOB_FAILED` 최종 |

backend는 cmd publish 시 발급한 correlationId(=executionId)를 evt가 echo해서 돌려주므로 매칭 가능.

**timeout 처리**: evt가 안 오거나 너무 늦으면 backend 별도 정책 (예: 30초 후 STALE 처리, `alerts` 행 INSERT, frontend에 timeout WebSocket 알림 등). adapter 책임 아님.

### 3.4 errorCode 카탈로그 (uppercase)

| errorCode | 의미 |
|---|---|
| `BR-001` | emergency_stop service 가용 불가 (cmd/stop) |
| `BR-002` | move_to_pose action server 가용 불가 (cmd/move) |
| `BR-003` | send_goal 실패 (cmd/move) |
| `BR-004` | action server goal reject (cmd/move) |
| `BR-005` | SetGripper service 가용 불가/timeout (cmd/gripper) |
| `BR-006` | recover service 가용 불가 (cmd/recover) |
| `BR-007` | SaveProgram/RunProgram service 가용 불가 (cmd/run_program) |
| `RB-100` | move plan/controller fail. `message`에 상세 (cmd/move) |
| `RB-200` | gripper hardware timeout 또는 SetGripper success=false (cmd/gripper) |
| `RB-300` | recover 후 SafetyMode NORMAL 미복귀 (cmd/recover) |
| `RB-400` | RunProgram step 실패. `message`에 상세 (cmd/run_program) |

- `BR-*` = bridge 측 가용성 문제 (재시도/장애 알림)
- `RB-*` = robot/planner/gripper 측 실행 문제 (사용자 알림)

### 3.5 SIMULATED 로봇 처리

`robot.serial_number LIKE 'SIM-%'` + `robot.mqtt_topic IS NULL`인 경우 (ROBOT-014로 등록):
- backend가 cmd/* MQTT 발행하지 않음
- backend 내부 시뮬레이터가 `robot_status` 직접 갱신 + `evt/event` 동등 형식의 결과를 내부 생성
- 명세 §13.5 정책 그대로

---

## 4. 시나리오 예제

### 시나리오 A — JOB 실행 라운드트립

```
Frontend → Backend (HTTP)
  POST /jobs/401/execute  {"robotId":12, "repeatCount":1}
  Idempotency-Key: 0196...exec

Backend (DB)
  recipe_log INSERT (status='RUNNING', recipe_log_id=executionId)
  robot_status UPDATE (operation_status='RUNNING')

Backend → MQTT
  publish omnikit/2019350996/cmd/run_program {
    "messageId": "{uuid}",
    "correlationId": "{executionId}",
    "payload": { jobId:401, source:{...}, target:{...}, ... repeatCount:1 }
  }

Backend → Frontend (HTTP 응답)
  200 OK { "executionId":"{executionId}", "status":"RUNNING", "startedAt":"..." }

Adapter ← MQTT
  rx omnikit/2019350996/cmd/run_program

Adapter → ROS
  SaveProgram(name="web_401_172...", source_wp="B", target_wp="D", grip params)
  RunProgram(program_name="web_401_172...", repeat=1, source_pose_override, target_pose_override)

Adapter → MQTT (1차)
  publish omnikit/2019350996/evt/event {
    "correlationId":"{executionId}",
    "payload": {"eventType":"JOB_STARTED", "jobId":401, "repeatCount":1}
  }

[ext_control 실행: PTP home → source approach → LIN → close grip
                 → LIN → target approach → LIN → open grip → LIN → PTP home]

Adapter → MQTT (최종)
  publish omnikit/2019350996/evt/event {
    "correlationId":"{executionId}",
    "payload": {"eventType":"JOB_COMPLETED", "result":"SUCCESS",
                "jobId":401, "stepsExecuted":14, "message":"..."}
  }

Backend ← MQTT
  rx JOB_STARTED → recipe_log UPDATE (title='EXECUTION_STARTED')
  rx JOB_COMPLETED → recipe_log UPDATE (status='COMPLETED', endedAt)
                    + robot_status UPDATE (operation_status='IDLE')
                    + WS-001 broadcast

Frontend ← WebSocket
  job.execution.completed { jobId:401, executionId, status:'COMPLETED' }
```

### 시나리오 B — Maintenance 모드

```
Frontend → Backend
  POST /robots/12/maintenance/enter

Backend (DB)
  robot_status UPDATE (operation_status='MAINTENANCE')

Backend → Frontend
  200 OK { status:'MAINTENANCE' }

// adapter 측 변경 없음. 이 시점 이후 backend가 cmd 발행 차단.

[펜던트에서 robot 점검]

Frontend → Backend
  POST /robots/12/maintenance/exit

Backend → MQTT
  publish omnikit/2019350996/cmd/recover {
    "correlationId":"maint-exit-{uuid}",
    "payload": {"reason":"MAINTENANCE_EXIT"}
  }

Adapter → ROS
  /ur5/ext/recover (Trigger)

Adapter → MQTT
  publish evt/event { "eventType":"RECOVER_DONE", "result":"SUCCESS", ... }

Backend
  rx RECOVER_DONE → robot_status UPDATE (operation_status='IDLE')
                  + WS broadcast
```

### 시나리오 C — Emergency Stop 동작중 급정지

```
[JOB 실행 중 motionState=running_program]

Frontend → Backend (긴급 정지 버튼)
  POST /robots/12/stop  {"confirmText":"STOP_ROBOT", "reason":"USER"}

Backend → MQTT
  publish cmd/stop { "correlationId":"stop-{uuid}",
                     "payload": {"reason":"USER_REQUEST", "graceful":false} }

Adapter → ROS (cmd/stop은 우선순위 최상, ~2ms latency)
  /ur5/ext/emergency_stop service
  URScript stopj 직접 송신
  진행 중 action goal cancel

Adapter → MQTT (두 evt 빠른 시간 내)
  evt/event { "correlationId":"stop-...", eventType:"STOP_TRIGGERED" }
  evt/event { "correlationId":"{이전 JOB executionId}", eventType:"JOB_FAILED",
              errorCode:"RB-400", message:"cancelled during step 5 ..." }
  evt/safety { safetyMode:"PROTECTIVE_STOP", previousMode:"NORMAL" }

Backend
  rx STOP_TRIGGERED → robot_status (operation_status='ERROR')
  rx JOB_FAILED → recipe_log UPDATE (status='STOPPED', failedAt)
  rx evt/safety → emergency banner WS broadcast
```

---

## 5. cross-ref

- 통신 layer 상세 spec (envelope, QoS, retain, errorCode): [`docs/web_mqtt_bridge.md`](web_mqtt_bridge.md)
- 어댑터 구현 코드: [`omni_kit/src/web/web_bridge/`](../omni_kit/src/web/web_bridge/)
- ext_control service/action 인터페이스: [`docs/ur5_quickstart.md`](ur5_quickstart.md)
- API 명세서: [`web/docs/spec/API명세서_수정본.md`](../web/docs/spec/API명세서_수정본.md)

---

## 6. 변경 이력

| 날짜 | 변경 |
|---|---|
| 2026-05-13 | 초안 — ROBOT-004 매핑 매트릭스 + JOB-006 변환 규칙 + 시나리오 3개 |
| 2026-05-13 | §3.3 제목/내용 정정 — "HTTP 응답 vs evt 도착 시점"이 adapter 영역인 듯한 오해 소지. "명령 접수 vs 최종 결과 — backend 비동기 처리 권고"로 변경 + adapter 영역 외 명시 |
