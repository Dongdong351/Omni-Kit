# Web ↔ Robot MQTT Bridge 명세

백엔드(Spring Boot)와 로봇 어댑터(ROS2 `web_bridge` 노드) 간 MQTT 통신 규약.
API 명세서 §13의 base spec을 출발점으로, 실제 구현(`omni_kit/src/web/web_bridge/`)에서 확정된
세부 정책(retain·errorCode·검증)을 정리한 **운영 source of truth**.

> **상태**: 1차 MVP. backend 측 미구현. 본 문서를 backend 구현 spec으로 사용.
> 실제 구현은 [`omni_kit/src/web/web_bridge/`](../omni_kit/src/web/web_bridge/) 참고.
> 작성: 2026-05-12 / 마지막 갱신: 2026-05-12

---

## 1. 통신 구조

```
[ Frontend (paho-mqtt JS) ]
        │ publish cmd / subscribe evt
        ▼ TCP 1883 (dev) / TLS 8883 (prod)
[ Mosquitto broker (omnikit-mosquitto) ]
        ▲ ▼
[ Backend (Spring Boot, MQTT client) ]    │   publish/subscribe 양쪽 다
        │                                  │
        │ HTTP ↔ Frontend                  │
        ▼                                  ▼
                                    [ Robot Adapter = web_bridge (ROS2 노드) ]
                                            │ subscribe cmd/* / publish evt/*
                                            ▼ ROS2 DDS
                                    [ ext_control_node + ur_robot_driver ]
                                            ▼ TCP 30001
                                    [ Robot / URSim ]
```

- 본 명세는 **backend ↔ broker ↔ 로봇 어댑터** 구간을 다룬다.
- frontend는 일반적으로 backend HTTP 경유. 단 일부 실시간 상태(`evt/status`)는 frontend가 broker 직접 subscribe 가능 (read-only, ACL 분리).
- 로봇 어댑터는 단일 `robotId` 토픽만 publish/subscribe 권한 보유 (ACL).

---

## 2. 토픽 구조

표준 패턴: `omnikit/{robotId}/{direction}/{category}`

| direction | 발행 주체 | 의미 |
|---|---|---|
| `cmd` | Backend | 서버 → 로봇 제어 명령 |
| `evt` | Robot adapter | 로봇 → 서버 이벤트/상태 |

### 2.1 토픽 목록

| 토픽 | 방향 | 용도 | QoS | retain |
|---|---|---|---|---|
| `omnikit/{robotId}/cmd/move` | server → robot | 단일 step 모션(MOVE/HOME). cmd/move_tcp의 alias로 유지 | 1 | false |
| `omnikit/{robotId}/cmd/move_tcp` | server → robot | TCP 좌표 기반 모션 (cmd/move와 동일 동작, 의도 명시용) | 1 | false |
| `omnikit/{robotId}/cmd/move_joint` | server → robot | Joint 직접 제어 (J1~J6 angles_deg) — IK 우회 | 1 | false |
| `omnikit/{robotId}/cmd/gripper` | server → robot | 그리퍼 제어 (width/force) | 1 | false |
| `omnikit/{robotId}/cmd/stop` | server → robot | 즉시 정지 (우선순위 최상) | 1 | false |
| `omnikit/{robotId}/cmd/freedrive` | server → robot | Free Drive enable/disable | 1 | false |
| `omnikit/{robotId}/cmd/recover` | server → robot | E-Stop / Protective-Stop 복구 *(ROBOT-004 START 매핑, C9 구현 대기)* | 1 | false |
| `omnikit/{robotId}/cmd/run_program` | server → robot | pickplace program 1회 실행 (JOB-006 매핑, C2 구현 대기) | 1 | false |
| `omnikit/{robotId}/evt/status` | robot → server | 주기적 상태 스트림 | 0 | **true** |
| `omnikit/{robotId}/evt/event` | robot → server | 단계 완료/실패, E-Stop 등 | 1 | false |
| `omnikit/{robotId}/evt/safety` | robot → server | SafetyMode 전이 | 1 | **true** |
| `omnikit/{robotId}/evt/freedrive` | robot → server | Free Drive 상태 변화 | 1 | **true** |
| `omnikit/system/heartbeat` | robot → server | 로봇 어댑터 heartbeat | 0 | false |

### 2.2 QoS 정책

| QoS | 의미 | 사용 토픽 |
|---|---|---|
| 0 (at most once) | fire-and-forget. 누락 가능, 중복 없음 | `evt/status` (10Hz), `system/heartbeat` (1Hz). 빈번해서 1~2개 빠져도 다음 게 곧 옴 |
| 1 (at least once) | 재송신으로 누락 방지. **중복 가능 → idempotency 필수** | `cmd/*` 전체, `evt/event`, `evt/safety`, `evt/freedrive` |
| 2 (exactly once) | 미사용 | — |

### 2.3 Retain 정책

retain은 broker가 토픽별 **마지막 publish된 메시지 1개를 저장**하여 새 subscriber connect 시 즉시 전달하는 기능.

| 토픽 | retain | 이유 |
|---|---|---|
| `evt/status` | true | 새 client가 connect 즉시 latest robot 상태 1개 받아 대시보드 초기화. 그 후 10Hz 스트림 |
| `evt/freedrive` | true | freedrive 활성 여부는 stateful. 새 client는 현재 활성 여부 즉시 알아야 |
| `evt/safety` | true | SafetyMode도 stateful. 새 client는 현재 PROTECTIVE_STOP 여부 즉시 알아야 |
| `evt/event` | false | cmd 회신은 one-shot. 과거 STEP_COMPLETED를 새 client에 던지면 "방금 끝난 것"으로 잘못 해석 |
| `system/heartbeat` | false | 1Hz로 계속 흘러서 retain 의미 없음 |
| LWT (`evt/event` DISCONNECTED) | false | 비정상 종료 알림. 다음 RECONNECTED publish로 덮어쓰는 게 자연스러움 |

