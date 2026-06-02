# Backend 팀 핸드오프 — 로봇 어댑터 책임 범위

API 명세서(§4 ROBOT, §8 JOB)에서 **로봇 어댑터(`web_bridge`)가 처리하는 부분**과
backend 팀이 처리해야 할 부분을 분리해 한 번에 정리한 backend 팀 대상 핸드오프 문서.

> **상태**: 로봇 어댑터 1차 MVP 구현 완료, 미push 영역 없음.
>
> 통신 layer 상세는 [`web_mqtt_bridge.md`](web_mqtt_bridge.md), API ↔ MQTT 매핑 매트릭스는
> [`web_backend_integration.md`](web_backend_integration.md) 참조.
> 작성: 2026-05-13

---

## 1. 책임 분리 — 한눈에

### 1.1 §4 ROBOT 도메인

| API ID | 담당 | 비고 |
|---|---|---|
| ROBOT-001 (GET list) | **backend** | DB 조회. adapter 무관 |
| ROBOT-002 (GET detail) | **backend** | DB + model JOIN |
| ROBOT-003 (GET status) | **로봇 adapter가 push** | `evt/status` 10Hz retain. backend는 cache 후 HTTP에 반환 |
| ROBOT-004 (POST commands) | **로봇 adapter가 처리** | commandType별 cmd 토픽으로 변환. §2 참조 |
| ROBOT-005 (POST gripper command) | **로봇 adapter가 처리** | `cmd/gripper`. §3 참조 |
| ROBOT-006 (POST stop) | **로봇 adapter가 처리** | `cmd/stop` |
| ~~ROBOT-007~~ | — | 폐기 (명세 §4 기준) |
| ROBOT-008 (PUT update) | **backend** | DB만 |
| ROBOT-009 (DELETE) | **backend** | DB만 |
| ROBOT-010/011 (admin register/update) | **backend** | DB만 |
| ROBOT-012 (batch commands) | **backend orchestration** | backend가 robotIds별로 cmd 발행. adapter 변경 없음 |
| ROBOT-013 (batch stop) | **backend orchestration** | 위와 동일 |
| ROBOT-014 (SIM 로봇 등록) | **backend** | 실 MQTT 발행 안 함. backend 내부 시뮬레이터. 명세 §13.5 |
| ROBOT-015 (free-drive enable) | **로봇 adapter가 처리** | `cmd/freedrive {enabled:true, timeoutSeconds}` |
| ROBOT-016 (free-drive disable) | **로봇 adapter가 처리** | `cmd/freedrive {enabled:false}` |
| ROBOT-017 (GET free-drive) | **로봇 adapter가 push** | `evt/freedrive` retain. backend cache |
| ROBOT-018 (maintenance enter) | **backend 정책만** | `operation_status='MAINTENANCE'` UPDATE + 후속 cmd 발행 차단. adapter 변경 없음 |
| ROBOT-019 (maintenance exit) | **backend가 cmd/recover 자동 발행** | `cmd/recover {reason:"MAINTENANCE_EXIT"}` + status='IDLE' |
| SAFETY-001~007 | — | 1차 MVP 폐기 |
| PRESET-001~007 | — | 1차 MVP 폐기 |
| TOOL, IO, DEVICE, MODEL, FEATURE, GRIPPER-MODEL, GRIPPER-001~008 | **backend DB만** 또는 폐기 | 1차 MVP 범위 |

### 1.2 §8 JOB 도메인

| API ID | 담당 | 비고 |
|---|---|---|
| JOB-001~005 (CRUD) | **backend** | DB만 (recipe + recipe_step) |
| JOB-006 (POST execute) | **로봇 adapter가 처리** | `cmd/run_program`. backend가 step 배열을 pickplace payload로 변환해 발행. §4 참조 |
| JOB-007 (POST validate) | **backend** | schema 검증만. plan 검증은 1차 MVP 미포함 (보류) |
| JOB-008 (POST batch execute) | **backend orchestration** | backend가 robotIds별 JOB-006 동등 호출 |
| JOB-009 (POST preview) | **backend** | DB 조회 |
| JOB-010/011/012 (smart-skill) | **backend** | DB만 |

---

## 2. ROBOT-004 commandType별 매핑

