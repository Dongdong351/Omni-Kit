# MQTT 통신 데이터 레퍼런스

Backend ↔ Robot Adapter 간 MQTT 통신에 필요한 모든 데이터를 정리한 실무 참조 문서.
상세 정책(QoS 근거, retain 이유, idempotency 상세)은 [`web_mqtt_bridge.md`](web_mqtt_bridge.md) 참조.

> 최종 갱신: 2026-05-13 / 불일치 수정 반영 (homeName 기본값 `"home"`, ROBOT-006 graceful `false`)

---

## 1. 토픽 목록

| 토픽 | 방향 | QoS | retain | 용도 |
|------|------|-----|--------|------|
| `omnikit/{robotId}/cmd/move` | backend → robot | 1 | false | 단일 step 이동 / HOME |
| `omnikit/{robotId}/cmd/stop` | backend → robot | 1 | false | 즉시 정지 (우선순위 최상) |
| `omnikit/{robotId}/cmd/gripper` | backend → robot | 1 | false | 그리퍼 폭·힘 제어 |
| `omnikit/{robotId}/cmd/freedrive` | backend → robot | 1 | false | Free Drive 토글 |
| `omnikit/{robotId}/cmd/recover` | backend → robot | 1 | false | E-Stop / Protective-Stop 복구 |
| `omnikit/{robotId}/cmd/run_program` | backend → robot | 1 | false | JOB-006 pickplace 실행 |
| `omnikit/{robotId}/evt/status` | robot → backend | 0 | **true** | 10Hz 상태 스트림 |
| `omnikit/{robotId}/evt/event` | robot → backend | 1 | false | cmd 결과 회신 / 이벤트 |
| `omnikit/{robotId}/evt/safety` | robot → backend | 1 | **true** | SafetyMode 전이 |
| `omnikit/{robotId}/evt/freedrive` | robot → backend | 1 | **true** | Free Drive 상태 변화 |
| `omnikit/system/heartbeat` | robot → backend | 0 | false | adapter 생존 확인 (1Hz) |

> ⚠️ **retain=true 주의**: backend가 broker에 connect한 직후 `evt/status` · `evt/safety` · `evt/freedrive` 에서 메시지 1개가 자동 도착한다. 이는 "방금 발생한 이벤트"가 아니라 **현재 상태 snapshot**으로 처리해야 한다.

---

## 2. 공통 Envelope

모든 메시지(cmd · evt 공통):

```json
{
  "messageId": "019e1ac9-43ac-7536-9a39-b7f960918d55",
  "timestamp": "2026-05-13T06:00:00.000+00:00",
  "correlationId": "exec-401",
  "payload": { }
}
```

| 필드 | 타입 | 규칙 |
|------|------|------|
| `messageId` | string (UUID v7 권장) | **재송신 시 같은 ID 유지** — 새 UUID 생성하면 adapter dedup 불가 → 로봇 이중 실행 |
| `timestamp` | string (ISO 8601 + tz) | 발행 시각. 비어도 비차단 |
| `correlationId` | string | HTTP `Idempotency-Key` 또는 `executionId`. evt에 echo되어 매핑 키로 사용 |
| `payload` | object | 토픽별 본문 (§3, §4 참조) |

---

## 3. Backend → Robot (cmd 토픽)

### 3.1 `cmd/move` — 단일 이동

```json
{
  "messageId": "{uuid}",
  "correlationId": "{executionId}",
  "payload": {
    "stepOrder": 1,
    "actionType": "MOVE",
    "motionType": "MOVE_J",
    "posX": 120.5,
    "posY": 45.0,
    "posZ": 30.0,
    "rotX": 0.0,
    "rotY": 90.0,
    "rotZ": 0.0,
    "homeName": "home",
    "speed": 0.25,
    "acceleration": 0.5,
    "dryRun": false
  }
}
```