⚠️ **backend가 retain=true 토픽에 subscribe하면 connect 직후 자동으로 1개 메시지가 도착함**. 이건 "방금 발생한 이벤트"가 아니라 "현재 상태 snapshot"으로 처리해야.

### 2.4 동시 publisher 정책

`cmd/*`는 backend 단일 활성 인스턴스만 발행. Blue/Green 배포 시 한 색상만 활성.
동일 토픽 다중 publisher는 명령 충돌 위험.

---

## 3. 메시지 봉투 (Envelope)

모든 메시지는 JSON. 공통 envelope:

```json
{
  "messageId": "019e1ac9-43ac-7536-9a39-b7f960918d55",
  "timestamp": "2026-05-12T06:04:18.220+00:00",
  "correlationId": "exec-401-step-2",
  "payload": { /* 토픽별 본문 */ }
}
```

| 필드 | 타입 | 설명 |
|---|---|---|
| `messageId` | string (UUID v7 권장) | 메시지 단위 unique. **dedup용**. 어댑터가 LRU 1024 캐시로 중복 차단 |
| `timestamp` | string (ISO 8601 + tz) | 발행 시각. 진단/지연 측정용 (필수는 아님, 비어도 비차단) |
| `correlationId` | string | 명령 추적 ID. 일반적으로 `executionId` 또는 HTTP `Idempotency-Key`와 동일. evt 회신에 echo되어 backend가 매칭 |
| `payload` | object | 토픽별 본문 (§4 참조) |

### 3.1 UUID v7을 messageId로 권장

UUID v7은 timestamp prefix를 포함해 자연 정렬 가능 + LRU 캐시에 친화적.
Java: `com.github.f4b6a3:uuid-creator` 또는 `java.util.UUID.randomUUID()` (v4도 동작, v7이 권장).

### 3.2 correlationId와 messageId의 차이

| ID | 책임 | 재시도 시 |
|---|---|---|
| `messageId` | **dedup용**. 매 메시지 unique | **재송신은 같은 messageId 유지** — 어댑터가 dedup해서 robot 이중 처리 방지 |
| `correlationId` | **추적용**. execution 전체 lifecycle | **재시도해도 같은 correlationId** — backend가 같은 execution으로 추적 |

---

## 4. 토픽별 Payload 명세

### 4.1 `cmd/move` / `cmd/move_tcp` / `cmd/move_joint` — 단일 step 모션 명령

`ROBOT-004 commandType=MOVE_HOME` 또는 자유 좌표 이동(`MOVE`)에 사용. JOB-006의 multi-step 시퀀스는 `cmd/run_program` 별도 (§4.10).

**토픽 3종** (facade pattern — 2026-05-15 추가):
- `cmd/move`: 기존 토픽. backward-compat 유지. cmd/move_tcp와 동일 동작
- `cmd/move_tcp`: TCP 좌표 기반 (posX/Y/Z + rotX/Y/Z). cmd/move와 동일 path. **외부 contract는 토픽으로 분리하되 내부 구현은 통일** — 미래 streaming 도입 시 토픽 그대로 두고 내부 매핑만 교체 가능
- `cmd/move_joint`: Joint 직접 제어 (J1~J6 angles_deg). IK 우회 — ISSUE-2(자세 8-solution 고정) / ISSUE-3(frame 정합) 영향 없음

```json
{
  "messageId": "...",
  "correlationId": "exec-401",
  "payload": {
    "stepOrder": 2,
    "actionType": "MOVE",
    "motionType": "MOVE_J",
    "posX": 120.5, "posY": 45.0, "posZ": 30.0,
    "rotX": 0.0, "rotY": 90.0, "rotZ": 0.0,
    "homeName": "default",
    "speed": 0.25,
    "acceleration": 0.5,
    "dryRun": false
  }
}
```

| 필드 | 타입 | 필수 | 기본 | 설명 |
|---|---|---|---|---|
| `stepOrder` | int | n | null | 작업 step 순서. evt 회신에 echo |
| `actionType` | enum | n | `"MOVE"` | `MOVE` (자유 좌표) / `HOME` (PTP to named home) |
| `motionType` | enum | n | `"MOVE_J"` | `MOVE_J`(PTP, joint-space) / `MOVE_L`(LIN, cartesian-space) |
| `posX/Y/Z` | float (mm) | y (HOME 외) | 0.0 | base_link 기준 TCP 위치 |
| `rotX/Y/Z` | float (deg) | y (HOME 외) | 0.0 | base_link 기준 TCP RPY |
| `homeName` | string | n | `""` | actionType=HOME일 때 named home pose. 현재 `""`/`"default"` 등록 |
| `speed` | float (0~1) | n | 모델 default | velocity scaling factor |
| `acceleration` | float (0~1) | n | 모델 default | acceleration scaling factor |
| `dryRun` | bool | n | false | true면 ext_control이 plan만 검증, 실제 이동 안 함 |
| ~~`actionType=PICK`/`PLACE`~~ | — | — | — | **폐기** — JOB-006의 step 표현이며 cmd/move 직접 호출에는 사용 안 함. JOB-006 실행은 cmd/run_program 사용 |
| ~~`blendRadius`~~ | — | — | — | **폐기** — single-step에서는 의미 없음. multi-step blend는 cmd/run_program의 approach pattern (offset_z)으로 대체 |
| ~~`jointAngles`~~ | — | — | — | **cmd/move(tcp)에서는 미지원**. Joint 직접 제어는 `cmd/move_joint` 사용 |