명세 §4 ROBOT-004의 `commandType`별로 다른 cmd 토픽으로 변환됨. **backend가 HTTP 요청 받으면 commandType을 보고 어느 토픽으로 publish할지 결정**.

| commandType | 매핑 cmd 토픽 | payload 변환 |
|---|---|---|
| `STOP` | `cmd/stop` | `{reason: parameters.reason, graceful: true}` |
| `EMERGENCY_STOP` | `cmd/stop` | `{reason: parameters.reason, graceful: false}` |
| `MOVE_HOME` | `cmd/move` | `{actionType:"HOME", homeName: parameters.homeName ?? "default", speed, acceleration}` |
| `START` | `cmd/recover` | `{reason: parameters.reason ?? "USER_REQUEST"}` |
| ~~`PAUSE`~~ | — | **1차 MVP 폐기** |
| ~~`RESUME`~~ | — | **1차 MVP 폐기** |

⚠️ `parameters.speed`는 commandType별로 schema가 다름:
- `MOVE_HOME`에만 `speed`/`acceleration` 의미 있음
- `START`/`STOP`/`EMERGENCY_STOP`은 `reason`만. `speed` 인자 없음
- backend가 ROBOT-004 명세서를 generic schema(`parameters: {speed}`)로 가정하지 말 것

> ⚠️ **용어 정정 (2026-05-14)** — commandType `EMERGENCY_STOP`은 historical 이름이며 실제 동작은 **SW halt (URScript `stopj`)** 입니다. 전기 차단형 E-Stop이 아닙니다. 권장 정정명: `HALT` (backend API spec 협의 후 변경). 변경 시 web/UI 표기도 함께 검토 필요. **진짜 전기 차단형 E-Stop**은 펜던트 빨간 버튼 / 외부 estop 회로로만 트리거되며, `evt/safety`의 `ROBOT_EMERGENCY_STOP`(7) / `SYSTEM_EMERGENCY_STOP`(6) mode로 노출됩니다 (cmd path 없음). 자세한 구분은 [`web_mqtt_bridge.md` §4.2/§4.7](web_mqtt_bridge.md) 참조.

> ⚠️ **eventType 정정 (2026-05-14)** — `EMERGENCY_STOP_TRIGGERED` → **`STOP_TRIGGERED`** 로 변경됨. adapter 코드 + docs 18곳 일괄 변경. backend 측 `mqtt_data_reference.md`와 `robot_interface_spec.md`에도 동기화 필요 (Line 114, 307, 321; 405 등 — backend 팀 작업).

> 📢 **신규 토픽 (2026-05-15)** — `cmd/move_tcp` + `cmd/move_joint` 추가:
> - **목적**: frontend가 TCP/Joint 슬라이더로 자세 직접 변경할 수 있도록. **양방향 동기화 시연 준비**
> - **facade pattern**: 외부 토픽은 분리(`move_tcp` vs `move_joint`)하되 내부 구현은 1차 MVP에서 기존 cmd/move와 동일 path (Pilz plan+execute) 사용. 미래 streaming jog 도입 시 토픽 contract 그대로 두고 내부만 교체
> - **cmd/move_tcp** payload: cmd/move와 동일 (`posX/Y/Z` + `rotX/Y/Z` + `motionType` + `speed/acc` + `dryRun`)
> - **cmd/move_joint** payload: `{jointAngles: [j1..j6] 또는 {j1..j6}, speed, acceleration, dryRun}`. **list/dict 둘 다 지원** (evt/status currentJointAngles의 dict 형태와 호환)
> - **기존 cmd/move**: 그대로 유지 (backward-compat). 새 코드는 `cmd/move_tcp` 권장
> - **latency 주의**: plan+execute 모델이라 1~2초. 펜던트 수준 streaming jog는 2차 MVP (별 channel 필요). 발표 데모용 "버튼 누르면 동작" 수준은 충분
> - **자세 일관성**: cmd/move_joint는 IK 우회라 ISSUE-2(8-solution) / ISSUE-3(frame 정합) 영향 없음 — Joint 슬라이더 시연에 안정적
> - 자세한 spec: [`web_mqtt_bridge.md` §4.1 / §4.1.1](web_mqtt_bridge.md) 참조

---