| 필드 | 타입 | 필수 | 기본 | 설명 |
|------|------|------|------|------|
| `stepOrder` | int | N | null | step 순서. evt 회신에 echo |
| `actionType` | enum | N | `"MOVE"` | `MOVE` (자유 좌표) / `HOME` (named home으로 PTP) |
| `motionType` | enum | N | `"MOVE_J"` | `MOVE_J` (joint-space) / `MOVE_L` (cartesian-space) |
| `posX/Y/Z` | float (mm) | Y (HOME 제외) | 0.0 | base_link 기준 TCP 위치 |
| `rotX/Y/Z` | float (deg) | Y (HOME 제외) | 0.0 | base_link 기준 TCP RPY |
| `homeName` | string | N | `""` | `actionType=HOME`일 때 named home 이름 |
| `speed` | float (0~1) | N | 모델 기본값 | velocity scaling factor |
| `acceleration` | float (0~1) | N | 모델 기본값 | acceleration scaling factor |
| `dryRun` | bool | N | false | true = plan 검증만, 실 이동 안 함 |

**회신**: `evt/event STEP_STARTED` → `STEP_COMPLETED` / `STEP_FAILED`

---

### 3.2 `cmd/stop` — 즉시 정지

```json
{
  "messageId": "{uuid}",
  "correlationId": "{stopId}",
  "payload": {
    "reason": "USER_REQUEST",
    "graceful": false
  }
}
```

| 필드 | 타입 | 필수 | 기본 | 설명 |
|------|------|------|------|------|
| `reason` | string | N | `"USER_REQUEST"` | 정지 사유. 감사 로그 기록용 |
| `graceful` | bool | N | false | `false` = 즉시 모터 락(하드), `true` = 감속 후 정지(소프트) |

> ⚠️ 우선순위 최상. 다른 cmd 처리 중이어도 즉시 우선 처리. 진행 중이던 cmd는 `STEP_FAILED CONTROL_FAILED`로 취소됨.

**회신**: `evt/event EMERGENCY_STOP_TRIGGERED`

---

### 3.3 `cmd/gripper` — 그리퍼 제어

```json
{
  "messageId": "{uuid}",
  "correlationId": "{executionId}",
  "payload": {
    "width": 30.0,
    "force": 40.0
  }
}
```

| 필드 | 타입 | 단위 | 필수 | 설명 |
|------|------|------|------|------|
| `width` | float | mm | Y | 목표 그리퍼 폭. OnRobot 2FG7 기준 30~70mm 권장 |
| `force` | float | N | Y | 그립 힘. OnRobot 2FG7 기준 20~140 N |

> `OPEN` / `CLOSE` / `HOLD` 라벨은 사용하지 않음. width/force 절대값만.

**회신**: `evt/event GRIPPER_DONE` (성공) / `GRIPPER_FAILED` (실패)

---

### 3.4 `cmd/freedrive` — Free Drive 토글

```json
{
  "messageId": "{uuid}",
  "correlationId": "{requestId}",
  "payload": {
    "enabled": true,
    "timeoutSeconds": 300.0
  }
}
```

| 필드 | 타입 | 필수 | 기본 | 설명 |
|------|------|------|------|------|
| `enabled` | bool | Y | — | `true` = 활성, `false` = 비활성 |
| `timeoutSeconds` | float | N | 300.0 | `enabled=true`일 때 자동 만료 시간 (초). 만료 시 adapter가 자동 disable |

**회신**: `evt/freedrive` (active, reason, remainingSeconds)

---

### 3.5 `cmd/recover` — E-Stop / Protective-Stop 복구

```json
{
  "messageId": "{uuid}",
  "correlationId": "{requestId}",
  "payload": {
    "reason": "USER_REQUEST"
  }
}
```

| 필드 | 타입 | 필수 | 기본 | 설명 |
|------|------|------|------|------|
| `reason` | string | N | `"USER_REQUEST"` | 복구 사유. maintenance exit 시 `"MAINTENANCE_EXIT"` 권장 |