**actionType별 매핑**:
- `HOME`: `reference_frame="home"`, motionType 무시 (PTP 강제)
- `MOVE`: `reference_frame="base"`, motionType 그대로

**회신**: `evt/event STEP_STARTED` 즉시 → 완료 시 `STEP_COMPLETED` 또는 `STEP_FAILED`

#### 4.1.1 `cmd/move_joint` payload (Joint 직접 제어)

```json
{
  "messageId": "...",
  "correlationId": "exec-jog-1",
  "payload": {
    "stepOrder": 7,
    "jointAngles": [12.0, -45.0, 90.0, -45.0, 12.0, 0.0],
    "speed": 0.05,
    "acceleration": 0.05,
    "dryRun": false
  }
}
```

| 필드 | 타입 | 필수 | 기본 | 설명 |
|---|---|---|---|---|
| `stepOrder` | int | n | null | evt 회신에 echo |
| `jointAngles` | array[6] (deg) **또는** dict `{j1..j6}` | y | — | `[j1,j2,j3,j4,j5,j6]` list 또는 `{j1:..,j2:..,..,j6:..}` dict 둘 다 지원. **evt/status.currentJointAngles의 dict 형태와 호환** |
| `speed` | float (0~1) | n | 모델 default | velocity scaling factor |
| `acceleration` | float (0~1) | n | 모델 default | acceleration scaling factor |
| `dryRun` | bool | n | false | true면 plan만 |

**처리 흐름**:
- adapter가 `MoveToPose.action` Goal의 `joint_angles_deg` 필드(len=6)에 그대로 전달
- ext_control이 `joint_angles_deg.len==6` 인식 → `position/orientation/reference_frame` 무시 → Pilz `plan_to_joint`로 직접 plan (IK 우회)
- **회신**: `evt/event STEP_STARTED actionType="JOINT"` → `STEP_COMPLETED`/`STEP_FAILED`
- `jointAngles.length != 6`이면 `STEP_FAILED RB-100 reason:"jointAngles must have 6 values, got N"`

### 4.2 `cmd/stop` — 즉시 정지

```json
{
  "messageId": "...",
  "correlationId": "stop-emerg-001",
  "payload": {
    "reason": "USER_REQUEST",
    "graceful": false
  }
}
```

| 필드 | 타입 | 필수 | 기본 | 설명 |
|---|---|---|---|---|
| `reason` | string | n | `"USER_REQUEST"` | 정지 사유. 감사 로그에 기록 |
| `graceful` | bool | n | false | true=감속 후 정지(soft), false=즉시 정지(URScript `stopj`). **둘 다 SW halt** — 전기 차단형 E-Stop이 아님 |

> ⚠️ **용어 주의 — cmd/stop은 SW halt이지 E-Stop이 아니다.** 본 cmd는 URScript `stopj`를 발행해 모션을 즉시 종료시키는 SW 명령입니다. UR driver 측 동작 결과로 `evt/safety` SafetyMode가 `PROTECTIVE_STOP`(3)으로 전이되지만, 이는 driver의 stop 처리 부산물이지 안전 회로 트리거가 아닙니다. 펜던트 빨간 버튼 / 외부 estop 회로가 트리거하는 **전기 차단형 E-Stop은 §4.7 evt/safety의 `ROBOT_EMERGENCY_STOP`(7) / `SYSTEM_EMERGENCY_STOP`(6) 으로만 노출**됩니다. 두 path를 혼동하지 마세요.

**우선순위 최상**: 다른 cmd 처리 중이어도 즉시 우선 처리.
**회신**: `evt/event STOP_TRIGGERED` (trigger=user). 진행 중이던 다른 cmd는 `STEP_FAILED CONTROL_FAILED`로 함께 취소됨.

### 4.3 `cmd/freedrive` — Free Drive 토글

```json
{
  "payload": {
    "enabled": true,
    "timeoutSeconds": 300
  }
}
```

| 필드 | 타입 | 필수 | 기본 | 설명 |
|---|---|---|---|---|
| `enabled` | bool | y | — | true=활성, false=비활성 |
| `timeoutSeconds` | float | n | 300.0 | enabled=true 시 자동 만료 시각. 만료되면 어댑터가 자동 disable + evt 알림 |

**회신**: `evt/freedrive` (active, reason, remainingSeconds)
- reason 값: `user_request` / `timeout` / `service_unavailable` / `service_failure` / `timeout_no_service`

### 4.4 `cmd/gripper` — 그리퍼 제어

`ROBOT-005`의 매핑. width/force 그대로 SetGripper.srv로 전달. **C1 구현 완료** (commit dbef089).

**Payload**:
```json
{
  "payload": {
    "width": 30,
    "force": 40
  }
}
```

| 필드 | 타입 | 단위 | 필수 | 설명 |
|---|---|---|---|---|
| `width` | float | mm | y | 목표 그리퍼 폭 (`target_diameter`). 0~stroke_mm |
| `force` | float | N | y | 그립 힘. OnRobot 2FG7 기준 20~140 N (driver가 % 변환) |

**설계 결정**:
- §13의 `commandType` (OPEN/CLOSE/HOLD/STOP) 라벨은 사용하지 않음. OnRobot 2FG7에서 close/open은 동일한 `FGCommand.GRIP` 명령이며 target_diameter 절대값으로만 동작하므로 라벨이 의미 없음.
- `speed`는 [SetGripper.srv](../omni_kit/src/interfaces/voice_robot_interfaces/srv/SetGripper.srv) 인터페이스에 없으므로 제외. 추후 srv 확장 시 검토.
- **그립 도중 단독 정지는 1차 MVP 미포함** — robot 전체 정지가 필요한 상황은 `cmd/stop`이 처리 (URScript stopj가 그리퍼 명령 진행 중에도 robot 모터 락). gripper 단독 stop이 필요해지면 별도 `stop` 필드 또는 토픽 추가 검토.