## 3. Gripper 필드 정책 (ROBOT-005)

```
ros2 service call /ur5/set_gripper voice_robot_interfaces/srv/SetGripper \
  "{action: 'close'|'open'|'stop', width_mm, force_n}"
```

이 service의 `action` 라벨은 OnRobot 2FG7 입장에서 의미 없음 (close/open 모두 동일한 `FGCommand.GRIP` 명령, target_diameter 절대값으로만 동작). **adapter가 `action="close"` 고정**해서 호출.

### backend → MQTT payload

```json
cmd/gripper {
  "payload": { "width": 30.0, "force": 40.0 }
}
```

| 필드 | 단위 | 설명 |
|---|---|---|
| `width` | mm | 목표 그리퍼 폭 (0~stroke_mm, OnRobot 2FG7 기준 30~70mm 권장) |
| `force` | N | 그립 힘 (OnRobot 2FG7 기준 20~140 N. driver 내부에서 % 변환) |

**backend는 `commandType`/`OPEN`/`CLOSE`/`HOLD`/`STOP` 라벨 보내지 말 것**. width/force만.
그립 도중 단독 정지는 1차 MVP 미포함 — robot 전체 정지가 필요하면 `cmd/stop` 사용.

회신: `evt/event GRIPPER_DONE` (`objectDetected` echo 포함) 또는 `GRIPPER_FAILED`.

---

## 4. JOB-006 → cmd/run_program 변환

### 4.1 9-step program 흐름 (adapter 내부, 참고용)

`cmd/run_program` 1회 수신 시 adapter가 ext_control RunProgram service로 다음을 실행:

```
setup:    PTP to home_waypoint

loop × repeatCount:
  1. PTP to source approach (z + approachOffsetZ)
  2. action gripper_open      ← pre-pickup reset (releaseWidth)
  3. LIN to source (하강)
  4. action gripper_close     ← gripWidth / gripForce
  5. LIN to source approach (상승)
  6. PTP to target approach
  7. LIN to target (하강)
  8. action gripper_open      ← releaseWidth
  9. LIN to target approach (상승)

teardown: PTP to home_waypoint
```

step 2(gripper_open pre-pickup reset)는 안전 조치 — 이전 동작이나 임의 폭에서 시작할 수 있어서 source 하강 전 항상 releaseWidth로 열어두기. step 4(grip)와 step 8(release)이 실제 pickplace 동작.

### 4.2 cmd/run_program payload