**회신**: `evt/event RECOVER_DONE` / `RECOVER_FAILED`

---

### 3.6 `cmd/run_program` — JOB 실행 (JOB-006)

```json
{
  "messageId": "{uuid}",
  "correlationId": "{executionId}",
  "payload": {
    "jobId": 401,
    "jobName": "포장 시나리오 A",
    "source": {
      "posX": 300.0, "posY": -200.0, "posZ": 50.0,
      "rotX": 180.0, "rotY": 0.0,   "rotZ": 90.0
    },
    "target": {
      "posX": -300.0, "posY": -200.0, "posZ": 50.0,
      "rotX": 180.0,  "rotY": 0.0,   "rotZ": -90.0
    },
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

| 필드 | 타입 | 단위 | 기본 | 설명 |
|------|------|------|------|------|
| `jobId` | int | — | — | backend 추적용. adapter는 echo만 |
| `jobName` | string | — | — | 로깅용 |
| `source.posX/Y/Z` | float | mm | — | pick 위치 (base_link 기준) |
| `source.rotX/Y/Z` | float | deg | — | pick TCP 자세 (RPY) |
| `target.posX/Y/Z` | float | mm | — | place 위치 |
| `target.rotX/Y/Z` | float | deg | — | place TCP 자세 |
| `homeName` | string | — | `"home"` | 시작/종료 home pose 이름 |
| `approachOffsetZ` | float | mm | 100.0 | source/target 위 approach 거리 (PTP→LIN 하강 패턴) |
| `speed` | float | 0~1 | 0.3 | velocity scale |
| `acceleration` | float | 0~1 | 0.3 | acceleration scale |
| `gripWidth` | float | mm | 37.5 | PICK 시 그리퍼 폭 (close) |
| `releaseWidth` | float | mm | 55.0 | PLACE 시 그리퍼 폭 (open). pre-pickup reset에도 사용 |
| `gripForce` | float | N | 40.0 | 그립 힘 (20~140 N) |
| `repeatCount` | int | — | 1 | source→target 반복 횟수 |

**adapter 내부 실행 순서** (repeatCount=1 기준):
```
PTP home
└─ loop ×N:
    1. PTP source approach (posZ + approachOffsetZ)
    2. gripper open (releaseWidth)        ← pre-pickup reset
    3. LIN source (하강)
    4. gripper close (gripWidth / gripForce)
    5. LIN source approach (상승)
    6. PTP target approach
    7. LIN target (하강)
    8. gripper open (releaseWidth)
    9. LIN target approach (상승)