**adapter 내부 매핑** (web → SetGripper.srv):

cmd/gripper 1회 수신 → SetGripper.srv 1회 호출 고정:
```python
req = SetGripper.Request()
req.action = "close"      # 고정 — OnRobot 입장 close/open 동일하게 GRIP, "close"는 object_detected 해석에 유리
req.width_mm = payload["width"]
req.force_n = payload["force"]
```

`width`/`force` 값은 [onrobot_gripper_service](../omni_kit/src/robots/ur5/onrobot_gripper_service/) 내부에서:
- `target_diameter = width_mm` (그대로)
- `target_force = force_n / 140 * 100` (% 변환, clamp 20~140 N)
- `FGCommand.GRIP` publish → `FGStatus.busy=False` polling → 응답

**회신**: `evt/event` 두 가지 case.

성공 (`success=true`):
```json
{
  "payload": {
    "eventType": "GRIPPER_DONE",
    "result": "SUCCESS",
    "objectDetected": true,
    "message": "action=close target_diameter=30.0mm target_force=28.6% actual_width=29.8mm grip_detected=true"
  }
}
```

실패 (`success=false` — service 미가용, timeout 등):
```json
{
  "payload": {
    "eventType": "GRIPPER_FAILED",
    "result": "FAILURE",
    "errorCode": "BR-005",
    "message": "timeout waiting for busy=False (5.0s)"
  }
}
```

| 필드 | 의미 |
|---|---|
| `objectDetected` | OnRobot의 `grip_detected` 그대로 echo. **adapter는 해석하지 않음** — web 측에서 필요 시 활용. 2FG7은 물체에 닿으면 자동으로 멈추고 brake로 고정하는 하드웨어 자체 거동을 사용하므로 grip 종료 시점의 detection 결과가 자연스럽게 반영됨 |
| `message` | SetGripper.srv 응답의 `message` 그대로 |

> **gripper 실시간 상태는 1차 MVP cmd/gripper 회신 1회로만 확인**. 그립 진행 도중 실시간 width/grip_detected를 web에 흘리려면 `evt/status`에 gripper field 추가가 필요한데 1차 MVP 미포함 (§8 C8 참조).

### 4.4a `cmd/recover` — E-Stop / Protective-Stop 복구 *(C9 구현 대기)*

`ROBOT-004 commandType=START`의 매핑. E-Stop / Protective-Stop / Safeguard-Stop 발생 후 robot을 다시 작업 가능 상태(`motion_state=idle`)로 복귀시키는 안전 명령. 펜던트 ▶ 버튼과 동등한 효과.

**Payload**:
```json
{
  "payload": {
    "reason": "MAINTENANCE_EXIT"
  }
}
```

| 필드 | 타입 | 필수 | 기본 | 설명 |
|---|---|---|---|---|
| `reason` | string | n | `"USER_REQUEST"` | 복구 사유. 감사 로그용. ROBOT-019 maintenance exit 시 `"MAINTENANCE_EXIT"` 권장 |

**adapter 매핑**: `/ur5/ext/recover` service (`std_srvs/Trigger`) 호출. ext_control이 dashboard `power_on` + `brake_release` + `play` 3채널 송신 + safety_mode 정상화 대기.

**전제**:
- 사전 조건 검증은 backend 책임 (E-Stop이 실제 발생한 상태인지, operation_status가 ERROR/MAINTENANCE인지 등)
- adapter는 무조건 service 호출 + 결과 echo

**회신**:
- 성공: `evt/event RECOVER_DONE result:SUCCESS`. SafetyMode가 NORMAL로 돌아오면 별도로 `evt/safety` retain publish됨
- 실패: `evt/event RECOVER_FAILED errorCode:BR-006 또는 RB-300` + `message` echo
- recover 후 `motionState` "error" → "idle" 전이는 `evt/status`로 자동 확인 가능

### 4.4b `cmd/run_program` — pickplace program 실행 *(C2 구현 대기)*

`JOB-006` 매핑. 1차 MVP는 **source → target pick-and-place 패턴** 1개만 지원. ext_control [RunProgram.srv](../omni_kit/src/interfaces/voice_robot_interfaces/srv/RunProgram.srv)의 pose override를 활용해 매번 다른 좌표로 실행.

**Payload**:
```json
{
  "messageId": "...",
  "correlationId": "exec-401",
  "payload": {
    "jobId": 401,
    "jobName": "포장 시나리오 A",
    "source": {
      "posX": 300.0, "posY": -200.0, "posZ": 50.0,
      "rotX": 180.0, "rotY": 0.0, "rotZ": 90.0
    },
    "target": {
      "posX": -300.0, "posY": -200.0, "posZ": 50.0,
      "rotX": 180.0, "rotY": 0.0, "rotZ": -90.0
    },
    "homeName": "default",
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

| 필드 | 타입 | 필수 | 기본 | 설명 |
|---|---|---|---|---|
| `jobId` | int/string | n | — | backend 추적용. adapter는 echo만 |
| `jobName` | string | n | — | 로깅용 |
| `source.posX/Y/Z` | float (mm) | y | — | pick 위치 (base_link) |
| `source.rotX/Y/Z` | float (deg) | y | — | pick TCP 자세 (RPY) |
| `target.posX/Y/Z` | float (mm) | y | — | place 위치 |
| `target.rotX/Y/Z` | float (deg) | y | — | place TCP 자세 |
| `homeName` | string | n | `"default"` | 시작/종료 home pose 이름 (`/ur5/ext/move_to_pose home_name`와 동일) |
| `approachOffsetZ` | float (mm) | n | 100.0 | source/target 위 approach 거리. PTP→LIN 하강 패턴 |
| `speed` | float (0~1) | n | 0.3 | velocity scale (run-time override) |
| `acceleration` | float (0~1) | n | 0.3 | acceleration scale |
| `gripWidth` | float (mm) | n | 37.5 | pick 시 target_diameter (=close) |
| `releaseWidth` | float (mm) | n | 55.0 | place 시 target_diameter (=open) |
| `gripForce` | float (N) | n | 40.0 | OnRobot 2FG7 기준 20~140 N |
| `repeatCount` | int | n | 1 | source→target 반복 횟수 |

**adapter 내부 흐름**:
```
cmd/run_program 수신
  ↓