```json
{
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

| 필드 | 단위 | 기본 | 설명 |
|---|---|---|---|
| `source.posX/Y/Z` | mm | — | pick 위치 (base_link 좌표) |
| `source.rotX/Y/Z` | deg | — | pick TCP 자세 (RPY) |
| `target.posX/Y/Z`, `target.rotX/Y/Z` | mm/deg | — | place 위치/자세 |
| `homeName` | string | `"home"` | 시작/종료 home pose 이름 |
| `approachOffsetZ` | mm | 100.0 | source/target 위 approach 거리 (PTP→LIN 하강 패턴) |
| `speed` | 0~1 | 0.3 | velocity scale |
| `acceleration` | 0~1 | 0.3 | acceleration scale |
| `gripWidth` | mm | 37.5 | step 4 grip target_diameter |
| `releaseWidth` | mm | 55.0 | step 2 + 8 release target_diameter |
| `gripForce` | N | 40.0 | grip 힘 |
| `repeatCount` | int | 1 | loop 반복 횟수 |

### 4.3 명세 §8 step 배열 → cmd/run_program payload 변환

backend는 DB에 명세 §8 step 배열 model 유지하되, JOB-006 실행 시점에 step 배열에서 추출:

| §8 step 필드 | cmd/run_program 필드 |
|---|---|
| `step[?].actionType="PICK"`의 좌표 | `source.{posX/Y/Z, rotX/Y/Z}` |
| `step[?].actionType="PICK"`의 width (또는 gripAction param) | `gripWidth` |
| `step[?].actionType="PLACE"`의 좌표 | `target.{posX/Y/Z, rotX/Y/Z}` |
| `step[?].actionType="PLACE"`의 width | `releaseWidth` |
| `step[?].actionType="HOME"`의 homeName (또는 program-level default) | `homeName` |
| backend metadata 또는 신규 필드 | `gripForce`, `approachOffsetZ`, `repeatCount` |

### 4.4 1차 MVP 제약

- **PICK 1개 + PLACE 1개 한정**. 자유 step 시퀀스(여러 PICK/PLACE/MOVE 혼합)는 2차 MVP
- **좌표는 posX/Y/Z + rotX/Y/Z만**. `jointAngles` 1차 MVP 폐기 (cartesian만)
- **`blendRadius` 폐기**. multi-step blend는 `approachOffsetZ`로 대체
- 회신은 `JOB_STARTED` 즉시 + `JOB_COMPLETED`/`JOB_FAILED` 최종 1회. 중간 step별 STEP_STARTED는 1차 MVP 미발행 (progress는 evt/status의 `motionState`로 간접 확인)

---

## 5. 통신 layer 핵심 (이거 안 보고 가면 robot 이중 처리 위험)

### 5.1 Envelope

모든 메시지는 다음 봉투:

```json
{
  "messageId": "{UUID v7}",
  "timestamp": "{ISO 8601 + tz}",
  "correlationId": "{executionId 또는 idempotencyKey}",
  "payload": { ... }
}
```

### 5.2 messageId — dedup용

- **재송신 시 같은 messageId 유지**. broker/network 이슈로 backend가 재발행하는 경우 반드시 같은 UUID. 새 UUID 생성하면 adapter dedup 못 함 → robot 이중 처리
- 신규 명령은 매번 새 UUID v7

### 5.3 correlationId — 추적용

- HTTP `Idempotency-Key` 헤더를 그대로 사용 가능
- adapter가 evt에 echo해서 돌려줌 → backend가 `recipe_log` 매핑 키로 사용

### 5.4 QoS / retain

| 토픽 | QoS | retain | 비고 |
|---|---|---|---|
| `cmd/*` | 1 | false | 명령 |
| `evt/status` | 0 | **true** | 10Hz status |
| `evt/event` | 1 | false | one-shot 이벤트 |
| `evt/safety` | 1 | **true** | SafetyMode 전이 |
| `evt/freedrive` | 1 | **true** | freedrive 상태 |
| `system/heartbeat` | 0 | false | 1Hz |

⚠️ **retain=true 토픽 함정**: backend가 broker subscribe한 직후 `evt/status`/`evt/freedrive`/`evt/safety`에서 메시지 1개 자동 도착. 이건 **현재 상태 snapshot**으로 처리. "방금 발생한 이벤트"로 잘못 처리하면 dashboard 이상 동작.

---

## 6. errorCode 카탈로그

backend가 evt에서 받게 될 에러 코드:

| errorCode | 의미 | 회신 토픽 |
|---|---|---|
| `BR-001` | emergency_stop service 가용 불가 | cmd/stop |
| `BR-002` | move action server 가용 불가 | cmd/move STEP_FAILED |
| `BR-003` | send_goal 실패 | cmd/move STEP_FAILED |
| `BR-004` | action server goal reject | cmd/move STEP_FAILED |
| `BR-005` | SetGripper service 가용 불가/timeout | cmd/gripper GRIPPER_FAILED |
| `BR-006` | recover service 가용 불가 | cmd/recover RECOVER_FAILED |
| `BR-007` | SaveProgram/RunProgram service 가용 불가 | cmd/run_program JOB_FAILED |
| `RB-100` | move plan/controller fail | cmd/move STEP_FAILED. message에 INVALID_MOTION_PLAN / CONTROL_FAILED 등 |
| `RB-200` | gripper hardware timeout 또는 success=false | cmd/gripper GRIPPER_FAILED |
| `RB-300` | recover 후 SafetyMode NORMAL 미복귀 | cmd/recover RECOVER_FAILED |
| `RB-400` | RunProgram step 실패 | cmd/run_program JOB_FAILED. message에 step 상세 |

- `BR-*` = adapter 측 가용성 문제 (재시도/장애 알림 권장)
- `RB-*` = robot/planner/gripper 측 실행 문제 (사용자 알림 권장)

---

## 7. 비동기 처리 권고

cmd publish 후 결과 도착까지 수십 ms ~ 수십 초. backend가 HTTP를 동기 block하지 말 것:

1. **HTTP 즉시 응답** — backend가 cmd publish 직후 200 반환. body에 `executionId` 등 추적 ID만
2. **최종 결과는 WebSocket** — adapter evt/event 수신 후 frontend에 broadcast (`robot.command.completed` 등)
3. **timeout 정책** — evt 안 오면 30초 후 STALE 처리 + alerts 발행 등. adapter 책임 아님

---

## 8. 시뮬레이션 로봇 (ROBOT-014)

`robot.serial_number LIKE 'SIM-%'` + `mqtt_topic IS NULL`인 로봇은 **실 MQTT 발행 안 함**. backend 내부 시뮬레이터가 직접 `robot_status` 갱신 + `evt/event` 동등 형식 결과 내부 생성. 명세 §13.5 정책 그대로.

---

## 9. 검증 현황 (URSim 기반)

| 시나리오 | 검증 |
|---|---|
| evt/status 10Hz 실 robot 값 흐름 | ✅ |
| cmd/freedrive enable + 5초 timeout 자동 만료 | ✅ |
| cmd/move actionType=HOME | ✅ |
| cmd/move 자유 좌표 (MOVE_J / MOVE_L) | ✅ FAILURE path (INVALID_MOTION_PLAN) / SUCCESS path 검증 |
| cmd/stop 즉시 정지 (~2ms latency) | ✅ |
| **동작중 cmd/move + cmd/stop 급정지** | ✅ STEP_STARTED → 중간 STOP_TRIGGERED → STEP_FAILED CONTROL_FAILED |
| cmd/gripper (그리퍼 미연결 환경 → RB-200) | ✅ |
| cmd/recover | 단위 테스트만 (실 환경은 estop 후 시도 가능) |
| cmd/run_program | 단위 테스트만 (실 환경 검증 시 source/target waypoint yaml 필요) |
| Idempotency dedup | ✅ 같은 messageId 재전송 dropped |
| evt/safety SafetyMode 전이 retain | ✅ NORMAL→PROTECTIVE_STOP |

단위 테스트 98 PASS.

---

## 10. cross-ref

- 통신 layer 전체 spec: [`web_mqtt_bridge.md`](web_mqtt_bridge.md)
- API ↔ MQTT 매핑 매트릭스 + 시나리오: [`web_backend_integration.md`](web_backend_integration.md)
- 어댑터 구현 코드: [`/omni_kit/src/web/web_bridge/`](../../omni_kit/src/web/web_bridge/)
- ext_control service/action 인터페이스: [`/docs/ur5_quickstart.md`](../ur5_quickstart.md)
- 원본 API 명세서: [`/web/docs/spec/API명세서_수정본.md`](../../web/docs/spec/API명세서_수정본.md)

---

## 11. 변경 이력

| 날짜 | 변경 |
|---|---|
| 2026-05-13 | 초안. 사용자 결정 사항(ROBOT-004 4개 매핑, gripper 정책, 9-step program 흐름, 좌표 정책) + 통신 layer 핵심 + errorCode 카탈로그 + 비동기 처리 권고 + SIM 정책 + 검증 현황 |
| 2026-05-14 | **용어 B안 정정** — eventType `EMERGENCY_STOP_TRIGGERED` → `STOP_TRIGGERED` (adapter 18곳 일괄 변경). 진짜 전기 차단형 E-Stop은 `evt/safety` `ROBOT_EMERGENCY_STOP`/`SYSTEM_EMERGENCY_STOP` mode로만 노출됨을 SSOT에 명시. commandType `EMERGENCY_STOP` → `HALT` 정정 권장 (backend API spec 협의 사항). backend 측 `mqtt_data_reference.md`, `robot_interface_spec.md` 동기화 필요. |
| 2026-05-15 | **신규 토픽 cmd/move_tcp + cmd/move_joint** — 양방향 동기화 발표 준비. facade pattern으로 외부 토픽 분리하되 1차 MVP는 cmd/move와 동일 path 사용 (Pilz plan+execute). cmd/move_joint는 jointAngles list/dict 둘 다 지원, IK 우회로 ISSUE-2/3 영향 없음. MoveToPose.action에 `joint_angles_deg` 필드 추가 (backward-compat). 단위 테스트 5개 추가 (총 104 PASS). |