PTP home
```

**회신**: `evt/event JOB_STARTED` (즉시) → `JOB_COMPLETED` / `JOB_FAILED` (최종 1회)

---

## 4. Robot → Backend (evt 토픽)

### 4.1 `evt/status` — 10Hz 상태 스트림 (retain=true)

```json
{
  "payload": {
    "robotStatus": "CONNECTED",
    "freeDriveActive": false,
    "motionState": "idle",
    "currentPosX": -486.9,
    "currentPosY": -109.15,
    "currentPosZ": 252.96,
    "currentRotX": 180.0,
    "currentRotY": 0.0,
    "currentRotZ": 90.0,
    "currentJointAngles": {
      "j1": 0.0, "j2": -90.0, "j3": 90.0,
      "j4": -90.0, "j5": -90.0, "j6": 0.0
    }
  }
}
```

| 필드 | 타입 | 설명 |
|------|------|------|
| `robotStatus` | enum | `CONNECTED` / `INITIALIZING` |
| `freeDriveActive` | bool | `motionState == "freedrive"`일 때 true |
| `motionState` | string | `idle` / `running_program` / `freedrive` / `error` |
| `currentPosX/Y/Z` | float (mm) | base_link 기준 TCP 위치 |
| `currentRotX/Y/Z` | float (deg) | base_link 기준 TCP RPY |
| `currentJointAngles` | object | joint 위치 (deg). 미수신 키는 누락 가능 |

---

### 4.2 `evt/event` — cmd 결과 회신

```json
{
  "correlationId": "{원본 cmd의 correlationId}",
  "payload": {
    "eventType": "STEP_COMPLETED",
    "result": "SUCCESS",
    "stepOrder": 1,
    "message": "",
    "errorCode": null
  }
}
```

| 필드 | 타입 | 설명 |
|------|------|------|
| `eventType` | enum | 아래 카탈로그 참조 |
| `result` | enum | `SUCCESS` / `FAILURE` (일부 eventType은 없음) |
| `stepOrder` | int | cmd/move 대응 시만 채움 |
| `message` | string | 실패 시 상세 메시지 |
| `errorCode` | string\|null | 실패 시 §6 카탈로그 참조 |
| `trigger` | string | `EMERGENCY_STOP_TRIGGERED`에만 — `"user"` / `"external"` |
| `actionType` | string | `STEP_STARTED`에만 — cmd/move의 actionType echo |
| `objectDetected` | bool | `GRIPPER_DONE`에만 — OnRobot grip_detected |
| `jobId` | int | `JOB_*`에만 |
| `stepsExecuted` | int | `JOB_COMPLETED`에만 |

**eventType 카탈로그**:

| eventType | result | 발생 상황 |
|-----------|--------|---------|
| `STEP_STARTED` | — | cmd/move 수신 직후 |
| `STEP_COMPLETED` | SUCCESS | cmd/move 이동 완료 |
| `STEP_FAILED` | FAILURE | cmd/move 이동 실패 |
| `EXECUTION_FAILED` | FAILURE | service 호출 자체 실패 |
| `EMERGENCY_STOP_TRIGGERED` | SUCCESS/FAILURE | cmd/stop 처리 완료 또는 외부 트리거 |
| `GRIPPER_DONE` | SUCCESS | cmd/gripper 성공 |
| `GRIPPER_FAILED` | FAILURE | cmd/gripper 실패 |
| `RECOVER_DONE` | SUCCESS | cmd/recover 성공 |
| `RECOVER_FAILED` | FAILURE | cmd/recover 실패 |
| `JOB_STARTED` | — | cmd/run_program 수신 직후 |
| `JOB_COMPLETED` | SUCCESS | cmd/run_program 전체 시퀀스 성공 |
| `JOB_FAILED` | FAILURE | cmd/run_program 시퀀스 실패 |
| `RECONNECTED` | — | adapter broker 재접속 |
| `DISCONNECTED` | — | adapter 종료 (LWT 또는 정상) |

---

### 4.3 `evt/safety` — SafetyMode 전이 (retain=true)

```json
{
  "payload": {
    "safetyMode": "PROTECTIVE_STOP",
    "modeId": 3,
    "previousMode": "NORMAL"
  }
}
```

| modeId | 이름 | modeId | 이름 |
|--------|------|--------|------|
| 1 | NORMAL | 8 | VIOLATION |
| 2 | REDUCED | 9 | FAULT |
| 3 | PROTECTIVE_STOP | 10 | VALIDATE_JOINT_ID |
| 4 | RECOVERY | 11 | UNDEFINED |
| 5 | SAFEGUARD_STOP | 12 | AUTOMATIC_MODE_SAFEGUARD_STOP |
| 6 | SYSTEM_EMERGENCY_STOP | 13 | SYSTEM_THREE_POSITION_ENABLING_STOP |
| 7 | ROBOT_EMERGENCY_STOP | | |

---

### 4.4 `evt/freedrive` — Free Drive 상태 (retain=true)

> ⚠️ 다른 `evt/event`와 달리 **`eventType` 필드 없음**. `active` 필드로 상태 판별.

```json
{
  "payload": {
    "active": true,
    "reason": "user_request",
    "remainingSeconds": 300.0
  }
}
```

| 필드 | 타입 | 설명 |
|------|------|------|
| `active` | bool | freedrive 활성 여부 |
| `reason` | string | `user_request` / `timeout` / `service_unavailable` / `service_failure` / `timeout_no_service` |
| `remainingSeconds` | float | active=true 시 timeout까지 남은 시간 (선택 필드) |

---

### 4.5 `system/heartbeat` — adapter 생존 확인 (1Hz)

```json
{
  "payload": {
    "robotId": "2019350996",
    "uptimeSec": 42.7
  }
}
```

backend가 30초 이상 못 받으면 adapter dead 추정.

---

## 5. HTTP API → MQTT 매핑

### 5.1 ROBOT-004 commandType별 변환

backend가 `POST /robots/{id}/commands` 수신 시 `commandType`에 따라 다른 cmd 토픽으로 변환:

| commandType | 발행 토픽 | payload | 회신 eventType |
|-------------|----------|---------|---------------|
| `MOVE_HOME` | `cmd/move` | `{actionType:"HOME", homeName: params.homeName ?? "home", speed, acceleration}` | `STEP_COMPLETED` / `STEP_FAILED` |
| `STOP` | `cmd/stop` | `{reason: params.reason, graceful: true}` | `EMERGENCY_STOP_TRIGGERED` |
| `EMERGENCY_STOP` | `cmd/stop` | `{reason: params.reason, graceful: false}` | `EMERGENCY_STOP_TRIGGERED` |
| `START` | `cmd/recover` | `{reason: params.reason ?? "USER_REQUEST"}` | `RECOVER_DONE` / `RECOVER_FAILED` |
| ~~`PAUSE`~~ | — | 1차 MVP 폐기 | — |
| ~~`RESUME`~~ | — | 1차 MVP 폐기 | — |

> `parameters.speed`는 `MOVE_HOME`에만 의미 있음. `START`/`STOP`/`EMERGENCY_STOP`은 `reason`만.

### 5.2 ROBOT-006 — 전용 정지

`POST /robots/{id}/stop` → `cmd/stop {reason, graceful: false}` (하드스톱 고정)

### 5.3 JOB-006 step 배열 → cmd/run_program 변환

DB의 명세 §8 step 배열에서 추출:

| step 배열 필드 | cmd/run_program 필드 |
|---------------|---------------------|
| `actionType="PICK"`의 `posX/Y/Z + rotX/Y/Z` | `source.{posX/Y/Z, rotX/Y/Z}` |
| `actionType="PLACE"`의 `posX/Y/Z + rotX/Y/Z` | `target.{posX/Y/Z, rotX/Y/Z}` |
| `actionType="HOME"`의 homeName | `homeName` (기본: `"home"`) |
| `PICK` step의 gripAction width | `gripWidth` (기본: 37.5) |
| `PLACE` step의 gripAction width | `releaseWidth` (기본: 55.0) |
| step 별도 필드 또는 metadata | `gripForce` (기본: 40.0), `approachOffsetZ` (기본: 100.0) |
| recipe-level 반복 필드 | `repeatCount` (기본: 1) |

**1차 MVP 제약**: PICK 1개 + PLACE 1개 (+ optional HOME) 형태만 허용.

### 5.4 SIMULATED 로봇

`serial_number LIKE 'SIM-%'` + `mqtt_topic IS NULL`이면 **cmd/* MQTT 발행 안 함**.  
backend 내부 시뮬레이터가 `robot_status` 직접 갱신 + evt/event 동등 결과를 내부 생성.

---

## 6. errorCode 카탈로그

| errorCode | 의미 | 발생 토픽 |
|-----------|------|---------|
| `BR-001` | emergency_stop service 가용 불가 | cmd/stop |
| `BR-002` | move_to_pose action server 가용 불가 | cmd/move |
| `BR-003` | send_goal 실패 | cmd/move |
| `BR-004` | action server goal reject | cmd/move |
| `BR-005` | SetGripper service 가용 불가 / timeout | cmd/gripper |
| `BR-006` | recover service 가용 불가 | cmd/recover |
| `BR-007` | SaveProgram / RunProgram service 가용 불가 | cmd/run_program |
| `RB-100` | move plan/controller 실패 (message에 상세) | cmd/move |
| `RB-200` | gripper hardware timeout 또는 success=false | cmd/gripper |
| `RB-300` | recover 후 SafetyMode NORMAL 미복귀 | cmd/recover |
| `RB-400` | RunProgram step 실패 (message에 step 상세) | cmd/run_program |

- `BR-*` = adapter(bridge) 측 가용성 문제 → 재시도 / 장애 알림
- `RB-*` = robot / planner / gripper 측 실행 문제 → 사용자 알림

---

## 7. Backend 구현 핵심 규칙

### 7.1 cmd publish 시

```
1. messageId = UUID v7 신규 생성
2. correlationId = executionId 또는 HTTP Idempotency-Key
3. cmd publish
4. HTTP 즉시 200 응답 (executionId 반환)   ← blocking 금지
5. evt/event 비동기 수신 → DB 갱신 + WebSocket broadcast
```

### 7.2 재송신 시

```
같은 messageId 유지 (새 UUID 생성 금지)
→ adapter LRU 캐시(1024)가 dedup → 로봇 이중 처리 방지
```

### 7.3 evt 수신 subscribe 목록

```
omnikit/+/evt/event
omnikit/+/evt/status      (retain — connect 직후 snapshot 1개 자동 도착)
omnikit/+/evt/safety      (retain — 동일)
omnikit/+/evt/freedrive   (retain — 동일)
omnikit/system/heartbeat
```

### 7.4 evt 처리 timeout

evt가 미도착 시 backend 자체 정책:
- 30초 후 STALE 처리
- `alerts` 행 INSERT
- frontend에 timeout WebSocket 알림

---

## 8. 전체 흐름 예시 (JOB 실행)

```
Frontend  →  Backend (HTTP)
  POST /jobs/401/execute  {robotId: 12, repeatCount: 1}
  Idempotency-Key: 0196...exec

