# 로봇·그리퍼·Job 인터페이스 명세

> 작성 기준: 백엔드 REST API, ROS 액션/서비스 정의, DB 엔티티 분석 결과  
> MVP 단계에서 MQTT 포워딩 및 상태 수신 로직은 **미구현** (SimulatorTickWorker로 대체)

---

## 목차

### 로봇·그리퍼
1. [전체 데이터 흐름](#1-전체-데이터-흐름)
2. [로봇 상태 — Robot → Server](#2-로봇-상태--robot--server)
3. [로봇 명령 — Server → Robot](#3-로봇-명령--server--robot)
4. [그리퍼 상태 — Robot → Server](#4-그리퍼-상태--robot--server)
5. [그리퍼 명령 — Server → Robot](#5-그리퍼-명령--server--robot)
6. [그리퍼 장착·탈착 — Frontend → Server](#6-그리퍼-장착탈착--frontend--server)
7. [그리퍼 파라미터 유효 범위](#7-그리퍼-파라미터-유효-범위)
8. [WebSocket 실시간 이벤트 — 로봇·그리퍼](#8-websocket-실시간-이벤트--로봇그리퍼)

### Job
9. [Job 도메인 구조](#9-job-도메인-구조)
10. [Job 상태 머신](#10-job-상태-머신)
11. [Job REST API 엔드포인트](#11-job-rest-api-엔드포인트)
12. [Job 요청·응답 스키마](#12-job-요청응답-스키마)
13. [Job 실행 흐름](#13-job-실행-흐름)
14. [WebSocket 실시간 이벤트 — Job](#14-websocket-실시간-이벤트--job)
15. [ROS 액션·서비스 정의](#15-ros-액션서비스-정의)
16. [MQTT 연동 (미구현 / 설계)](#16-mqtt-연동-미구현--설계)

### 공통
17. [에러 코드](#17-에러-코드)
18. [미구현 항목 및 TODO](#18-미구현-항목-및-todo)
19. [관련 파일](#19-관련-파일)

---

## 1. 전체 데이터 흐름

```
[Frontend]
    │  REST API (명령 송신, 상태 조회)
    │  WebSocket (상태 실시간 수신)
    ▼
[Backend Server]
    │  MQTT publish  ← (미구현)
    │  MQTT subscribe ← (미구현)
    ▼
[MQTT Broker]
    │
    ▼
[ROS2 Bridge Node]  ──►  SetGripper.srv / RunScenario.action / MoveToPose.action
    │                    (omni_kit/src/interfaces/voice_robot_interfaces)
    ▼
[Robot (UR5 / Dobot CR5)]
    └── OnRobot 2FG Gripper (Modbus RTU via RS485)
```

---

## 2. 로봇 상태 — Robot → Server

로봇이 주기적으로 서버에 publish 해야 하는 상태 데이터.  
ROS 메시지 정의: `omni_kit/src/interfaces/voice_robot_interfaces/msg/RobotState.msg`

### RobotState (ROS msg → MQTT payload)

| 필드 | 타입 | 설명 |
|------|------|------|
| `robot_name` | string | 로봇 식별자 (DB `serial_number` 또는 `mqtt_topic`과 매핑) |
| `tcp_pose` | geometry_msgs/Pose | 현재 TCP 위치·자세 (position x/y/z + orientation x/y/z/w) |
| `joint_positions` | float64[] | 각 관절 각도 (rad) |
| `freedrive_active` | bool | 프리드라이브 활성 여부 |
| `emergency_stopped` | bool | 비상정지 여부 |
| `protective_stopped` | bool | 보호정지 여부 |
| `current_program` | string | 현재 실행 중인 프로그램명 |

### 서버 DB 매핑 (`robot_status` 테이블)

| DB 컬럼 | 소스 필드 | 비고 |
|---------|----------|------|
| `connection_status` | MQTT 연결 감지 | 메시지 수신 여부로 판단 |
| `operation_status` | `emergency_stopped`, `protective_stopped`, `current_program` 조합 | IDLE / RUNNING / STOPPED / ERROR 등 |
| `free_drive_active` | `freedrive_active` | |
| `updated_at` | 메시지 수신 시각 | |

---

## 3. 로봇 명령 — Server → Robot

REST API로 명령 수신 후 MQTT로 로봇에 포워딩해야 하는 데이터.

### 단일 로봇 명령 (`POST /api/v1/robots/{robotId}/commands`)

**요청 (Frontend → Server)**

```json
{
  "commandType": "START",
  "parameters": {}
}
```

**commandType 허용값 및 상태 전이**

| commandType | 전이 후 상태 | 설명 |
|-------------|------------|------|
| `START` | `RUNNING` | 프로그램 시작 (→ cmd/recover) |
| ~~`PAUSE`~~ | ~~`PAUSED`~~ | **1차 MVP 폐기** |
| ~~`RESUME`~~ | ~~`RUNNING`~~ | **1차 MVP 폐기** |
| `STOP` | `STOPPED` | 정상 정지 (→ cmd/stop graceful) |
| `EMERGENCY_STOP` | `STOPPED` | 비상정지 (→ cmd/stop 하드) |
| `MOVE_HOME` | `RUNNING` | 홈 포지션 이동 (→ cmd/move HOME) |

**MQTT 포워딩 페이로드 (Server → Robot, 미구현)**

```json
{
  "commandType": "START",
  "parameters": {},
  "issuedAt": "2026-05-13T10:00:00Z",
  "issuedBy": "uuid-of-user"
}
```

**응답 (Server → Frontend)**

```json
{
  "robotId": 1,
  "commandType": "START",
  "executionMode": "SIMULATED",
  "operationStatus": "RUNNING",
  "acceptedAt": "2026-05-13T10:00:00Z"
}
```

> 헤더: `Idempotency-Key` 필수

### 배치 명령 (`POST /api/v1/robots/batch/commands`)

```json
{
  "robotIds": [1, 2, 3],
  "commandType": "STOP",
  "parameters": {},
  "confirmText": "BATCH_COMMAND"
}
```

### 로봇 정지 (`POST /api/v1/robots/{robotId}/stop`)

```json
{
  "reason": "작업 완료",
  "confirmText": "STOP"
}
```

---

## 4. 그리퍼 상태 — Robot → Server

ROS 그리퍼 드라이버가 구독하는 `/fg_status` (FGStatus) 토픽을 MQTT를 통해 서버로 올려야 한다.

### GripperStatus (ROS topic → MQTT payload)

| 필드 | 타입 | 설명 |
|------|------|------|
| `connection_status` | bool | 그리퍼 연결 여부 |
| `object_detected` | bool | 물체 감지 여부 (`grip_detected` 상태 비트) |
| `current_width_mm` | float | 현재 그리퍼 너비 (mm) |
| `busy` | bool | 동작 중 여부 |

### 서버 DB 매핑 (`gripper_status` 테이블)

| DB 컬럼 | 소스 필드 | 비고 |
|---------|----------|------|
| `connection_status` | `connection_status` | boolean |
| `updated_at` | 메시지 수신 시각 | |

> **주의**: `object_detected` 는 현재 DB/DTO에 없음 → 필요 여부 팀 확인 필요

---

## 5. 그리퍼 명령 — Server → Robot

### 그리퍼 동작 명령 (`POST /api/v1/robots/{robotId}/gripper/commands`)

**요청 (Frontend → Server)**

```json
{
  "width": 50.0,
  "force": 20.0
}
```

| 필드 | 단위 | 범위 |
|------|------|------|
| `width` | mm | `0 ~ strokeMm` |
| `force` | N | `gripForceMinN ~ gripForceMaxN` |

**ROS `SetGripper.srv` 번역 (Server → ROS Bridge)**

```
Request:
  string  action      # "close" | "open" | "stop"
  float32 width_mm    # width 필드 그대로
  float32 force_n     # force 필드 그대로

Response:
  bool    success
  bool    object_detected
  string  message
```

> force_n → 퍼센트(0~100) 변환은 `gripper_service_node.py` 에서 처리

**UR5 / OnRobot 2FG7** (`gripper_service_node.py` 기준)

| 파라미터 | 기본값 | 범위 |
|---------|-------|------|
| grip width (close) | 30 mm | 30 ~ 70 mm |
| release width (open) | 70 mm | 30 ~ 70 mm |
| force | 40.0 N | 20 ~ 140 N |
| grip timeout | 5 s | — |

> MQTT `cmd/gripper` payload는 `width` + `force`만. speed는 adapter 내부 고정값.

**Dobot CR5 / 2FG14** (`fg14_gripper.py` 기준)

| 파라미터 | 기본값 |
|---------|-------|
| open width | 80 mm |
| close width | 20 mm |
| default force | 40.0 N |
| grip timeout | 5 s |

**응답 (Server → Frontend)**

```json
{
  "robotId": 1,
  "gripperId": 2,
  "assignmentId": 10,
  "width": 50.0,
  "force": 20.0,
  "executionMode": "SIMULATED",
  "acceptedAt": "2026-05-13T10:00:00Z"
}
```

> **전제 조건**: 그리퍼 장착 상태 (`assignmentId` NOT NULL), Free Drive 비활성

---

## 6. 그리퍼 장착·탈착 — Frontend → Server

> **공통 전제**: 로봇이 반드시 **MAINTENANCE** 상태여야 한다.  
> 헤더: `Idempotency-Key` 필수

### 장착 (`POST /api/v1/robots/{robotId}/gripper-attach`)

**요청**

```json
{
  "gripperId": 2,
  "confirmText": "ATTACH_GRIPPER"
}
```

**서버 처리 순서**

1. `confirmText == "ATTACH_GRIPPER"` 검증
2. 로봇 상태 `MAINTENANCE` 확인
3. 현재 장착된 그리퍼 없음 확인
4. 그리퍼 존재·같은 사이트·미삭제 확인
5. 해당 그리퍼가 다른 로봇에 점유되지 않았음 확인
6. `robot_gripper_assignment` INSERT (`work_type = true`)
7. `robot_status.robot_gripper_assignment_id` 업데이트
8. 감사 로그 기록 + WebSocket broadcast

**응답**

```json
{
  "assignmentId": 10,
  "robotId": 1,
  "gripperId": 2,
  "workType": "ATTACH",
  "performedBy": "uuid-of-user",
  "createdAt": "2026-05-13T10:00:00Z",
  "gripper": {
    "gripperId": 2,
    "serialNumber": "SN-001",
    "model": { "manufacturer": "OnRobot", "modelName": "2FG14" }
  }
}
```

### 탈착 (`POST /api/v1/robots/{robotId}/gripper-detach`)

**요청**

```json
{ "confirmText": "DETACH_GRIPPER" }
```

**서버 처리 순서**

1. `confirmText == "DETACH_GRIPPER"` 검증
2. 로봇 상태 `MAINTENANCE` 확인
3. 현재 그리퍼 장착 상태 확인 (`work_type = true`)
4. `robot_gripper_assignment` INSERT (`work_type = false`)
5. `robot_status.robot_gripper_assignment_id = NULL`
6. 감사 로그 기록 + WebSocket broadcast

**응답**: 장착과 동일 구조, `workType: "DETACH"`

---

## 7. 그리퍼 파라미터 유효 범위

그리퍼 명령 전송 전 `gripper_model` 값으로 범위를 확인해야 한다.

| 필드 | 설명 | 명령 적용 |
|------|------|----------|
| `stroke_mm` | 최대 너비 | `width` 상한 |
| `grip_force_min_n` | 최소 파지력 (N) | `force` 하한 |
| `grip_force_max_n` | 최대 파지력 (N) | `force` 상한 |
| `grip_width_ranges_json` | 허용 너비 범위 (JSONB) | 추가 범위 검증 |
| `payload_force_fit_kg` | 최대 페이로드 (kg) | 물체 중량 검증 시 참조 |
| `is_external_grip` | 외부 파지 여부 | 명령 방향 결정 |
| `is_finger_inward` | 내향 핑거 여부 | open/close 방향 결정 |

---

## 8. WebSocket 실시간 이벤트 — 로봇·그리퍼

### WS-001: 로봇 상태 업데이트

| 구독 경로 | 설명 |
|----------|------|
| `/ws/robots/{robotId}/status` | 단일 로봇 구독 |
| `/ws/robots/status?robotIds=1,2,3` | 다중 로봇 구독 |

```json
{
  "type": "robot.status.updated",
  "robotId": 1,
  "connectionStatus": "ONLINE",
  "operationStatus": "IDLE",
  "currentExecutionId": null,
  "attachedGripperId": 2,
  "freeDriveActive": false,
  "freeDriveStartedAt": null,
  "freeDriveStartedBy": null,
  "freeDriveExpiresAt": null,
  "updatedAt": "2026-05-13T10:00:00Z"
}
```

**`operationStatus` 허용값**: `IDLE` / `RUNNING` / `PAUSED` / `STOPPED` / `ERROR` / `MAINTENANCE`  
**`connectionStatus` 허용값**: `ONLINE` / `OFFLINE`

**구독 권한**

| 역할 | 범위 |
|------|------|
| Admin | 전체 로봇 |
| Manager | 본인 그룹 로봇만 |
| Operator | 구독 불가 |

---

## 9. Job 도메인 구조

```
Recipe (Job 정의)
  │  1:N
  ├── RecipeStep  ──(N:1)──  Step (재사용 스텝 카탈로그)
  │
  │  1:N
  └── RobotRecipe (실행 인스턴스)  ──(N:1)──  Robot
        │  1:N
        └── RecipeLog (실행 타임라인 로그)
```

| 엔티티 | DB 테이블 | 역할 |
|--------|----------|------|
| `Recipe` | `recipe` | Job 정의. `DRAFT` / `PUBLISHED` / `ARCHIVED` |
| `RecipeStep` | `recipe_step` | Recipe ↔ Step 매핑 (순서 포함) |
| `Step` | `step` | 재사용 스텝 카탈로그 (관절 각도, 액션 타입) |
| `RobotRecipe` | `robot_recipe` | 실행 인스턴스 (`executionId = robotRecipeId`) |
| `RecipeLog` | `recipe_log` | 실행 상태 변화 로그 (append-only) |

---

## 10. Job 상태 머신

### Recipe 라이프사이클

```
DRAFT ──[publish]──► PUBLISHED
  ▲                      │
  └──[JOB-004 fork]──────┘   (PUBLISHED 직접 수정 불가)

Any ──[JOB-005 삭제]──► ARCHIVED
```

| 상태 | 수정 | 실행 조건 |
|------|------|----------|
| `DRAFT` | in-place 수정 가능 | 로봇 `MAINTENANCE` |
| `PUBLISHED` | 수정 시 fork → 새 DRAFT | 로봇 `IDLE` |
| `ARCHIVED` | 불가 | 실행 불가 |

### 실행 가능 매트릭스

| Recipe 상태 | 로봇 상태 | 결과 |
|------------|---------|------|
| `DRAFT` | `MAINTENANCE` | ✅ 테스트 실행 |
| `PUBLISHED` | `IDLE` | ✅ 운영 실행 |
| `ARCHIVED` | 무관 | ❌ `JOB_001` |
| 그 외 조합 | | ❌ `JOB_006` |
| 무관 | `free_drive_active = true` | ❌ `ROBOT_010` |

### 실행 상태 전이 (RecipeLog)

```
RUNNING ──[완료]──► SUCCESS
   │
   ├──[에러]──► FAILED
   ├──[수동 정지]──► STOPPED
   └──[일시정지]──► PAUSED
```

실행 상태는 `recipe_log.title` 최신값으로 결정된다.

---

## 11. Job REST API 엔드포인트

### Job 관리 (`/api/v1/jobs`)

| 코드 | 메서드 | 경로 | 설명 |
|------|--------|------|------|
| JOB-001 | GET | `/jobs` | Job 목록 (페이징, 키워드 검색) |
| JOB-002 | POST | `/jobs` | Job 생성 (항상 DRAFT) |
| JOB-003 | GET | `/jobs/{jobId}` | Job 상세 (스텝 포함) |
| JOB-004 | PUT | `/jobs/{jobId}` | Job 수정 (DRAFT: in-place, PUBLISHED: fork) |
| JOB-005 | DELETE | `/jobs/{jobId}` | Job 삭제 (ARCHIVED 소프트 삭제) |
| JOB-006 | POST | `/jobs/{jobId}/execute` | 단일 로봇 실행 |
| JOB-007 | POST | `/jobs/{jobId}/validate` | 실행 전 유효성 검사 (DB 쓰기 없음) |
| JOB-008 | POST | `/jobs/{jobId}/execute/batch` | 다중 로봇 일괄 실행 |
| JOB-009 | POST | `/jobs/{jobId}/preview` | 스텝 미리보기 + 유효성 검사 |

### 실행 이력 (`/api/v1/executions`)

| 코드 | 메서드 | 경로 | 설명 |
|------|--------|------|------|
| EXEC-001 | GET | `/executions` | 실행 이력 목록 (admin/manager만) |
| EXEC-002 | GET | `/executions/{executionId}` | 실행 상세 + 로그 타임라인 |

> 실행 엔드포인트는 헤더 `Idempotency-Key` 필수

---

## 12. Job 요청·응답 스키마

### Job 생성 (`JOB-002`)

**요청 `JobCreateRequest`**

```json
{
  "name": "키팅 작업 A",
  "description": "부품 집어서 트레이에 배치",
  "editorMode": "SEQUENTIAL",
  "smartskill": false,
  "steps": [
    {
      "stepOrder": 1,
      "name": "홈 이동",
      "actionType": "HOME",
      "motionType": "MOVEJ",
      "motor1": 0, "motor2": -90, "motor3": 0,
      "motor4": -90, "motor5": 0, "motor6": 0
    }
  ]
}
```

**스텝 필드 제약**

| 필드 | 제약 | 설명 |
|------|------|------|
| `stepOrder` | NotNull, 1-based, 중복 불가 | 실행 순서 |
| `name` | NotBlank, max 100 | 스텝 이름 |
| `actionType` | NotBlank, max 50 | 아래 표 참조 |
| `motionType` | nullable | `MOVEL` / `MOVEJ` / `null` |
| `motor1~motor6` | -360 ~ 360, nullable | 관절 각도 (도) |

**actionType 허용값**

| 값 | 설명 |
|----|------|
| `PICK` | 물체 집기 |
| `PLACE` | 물체 내려놓기 |
| `HOME` | 홈 포지션 이동 |
| `WAIT` | 대기 |
| `GRIP_OPEN` | 그리퍼 열기 |
| `GRIP_CLOSE` | 그리퍼 닫기 |
| `MOVE` | 이동 |

---

### Job 응답 (`JOB-003`)

```json
{
  "jobId": 1,
  "ownerUserId": "uuid",
  "name": "키팅 작업 A",
  "description": "...",
  "status": "DRAFT",
  "smartskill": false,
  "copyFrom": null,
  "editorMode": "SEQUENTIAL",
  "steps": [
    {
      "stepId": 10,
      "stepOrder": 1,
      "name": "홈 이동",
      "actionType": "HOME",
      "motionType": "MOVEJ",
      "motor1": 0, "motor2": -90, "motor3": 0,
      "motor4": -90, "motor5": 0, "motor6": 0
    }
  ],
  "createdAt": "2026-05-13T10:00:00Z"
}
```

---

### 단일 실행 (`JOB-006`)

**요청**

```json
{ "robotId": 1, "repeatCount": 3 }
```

**응답**

```json
{
  "executionId": 42,
  "robotId": 1,
  "robotName": "UR5-001",
  "jobId": 1,
  "jobName": "키팅 작업 A",
  "status": "RUNNING",
  "repeatCount": 3,
  "startedAt": "2026-05-13T10:00:00Z"
}
```

---

### 일괄 실행 (`JOB-008`)

**요청**

```json
{
  "robotIds": [1, 2, 3],
  "repeatCount": 1,
  "confirmText": "EXECUTE_SELECTED_ROBOTS"
}
```

**응답**

```json
{
  "jobId": 1,
  "jobName": "키팅 작업 A",
  "results": [
    { "robotId": 1, "robotName": "UR5-001", "accepted": true, "executionId": 42, "status": "RUNNING", "message": null },
    { "robotId": 2, "robotName": "Dobot-001", "accepted": false, "executionId": null, "status": "REJECTED", "message": "Robot is not in IDLE state" }
  ]
}
```

---

### 유효성 검사 (`JOB-007`)

**요청**: `{ "robotId": 1 }`

**응답**

```json
{
  "valid": false,
  "errors": [
    { "code": "JOB_006", "target": "robot.operationStatus", "message": "PUBLISHED recipe requires IDLE robot" }
  ],
  "warnings": []
}
```

---

### 미리보기 (`JOB-009`)

**응답**

```json
{
  "jobId": 1, "jobName": "키팅 작업 A",
  "robotId": 1, "robotName": "UR5-001",
  "totalSteps": 5,
  "estimatedDurationSeconds": 10,
  "steps": [ ],
  "validation": { }
}
```

> `estimatedDurationSeconds = steps.size() × 2` (MVP 추정값)

---

### 실행 이력 쿼리 파라미터 (`EXEC-001`)

| 파라미터 | 타입 | 설명 |
|---------|------|------|
| `robotId` | Long | 로봇 필터 |
| `jobId` | Long | Job 필터 |
| `status` | String | `RUNNING` / `SUCCESS` / `FAILED` / `STOPPED` / `PAUSED` |
| `jobName` | String | 키워드 |
| `from` / `to` | OffsetDateTime | 시작 시각 범위 |
| `page` / `size` | Integer | 페이징 |

---

### 실행 상세 (`EXEC-002`)

```json
{
  "executionId": 42,
  "robotId": 1, "robotName": "UR5-001",
  "jobId": 1, "jobName": "키팅 작업 A",
  "status": "SUCCESS",
  "repeatCount": 3,
  "startedAt": "2026-05-13T10:00:00Z",
  "endedAt": "2026-05-13T10:00:10Z",
  "triggeredBy": "uuid-of-user",
  "resultMessage": "SIMULATED_AUTO_COMPLETE",
  "stepLogs": [
    { "stepLogId": 100, "title": "RUNNING", "severity": "INFO", "userId": "uuid", "content": "{\"repeatCount\":3}", "createdAt": "2026-05-13T10:00:00Z" },
    { "stepLogId": 101, "title": "SUCCESS", "severity": "INFO", "userId": "uuid", "content": "{\"reason\":\"SIMULATED_AUTO_COMPLETE\"}", "createdAt": "2026-05-13T10:00:10Z" }
  ]
}
```

---

## 13. Job 실행 흐름

### 단일 실행 (`JOB-006`) 내부 처리 순서

```
1. Idempotency-Key 중복 체크
2. Recipe 로드 (사이트 스코프 검증)
3. Robot 로드 (그룹 스코프 검증)
4. RobotStatus 조회
5. doValidate():
   ├─ 스텝 존재 여부
   ├─ Recipe 상태 × Robot 상태 매트릭스
   ├─ Free Drive 활성 여부
   └─ 모터 각도 범위 [-360, 360]
6. RobotRecipe INSERT (executionId 생성)
7. RobotStatus UPDATE:
   ├─ DRAFT → operation_status = MAINTENANCE
   └─ PUBLISHED → operation_status = RUNNING
8. RecipeLog INSERT (title=RUNNING, content={"repeatCount": N})
9. WebSocket broadcast (WS-001 + WS-002)
10. JobExecuteResponse 반환
```

### PUBLISHED 수정 시 Fork 정책

```
PUT /jobs/{jobId}  (PUBLISHED 상태)
  └─ 원본 Recipe: PUBLISHED 유지
  └─ NEW Recipe 생성: status=DRAFT, copy_from=원본 recipeId
  └─ 새 DRAFT의 JobDetail 반환
```

---

## 14. WebSocket 실시간 이벤트 — Job

### WS-002: 실행 진행 상황

| 구독 경로 | 설명 |
|----------|------|
| `/ws/executions/{executionId}` | 단일 실행 구독 |
| `/ws/executions?executionIds=42,43` | 다중 실행 구독 |

트리거: 실행 상태 변경 (RUNNING → SUCCESS / FAILED / STOPPED)

```json
{
  "executionId": 42,
  "robotId": 1,
  "jobId": 1,
  "status": "SUCCESS",
  "currentStepOrder": null,
  "totalSteps": null,
  "progressPercent": null,
  "message": "SIMULATED_AUTO_COMPLETE",
  "updatedAt": "2026-05-13T10:00:10Z"
}
```

> `currentStepOrder`, `totalSteps`, `progressPercent` 는 MVP에서 `null` — 실제 MQTT 연동 시 채워짐

**구독 권한**

| 역할 | 수신 범위 |
|------|----------|
| Admin | 전체 실행 |
| Manager | 수신 불가 |
| Operator | 본인이 트리거한 실행만 |

---

## 15. ROS 액션·서비스 정의

### RunScenario.action (Job 실행)

경로: `omni_kit/src/interfaces/voice_robot_interfaces/action/RunScenario.action`

```
# Goal
string scenario_name          # Recipe.name 매핑

---
# Result
bool    success
float32 total_duration_sec
string  final_message

---
# Feedback
uint32  step_index
uint32  total_steps
string  current_step_description
string  status                # RUNNING | SUCCESS | FAILED 등
```

---

### MoveToPose.action (스텝별 모션)

경로: `omni_kit/src/interfaces/voice_robot_interfaces/action/MoveToPose.action`

```
# Goal
string                    reference_frame       # "base" | "tool" | "home"
geometry_msgs/Vector3     position_mm
geometry_msgs/Vector3     orientation_rpy_deg
string                    motion_type           # "PTP" (MOVEJ) | "LIN" (MOVEL)
float64                   vel_scale             # 0.0~1.0
float64                   acc_scale             # 0.0~1.0
bool                      dry_run               # true = 계획만, 미실행
string                    home_name

---
# Result
bool    success
string  message
float64 planning_time_sec
float64 execution_time_sec

---
# Feedback
float32 progress    # 0.0~1.0
string  phase       # "planning" | "executing"
```

**Step → MoveToPose 변환**

| Step 필드 | MoveToPose 필드 |
|----------|----------------|
| `motionType = MOVEJ` | `motion_type = "PTP"` |
| `motionType = MOVEL` | `motion_type = "LIN"` |
| `motor1~motor6` | 관절 각도 → `position_mm` (좌표 변환 필요) |
| `actionType = HOME` | `home_name` 설정 |

---

### SetGripper.srv (그리퍼 동작)

경로: `omni_kit/src/interfaces/voice_robot_interfaces/srv/SetGripper.srv`

```
# Request
string  action      # "close" | "open" | "stop"
float32 width_mm
float32 force_n

---
# Response
bool    success
bool    object_detected
string  message
```

---

### RunProgram.srv (프로그램 실행, Phase 4)

경로: `omni_kit/src/interfaces/voice_robot_interfaces/srv/RunProgram.srv`

```
# Request
string                    program_name
uint32                    repeat_count          # 0 = 1회
float64                   vel_scale_override    # 0 = 기본값
float64                   acc_scale_override
geometry_msgs/PoseStamped source_pose_override
geometry_msgs/PoseStamped target_pose_override

---
# Response
bool    success
string  message
uint32  steps_executed
```

---

## 16. MQTT 연동 (미구현 / 설계)

### 현재 상태 (MVP)

`SimulatorTickWorker` 가 MQTT를 대체한다:
- 2초마다 폴링
- `robot_status.operation_status = RUNNING` 이고 시뮬레이션 로봇인 경우
- 실행 시작 후 5초 경과 → `SUCCESS` 자동 완료

**실제 로봇 판별 기준**

| 조건 | 구분 |
|------|------|
| `mqtt_topic IS NULL` | 시뮬레이션 |
| `serial_number LIKE 'SIM-%'` | 시뮬레이션 |
| 위 조건 외 | 실제 로봇 |

---

### MQTT 토픽 · 페이로드 명세

> **→ [`docs/mqtt_bridge/mqtt_data_reference.md`](mqtt_bridge/mqtt_data_reference.md) 참조** (SSOT)
>
> 토픽 네이밍(`omnikit/{robotId}/cmd/*`, `omnikit/{robotId}/evt/*`), 전체 페이로드 스키마,
> Envelope 규칙, errorCode 카탈로그, HTTP API → MQTT 매핑 매트릭스 모두 해당 파일에 있음.

---

### SimulatorTickWorker → MQTT Adapter 교체 계획

```
현재:  SimulatorTickWorker (2초 폴링, DB 직접 변경)
향후:  MqttExecutionAdapter
        ├─ subscribe("robot/+/execution/+/status")
        ├─ subscribe("robot/+/status")
        ├─ on message → RecipeLog INSERT / RobotStatus UPDATE / GripperStatus UPDATE
        └─ broadcastRobotStatus() + broadcastExecutionProgress()
```

교체 시 WebSocket broadcast 로직은 동일하게 재사용 가능하다.

---

## 17. 에러 코드

| 코드 | HTTP | 발생 조건 |
|------|------|----------|
| `JOB_001` | 404 | Recipe 없음, 다른 사이트, 또는 ARCHIVED |
| `JOB_002` | 400 | editorMode 오류, 스텝 유효성 실패, 이름 중복 |
| `JOB_003` | 400 | 유효성 검사 실패 |
| `JOB_004` | 400 | 모터 각도 범위 초과 [-360, 360] 또는 motionType 오류 |
| `JOB_005` | 409 | 사이트 내 Job 이름 중복 |
| `JOB_006` | 409 | Recipe 상태 × 로봇 상태 불일치 |
| `EXEC_001` | 404 | RobotRecipe 없음 |
| `ROBOT_010` | 409 | Free Drive 활성 상태에서 명령/실행 시도 |
| `ROBOT_013` | 409 | 그리퍼 미장착 상태에서 그리퍼 명령 시도 |

---

## 18. 미구현 항목 및 TODO

| 항목 | 위치 | 내용 |
|------|------|------|
| MQTT 수신 핸들러 | `backend/.../omnikit/` | 로봇 상태 구독 → `robot_status` 업데이트 |
| MQTT 송신 로직 | `RobotCommandService`, `RobotGripperCommandService` | `commandType` → MQTT publish |
| 그리퍼 상태 MQTT 업로드 | ROS Bridge Node | `/fg_status` → MQTT publish |
| `object_detected` 처리 | `gripper_status` 테이블 및 DTO | DB 컬럼 추가 여부 결정 필요 |
| `parameters` 스펙 확정 | `RobotCommandRequest.parameters` | `MOVE_HOME` 등 각 명령별 파라미터 정의 필요 |
| WS-002 스텝 진행 필드 | `ExecutionProgressEvent` | `currentStepOrder`, `totalSteps`, `progressPercent` MQTT 연동 시 채워야 함 |
| SimulatorTickWorker 교체 | `simulator/SimulatorTickWorker.java` | 실제 로봇 연동 시 MqttExecutionAdapter로 대체 |

---

## 19. 관련 파일

### MQTT 통신 (SSOT)

| 파일 | 설명 |
|------|------|
| `docs/mqtt_bridge/mqtt_data_reference.md` | 토픽 목록 · 페이로드 스키마 · HTTP→MQTT 매핑 · errorCode 카탈로그 |
| `docs/mqtt_bridge/backend_handoff.md` | 로봇 어댑터 책임 범위 · commandType 매핑 · 비동기 처리 규칙 |

### 로봇·그리퍼

| 파일 | 설명 |
|------|------|
| `web/backend/.../robot/controller/RobotController.java` | 로봇·그리퍼 REST 엔드포인트 |
| `web/backend/.../robot/service/RobotGripperCommandService.java` | 그리퍼 명령 처리 및 파라미터 검증 |
| `web/backend/.../gripper/service/GripperAttachmentService.java` | 장착·탈착 상태 머신 |
| `web/backend/.../websocket/handler/RobotStatusWsHandler.java` | WS-001 로봇 상태 이벤트 |
| `omni_kit/src/interfaces/voice_robot_interfaces/msg/RobotState.msg` | ROS 로봇 상태 메시지 |
| `omni_kit/src/interfaces/voice_robot_interfaces/srv/SetGripper.srv` | ROS 그리퍼 서비스 |
| `omni_kit/src/robots/ur5/onrobot_gripper_service/gripper_service_node.py` | OnRobot ROS 브릿지 노드 |

### Job

| 파일 | 설명 |
|------|------|
| `web/backend/.../recipe/entity/Recipe.java` | Job 엔티티 |
| `web/backend/.../recipe/entity/Step.java` | 스텝 카탈로그 엔티티 |
| `web/backend/.../recipe/entity/RobotRecipe.java` | 실행 인스턴스 엔티티 |
| `web/backend/.../recipe/entity/RecipeLog.java` | 실행 로그 엔티티 |
| `web/backend/.../recipe/controller/JobController.java` | Job REST 엔드포인트 |
| `web/backend/.../recipe/controller/ExecutionController.java` | 실행 이력 REST 엔드포인트 |
| `web/backend/.../recipe/service/JobExecutionService.java` | 실행 흐름 및 유효성 검사 |
| `web/backend/.../recipe/service/RecipeService.java` | Job CRUD + Fork 정책 |
| `web/backend/.../websocket/handler/ExecutionProgressWsHandler.java` | WS-002 실행 진행 이벤트 |
| `web/backend/.../simulator/SimulatorTickWorker.java` | MVP 시뮬레이터 (MQTT 대체) |
| `omni_kit/src/interfaces/voice_robot_interfaces/action/RunScenario.action` | Job 실행 ROS 액션 |
| `omni_kit/src/interfaces/voice_robot_interfaces/action/MoveToPose.action` | 스텝 모션 ROS 액션 |
| `omni_kit/src/interfaces/voice_robot_interfaces/srv/RunProgram.srv` | 프로그램 실행 ROS 서비스 |