SaveProgram.srv (임시 program 등록 — jobId 기반 unique name)
  ↓
RunProgram.srv (source_pose_override + target_pose_override + repeat_count)
  ↓
ext_control program_runner 시퀀스 실행:
  PTP home → loop × N (source approach → LIN source → close → LIN source approach
                       → target approach → LIN target → open → LIN target approach)
           → PTP home
  ↓
RunProgram.Response (success, steps_executed, message)
  ↓
evt/event 회신
```

또는 **변형**: ext_control에 `RunProgramFromPose.action` 신규 인터페이스 추가 → 직접 pose 전달. SaveProgram 우회. 1차 MVP는 SaveProgram + RunProgram 2-call이 가장 간단.

**진행률 회신** (1차 MVP 단순):
- `JOB_STARTED` 즉시 (jobId echo)
- `JOB_COMPLETED` (success) / `JOB_FAILED` (errorCode RB-300 + message) — 최종 결과 1회만
- 중간 step별 STEP_STARTED/STEP_COMPLETED는 1차 MVP 안 보냄 (ext_control program_runner의 motion_state 전이로 간접 확인 가능). 필요하면 2차 MVP에서 RunProgram을 action으로 변환하여 feedback 채널 추가

**회신 예시**:
```json
// JOB_STARTED 즉시
{
  "correlationId": "exec-401",
  "payload": {"eventType": "JOB_STARTED", "jobId": 401, "repeatCount": 1}
}
// 성공
{
  "correlationId": "exec-401",
  "payload": {
    "eventType": "JOB_COMPLETED",
    "result": "SUCCESS",
    "jobId": 401,
    "stepsExecuted": 14
  }
}
// 실패
{
  "correlationId": "exec-401",
  "payload": {
    "eventType": "JOB_FAILED",
    "result": "FAILURE",
    "errorCode": "RB-300",
    "jobId": 401,
    "message": "step 3 PTP plan failed (INVALID_MOTION_PLAN at source approach)"
  }
}
```

**Backend ↔ JOB 명세 §8 변환**:
- backend는 JOB DB를 명세서 §8 step 배열 model로 유지 (확장성 보존)
- JOB-006 실행 시점에 step 배열에서 추출:
  - `step[*].actionType="PICK"` → `source.{posX/Y/Z, rotX/Y/Z}`, `step.gripAction` width → `gripWidth`
  - `step[*].actionType="PLACE"` → `target.{posX/Y/Z, rotX/Y/Z}`, width → `releaseWidth`
  - step 배열 첫/마지막 `actionType="HOME"` → `homeName`
  - 별도 필드 또는 metadata → `approachOffsetZ`, `gripForce`, `repeatCount`
- **1차 MVP 제약**: step 배열은 정확히 PICK 1개 + PLACE 1개 (+ optional HOME) 형식만 허용. 자유 step 시퀀스(여러 PICK/PLACE/MOVE/HOME 혼합)는 2차 MVP

### 4.5 `evt/status` — 주기적 상태 스트림 (10Hz)

```json
{
  "payload": {
    "robotStatus": "CONNECTED",
    "freeDriveActive": false,
    "motionState": "idle",
    "currentPosX": -486.9, "currentPosY": -109.15, "currentPosZ": 252.96,
    "currentRotX": 180.0, "currentRotY": 0.0, "currentRotZ": 90.0,
    "currentJointAngles": {"j1":0.0,"j2":-90.0,"j3":90.0,"j4":-90.0,"j5":-90.0,"j6":0.0}
  }
}
```

| 필드 | 타입 | 설명 |
|---|---|---|
| `robotStatus` | enum | `CONNECTED` / `INITIALIZING` (state 데이터 1개라도 수신했으면 CONNECTED) |
| `freeDriveActive` | bool | motion_state == "freedrive" 일 때 true |
| `motionState` | string | `idle` / `running_program` / `freedrive` / `error` 등 (디버그 보조) |
| `currentPosX/Y/Z` | float (mm) | base_link 기준 TCP 위치 (소수점 3자리) |
| `currentRotX/Y/Z` | float (deg) | base_link 기준 TCP RPY |
| `currentJointAngles` | object {j1..j6} | joint 위치 (deg). 데이터 미수신 키는 누락 가능 |

**미구현 필드** (1차 MVP 이후 추가 검토):
- gripper 실시간 상태 — 후보 필드: `gripperWidth` (현재 mm), `gripDetected` (bool), `gripperBusy` (bool). `/fg_status` 토픽 (50Hz)에서 얻을 수 있음. §8 C8 참조

### 4.6 `evt/event` — 이벤트 회신

```json
{
  "payload": {
    "eventType": "STEP_COMPLETED",
    "result": "SUCCESS",
    "stepOrder": 2,
    "message": "",
    "errorCode": null
  }
}
```

| 필드 | 타입 | 설명 |
|---|---|---|
| `eventType` | enum | §4.6.1 참조 |
| `result` | enum | `SUCCESS` / `FAILURE` (event 종류에 따라 누락 가능) |
| `stepOrder` | int | cmd/move에 대응할 때만 채움 |
| `message` | string | 실패 시 상세 메시지 (예: "MoveGroup error_code=-2 (INVALID_MOTION_PLAN)") |
| `errorCode` | string \| null | 실패 시 §4.6.2 카탈로그 |
| `trigger` | string | STOP_TRIGGERED에만 — `"user"` / `"external"` |
| `reason` | string | STOP_TRIGGERED에만 — cmd/stop의 reason 그대로 |
| `previousState` | string | external trigger 시 직전 motion_state |
| `actionType` | string | STEP_STARTED에만 — cmd/move의 actionType echo |

#### 4.6.1 eventType 카탈로그

| eventType | 의미 | result |
|---|---|---|
| `STEP_STARTED` | cmd/move 수신 직후 발행 | (없음) |
| `STEP_COMPLETED` | cmd/move 완료 | `SUCCESS` |
| `STEP_FAILED` | cmd/move 실패 | `FAILURE` |
| `EXECUTION_FAILED` | service 호출 자체 실패 (가용성 등) | `FAILURE` |
| `STOP_TRIGGERED` | SW halt 발생 — cmd/stop 처리 완료 (trigger:user) 또는 motion_state error 진입 (trigger:external). **전기 차단형 E-Stop이 아님** — §4.7 evt/safety의 `ROBOT_EMERGENCY_STOP`/`SYSTEM_EMERGENCY_STOP` mode가 진짜 E-Stop path | `SUCCESS`/`FAILURE` (cmd/stop 한정) |
| `GRIPPER_DONE` | cmd/gripper 성공 | `SUCCESS` |
| `GRIPPER_FAILED` | cmd/gripper 실패 | `FAILURE` |
| `RECOVER_DONE` | cmd/recover 성공 (C9 구현 후) | `SUCCESS` |
| `RECOVER_FAILED` | cmd/recover 실패 (C9 구현 후) | `FAILURE` |
| `JOB_STARTED` | cmd/run_program 수신 직후 (C2 구현 후) | (없음) |
| `JOB_COMPLETED` | cmd/run_program 전체 시퀀스 성공 (C2 구현 후) | `SUCCESS` |
| `JOB_FAILED` | cmd/run_program 시퀀스 실패 (C2 구현 후) | `FAILURE` |
| `RECONNECTED` | adapter가 broker에 (재)접속 | (없음) |
| `DISCONNECTED` | adapter 종료 (LWT 또는 정상 종료) | (없음) |

#### 4.6.2 errorCode 카탈로그

| errorCode | 의미 | 발생 토픽 |
|---|---|---|
| `BR-001` | emergency_stop service 가용 불가 | cmd/stop 응답 |
| `BR-002` | move_to_pose action server 가용 불가 | cmd/move STEP_FAILED |
| `BR-003` | send_goal 실패 (action client → server 전송) | cmd/move STEP_FAILED |
| `BR-004` | action server가 goal reject | cmd/move STEP_FAILED |
| `BR-005` | SetGripper service 가용 불가 또는 호출 timeout | cmd/gripper GRIPPER_FAILED |
| `BR-006` | recover service 가용 불가 | cmd/recover RECOVER_FAILED |
| `BR-007` | SaveProgram / RunProgram service 가용 불가 | cmd/run_program JOB_FAILED |
| `RB-100` | action result success=false (planner/controller fail) | cmd/move STEP_FAILED. `message`에 상세 (e.g. INVALID_MOTION_PLAN, CONTROL_FAILED) |
| `RB-200` | gripper hardware 응답 timeout (status=busy 지속) 또는 SetGripper response success=false | cmd/gripper GRIPPER_FAILED |
| `RB-300` | recover service 호출됐지만 SafetyMode가 NORMAL로 돌아오지 않음 | cmd/recover RECOVER_FAILED |
| `RB-400` | RunProgram 도중 어느 step에서 실패 (planner / controller / gripper). `message`에 상세 | cmd/run_program JOB_FAILED |

`BR-*` = bridge 측 가용성 문제, `RB-*` = robot/planner/gripper 측 실행 문제로 구분.

### 4.7 `evt/safety` — Safety mode 전이

```json
{
  "payload": {
    "safetyMode": "PROTECTIVE_STOP",
    "modeId": 3,
    "previousMode": "NORMAL"
  }
}
```

| 필드 | 타입 | 설명 |
|---|---|---|
| `safetyMode` | enum | `ur_dashboard_msgs/SafetyMode` 이름 |
| `modeId` | int | SafetyMode.mode 값 (1=NORMAL, 3=PROTECTIVE_STOP, …, 13=SYSTEM_THREE_POSITION_ENABLING_STOP) |
| `previousMode` | string | 직전 mode 이름. 초기 미수신 시 `UNINITIALIZED` |

**SafetyMode enum** (UR robot driver 기준):

| ID | 이름 | ID | 이름 |
|---|---|---|---|
| 1 | NORMAL | 8 | VIOLATION |
| 2 | REDUCED | 9 | FAULT |
| 3 | PROTECTIVE_STOP | 10 | VALIDATE_JOINT_ID |
| 4 | RECOVERY | 11 | UNDEFINED |
| 5 | SAFEGUARD_STOP | 12 | AUTOMATIC_MODE_SAFEGUARD_STOP |
| 6 | **SYSTEM_EMERGENCY_STOP** | 13 | SYSTEM_THREE_POSITION_ENABLING_STOP |
| 7 | **ROBOT_EMERGENCY_STOP** | | |

> ⚠️ **진짜 E-Stop은 mode 6/7로만 옴.** 펜던트 빨간 버튼 / 외부 estop 회로 → `ROBOT_EMERGENCY_STOP`(7) 또는 `SYSTEM_EMERGENCY_STOP`(6). 전기적 차단 + 기계 브레이크. 복구는 펜던트에서 해제 후 cmd/recover. **`PROTECTIVE_STOP`(3) ≠ E-Stop** — 충돌/과부하/모멘텀 위반 같은 안전 컨트롤러 감지 트리거이며, cmd/stop (SW halt) 결과로도 같은 mode로 들어옴. mode만 봐선 SW halt와 자연 protective stop 구분 불가하므로, 직전 evt/event에 `STOP_TRIGGERED trigger:user`가 있으면 SW halt, 없으면 외부 발 protective stop으로 해석.

> ⚠️ §13 명세의 limit-violation schema (limitId/limitType/violation 등)는 **safety_limits 도메인 도입 시(2차 MVP) 별 토픽** 검토. 현재 evt/safety는 SafetyMode 전이만.

### 4.8 `evt/freedrive` — Free Drive 상태 변화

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
|---|---|---|
| `active` | bool | freedrive 활성 여부 |
| `reason` | string | `user_request` / `timeout` / `service_unavailable` / `service_failure` / `timeout_no_service` |
| `remainingSeconds` | float | active=true 시 timeout까지 남은 시간 (선택 필드) |

### 4.9 `system/heartbeat` — adapter heartbeat

```json
{
  "payload": {
    "robotId": "2019350996",
    "uptimeSec": 42.7
  }
}
```

| 필드 | 타입 | 설명 |
|---|---|---|
| `robotId` | string | adapter가 담당하는 robot ID |
| `uptimeSec` | float | adapter 시작 후 경과 시간 (초, 소수점 1자리) |

1Hz 주기. backend가 30초 이상 못 받으면 adapter dead 추정.

---

## 5. 명령 처리 보장 (Idempotency)

### 5.1 메커니즘

QoS 1은 "at least once" — 같은 메시지가 두 번 도착 가능. 어댑터가 같은 `messageId`를 두 번째 수신하면 **무시 (drop)**.

```
어댑터(web_bridge)의 dedup 동작:
  rx → validate_cmd(payload, topic, MessageIdCache)
    ├─ messageId 추출
    ├─ messageId in cache?
    │   └─ yes → status="duplicate", logger info, drop
    └─ no  → cache.add(messageId), status="accepted", 처리 진행