Backend (DB)
  recipe_log INSERT {status: 'RUNNING', executionId}
  robot_status UPDATE {operation_status: 'RUNNING'}

Backend  →  Mosquitto (MQTT publish)
  topic:  omnikit/2019350996/cmd/run_program
  msg:    {messageId, correlationId: executionId,
           payload: {jobId:401, source:{...}, target:{...}, repeatCount:1}}

Backend  →  Frontend (HTTP 응답)
  200 OK  {executionId, status:'RUNNING'}

Robot Adapter  ←  Mosquitto
  rx cmd/run_program → envelope validate → dedup → handler

Robot Adapter  →  Mosquitto (evt publish)
  topic: omnikit/2019350996/evt/event
  msg:   {correlationId: executionId, payload: {eventType:'JOB_STARTED', jobId:401}}

  [ext_control 실행: PTP home → pickup → place → PTP home]

  topic: omnikit/2019350996/evt/event
  msg:   {correlationId: executionId,
           payload: {eventType:'JOB_COMPLETED', result:'SUCCESS', stepsExecuted:11}}

Backend  ←  Mosquitto
  rx JOB_STARTED  → recipe_log UPDATE {status: 'STARTED'}
  rx JOB_COMPLETED → recipe_log UPDATE {status: 'COMPLETED', endedAt}
                   + robot_status UPDATE {operation_status: 'IDLE'}
                   + WebSocket broadcast

Frontend  ←  WebSocket
  {type: 'job.execution.completed', jobId: 401, status: 'COMPLETED'}
```