```

- 캐시 크기: LRU 1024
- 메시지 만료 정책: LRU eviction (가장 오래 안 본 messageId가 빠짐)
- 캐시 영속화 안 함 (adapter 재시작 시 초기화)

### 5.2 backend 측 요구사항

1. **재송신은 같은 messageId 유지** — broker/network 이슈로 backend가 같은 cmd를 재발행할 때 반드시 같은 messageId. 새 UUID 생성하면 adapter가 dedup 못 해서 robot 이중 처리.
2. **신규 명령은 새 UUID v7** — timestamp prefix로 자연 정렬, LRU 캐시 친화적.
3. **correlationId는 execution lifecycle 동안 유지** — 동일 step의 STEP_STARTED → STEP_COMPLETED는 같은 correlationId로 회신됨. backend가 매칭 가능.
4. **HTTP `Idempotency-Key` → MQTT `correlationId` 매핑** — ROBOT-004/005의 HTTP 멱등 키를 그대로 correlationId로 사용 가능.

### 5.3 cmd/stop 우선순위

`cmd/stop`은 다른 cmd 처리 중에도 즉시 우선 처리. 어댑터는 stop 수신 즉시:
1. URScript `stopj` 직접 송신 (urscript_interface)
2. 진행 중 action goal cancel_goal_async
3. STOP_TRIGGERED evt 회신

전체 처리 latency ~2~3ms (URSim 검증 측정).

---

## 6. 인증·보안

| 환경 | port | 인증 | TLS |
|---|---|---|---|
| 개발/시연 | 1883 | anonymous OK (또는 omnikit user/pwd) | 없음 |
| 운영 | 8883 | 사용자명/비밀번호 또는 X.509 client cert | TLS 필수 |

ACL 분리:
- **backend**: 모든 `omnikit/*/cmd/*` publish, 모든 `omnikit/+/evt/*` + `system/heartbeat` subscribe
- **adapter** (`web_bridge`): 본인 `robotId`의 `omnikit/{robotId}/evt/*` + `system/heartbeat` publish, `omnikit/{robotId}/cmd/+` subscribe
- **frontend (선택)**: read-only — `omnikit/+/evt/status` subscribe만

Blue/Green 배포 중에는 cmd 발행 모듈을 한 색상만 활성화하여 중복 명령 방지.

---

## 7. 검증 시나리오 (URSim 기반)

`scripts/smoke_web_bridge.sh`가 다음 14단계를 자동 실행:

1. 컨테이너 살아있음 확인 (mosquitto + voice_robot)
2. paho-mqtt 설치 확인 (없으면 install)
3. 단위 테스트 80 PASS (envelope 22 + routing 27 + event_publisher 8 + handler 23)
4. colcon build web_bridge
5. 잔존 web_bridge 프로세스 정리
6. web_bridge launch (background)
7. evt/status 흐름 (10Hz, 2 sample)
8. system/heartbeat (1Hz, 1 sample)
9. cmd/stop accepted 경로 (correlationId echo)
10. cmd/stop duplicate (같은 messageId 두 번째 dropped)
11. cmd/stop missing messageId (rejected)
12. cmd/freedrive enable + 3초 timeout 자동 만료
13. cmd/move dry_run (STEP_STARTED + STEP_COMPLETED/FAILED)
14. launch 정리

```bash
./scripts/smoke_web_bridge.sh
```

수동 검증 명령은 [`omni_kit/src/web/web_bridge/README.md`](../omni_kit/src/web/web_bridge/README.md) 참조.

---

## 8. 미구현 / 협의 대기 영역

| ID | 항목 | 영향 모듈 | 우선순위 | 비고 |
|---|---|---|---|---|
| ~~C1~~ | ~~`cmd/gripper` SetGripper.srv 실호출~~ | handlers/gripper.py | — | **완료** (commit dbef089). URSim RB-200 path 검증 |
| **C2** | `cmd/run_program` pickplace 실행 — SaveProgram + RunProgram 2-call wrapping + JOB_STARTED/COMPLETED/FAILED 회신 | handlers/job.py + node.py | P2 | **payload 결정됨 (§4.4b 참조)**. 구현만 남음. 1차 MVP는 PICK→PLACE 2-step pickplace 한정 |
| ~~C3~~ | ~~START/PAUSE/RESUME 매핑~~ | — | — | **결정**: START=`cmd/recover` (C9). PAUSE/RESUME 폐기 |
| C4 | `jointAngles` 기반 PTP | handlers/robot.py + MoveToPose action | P5 | **1차 MVP 폐기**. 2차 MVP (ISSUE-2 우회용) |
| C5 | `evt/safety` schema 확장 (limit-violation) | event_publisher.py | P6 | safety_limits 도메인 (2차 MVP) |
| ~~C6~~ | ~~request_id ↔ recipe_log 매핑~~ | — | — | **폐기**. correlationId echo만으로 충분. backend가 recipe_log 매핑 |
| C7 | IK posture hint (shoulder/elbow/wrist) | cmd/move payload + MoveToPose | P8 | 2차 MVP. ISSUE-2 직접 해결 |
| C8 | `evt/status`에 gripper 실시간 필드 추가 (`gripperWidth`, `gripDetected`, `gripperBusy`) | state_cache.py + event_publisher.py | P9 | OnRobot `/fg_status` 50Hz subscribe 후 evt/status에 합쳐 publish. cmd/gripper 회신만으로 부족한 시점에 추가 |
| **C9** | `cmd/recover` 신규 토픽 + recover service handler | handlers/robot.py 확장 (또는 handlers/recover.py) | P3 | ROBOT-004 START 매핑. `/ur5/ext/recover` (std_srvs/Trigger) 호출 + RECOVER_DONE/FAILED 회신 |
| **C10** | ROBOT-018/019 maintenance — adapter cmd 거부 정책 | (backend 책임) + adapter는 변경 없음 | P10 | **결정**: backend가 `robot_status.operation_status='MAINTENANCE'`면 cmd 발행 차단. exit 시 `cmd/recover {reason:"MAINTENANCE_EXIT"}` 자동 호출 |

---

## 9. 참고

- 구현 코드: [`omni_kit/src/web/web_bridge/`](../omni_kit/src/web/web_bridge/)
- API 명세 §13 (base spec): [`web/docs/spec/API명세서_수정본.md:3546`](../web/docs/spec/API명세서_수정본.md#L3546)
- ROBOT-004 / ROBOT-005 / ROBOT-006: 같은 명세서 §4
- 알려진 이슈: [`/home/sf/.claude/projects/-home-sf-S14P31S303/memory/project_known_issues.md`](memory)

---

## 변경 이력

| 날짜 | 변경 | 작성자 |
|---|---|---|
| 2026-05-12 | 초안. §13 기반 + 구현 정책(retain, errorCode, idempotency 상세) 명문화 | 손동완 + Claude |
| 2026-05-12 | §4.4 cmd/gripper payload 확정 — `{width, force}`만, commandType/speed 제거. width/force→SetGripper.srv action 매핑 명문화 + GRIPPER_DONE/FAILED eventType 추가 | 손동완 + Claude |
| 2026-05-12 | §4.4 OnRobot 2FG7 실 동작 반영 갈아엎음 — close/open은 OnRobot 입장 동일 GRIP, adapter는 action="close" 고정 호출. stop은 1차 MVP 미포함(cmd/stop이 robot 전체 정지로 처리). errorCode 카탈로그에 BR-005(srv unavail) + RB-200(grip timeout) 추가 | 손동완 + Claude |
| 2026-05-12 | §4.4 objectDetected는 adapter 해석 없이 echo로 명확화(2FG7 brake 자체 거동에 위임). §4.5 evt/status에 gripper 실시간 필드 향후 후보 명시 + §8 C8 신규 — `/fg_status` 50Hz → evt/status 통합 (1차 MVP 이후) | 손동완 + Claude |
| 2026-05-13 | **ROBOT-004 매핑 확정** — START=`cmd/recover`(C9 신규), STOP=EMERGENCY_STOP, MOVE_HOME=PTP home, PAUSE/RESUME 폐기. parameters.speed 일반화 폐기 (commandType별 schema 분리). **JOB-006 매핑 확정** — `cmd/run_program` 신규(C2), pickplace 패턴(source/target/home + offset/grip params/repeatCount)으로 RunProgram pose override 활용. step 배열은 backend가 1차 MVP에서 PICK+PLACE 2-step만 허용. ROBOT-018/019 maintenance 정책 결정(C10 신규 — backend cmd 거부 + exit 시 cmd/recover 자동). cmd/move payload에서 PICK/PLACE/blendRadius/jointAngles 폐기 명문화. eventType +5(RECOVER_DONE/FAILED, JOB_STARTED/COMPLETED/FAILED). errorCode +4(BR-006/007, RB-300/400). C1 완료 마킹, C3/C6 폐기 마킹 | 손동완 + Claude |
