# MQTT Topic Reference — backend ↔ web_bridge

backend가 frontend 버튼/API를 MQTT 토픽으로 매핑할 때 reference로 사용하는 한 페이지 문서. 상세 spec/예시는 [`web_mqtt_bridge.md`](web_mqtt_bridge.md) 참조.

> 최신 변경 (2026-05-18):
> - **cmd/speedj 제안 (§4.8, PROPOSED — bridge 미구현)**: 연속 속도 jog. 합의·구현 요청.
>   미구현 동안 backend 는 cmd/move_joint single-flight 스트림으로 에뮬레이트(인터림).
>
> 최신 변경 (2026-05-15):
> - cmd/move_tcp + cmd/move_joint 신설 (frontend TCP/Joint 슬라이더용)
> - eventType `EMERGENCY_STOP_TRIGGERED` → `STOP_TRIGGERED`
> - heartbeat 토픽 `omnikit/system/heartbeat` (omnikit/ prefix 포함 — backend 코드 점검 필요)

---

## 1. 브로커 정보

| 항목 | 값 |
|---|---|
| host | `k14s303.p.ssafy.io` (EC2 통합 broker) |
| port (TCP) | `1883` |
| port (WSS, Nginx proxy) | `443` 또는 `80` → `/mqtt` path |
| username | `omnikit` |
| password | (별도 전달) |
| robotId | `2019350996` (DB `robot.mqtt_topic`에 `omnikit/2019350996` 등록) |

---

## 2. 공통 Envelope

모든 cmd/evt 메시지는 다음 wrapper 사용:

```json
{
  "messageId": "UUID v7",
  "timestamp": "2026-05-15T07:45:00.000Z",
  "correlationId": "백엔드가 cmd 발행 시 설정. evt 회신에 echo",
  "payload": { ... }
}
```

| 필드 | 의미 |
|---|---|
| `messageId` | **dedup용**. 같은 messageId 재전송 시 web_bridge가 drop. 재시도 시 새 UUID v7 |
| `correlationId` | **추적용**. execution lifecycle 동안 동일. 재시도 시 같은 값 유지 |
| `timestamp` | ISO 8601 UTC. 디버그용 |

---

## 3. 토픽 카탈로그

### Server → Robot (backend publish)

| 토픽 | QoS | retain | 용도 |
|---|---|---|---|
| `omnikit/2019350996/cmd/move` | 1 | false | 단일 step 모션 (deprecated 후보 — cmd/move_tcp 권장) |
| **`omnikit/2019350996/cmd/move_tcp`** | 1 | false | **TCP 좌표 기반 모션** (frontend TCP 슬라이더) |
| **`omnikit/2019350996/cmd/move_joint`** | 1 | false | **Joint 직접 제어** (frontend Joint 슬라이더) |
| `omnikit/2019350996/cmd/stop` | 1 | false | 즉시 정지 (SW halt, URScript stopj) |
| `omnikit/2019350996/cmd/freedrive` | 1 | false | Free Drive enable/disable |
| `omnikit/2019350996/cmd/gripper` | 1 | false | 그리퍼 제어 (width/force) |
| `omnikit/2019350996/cmd/recover` | 1 | false | E-Stop / Protective-Stop 복구 (ROBOT-004 START) |
| `omnikit/2019350996/cmd/run_program` | 1 | false | pickplace program 1회 실행 (JOB-006) |
| `omnikit/2019350996/cmd/speedj` | 1 | false | 연속 속도 jog (**PROPOSED §4.8 — bridge 미구현**) |

### Robot → Server (web_bridge publish)

| 토픽 | QoS | retain | 용도 |
|---|---|---|---|
| `omnikit/2019350996/evt/status` | 0 | **true** | 주기 상태 (10Hz). joint 6축 + TCP pose + freeDriveActive 등 |
| `omnikit/2019350996/evt/event` | 1 | false | cmd 결과 (STEP_*, STOP_TRIGGERED, GRIPPER_*, JOB_*, RECOVER_*) |
| `omnikit/2019350996/evt/safety` | 1 | **true** | SafetyMode 전이 (NORMAL/PROTECTIVE_STOP/ROBOT_EMERGENCY_STOP 등) |
| `omnikit/2019350996/evt/freedrive` | 1 | **true** | Free Drive 상태 변화 |
| `omnikit/2019350996/evt/conversation` | 1 | false | LLM 대화 한 줄 (STT user 발화 + LLM assistant 응답) |
| `omnikit/system/heartbeat` | 0 | false | adapter 생존 확인 (1Hz). robotId 별이 아닌 system 단일 토픽 |

---

## 4. cmd 토픽 상세

### 4.1 `cmd/move_tcp` — TCP 좌표 모션

```json
{
  "payload": {
    "stepOrder": 2,
    "actionType": "MOVE",
    "motionType": "MOVE_J",
    "posX": 420.5, "posY": 45.0, "posZ": 230.0,
    "rotX": 180.0,   "rotY": 0.0, "rotZ": -90.0,
    "homeName": "home",
    "speed": 0.25, "acceleration": 0.2,
    "dryRun": false
  }
}
```

| 필드 | 타입 | 필수 | 기본 | 설명 |
|---|---|---|---|---|
| `stepOrder` | int | n | null | evt 회신에 echo |
| `actionType` | enum | n | `"MOVE"` | `MOVE` (자유 좌표) / `HOME` (named home으로 PTP) |
| `motionType` | enum | n | `"MOVE_J"` | `MOVE_J`=PTP / `MOVE_L`=LIN. HOME일 땐 무시 |
| `posX/Y/Z` | float (mm) | y (HOME 외) | 0.0 | base_link 기준 TCP 위치 |
| `rotX/Y/Z` | float (deg) | y (HOME 외) | 0.0 | base_link 기준 TCP RPY |
| `homeName` | string | n | `""` | actionType=HOME일 때. `""`/`"default"` 등록 |
| `speed` | float (0~1) | n | 모델 default | velocity scaling factor |
| `acceleration` | float (0~1) | n | 모델 default | acceleration scaling factor |
| `dryRun` | bool | n | false | true면 plan만, 실 이동 없음 |

**회신**: `evt/event STEP_STARTED` 즉시 → `STEP_COMPLETED`/`STEP_FAILED`

⚠️ **frame 정합 이슈 (ISSUE-3)**: `evt/status` currentPos를 그대로 posX/Y/Z에 넣으면 IK 실패할 수 있음. dryRun:true 먼저 확인 권장. 자세 일관성도 IK solution 의존(ISSUE-2) — joint 직접 제어가 안전하면 `cmd/move_joint` 사용.

`cmd/move`는 cmd/move_tcp와 동일 path (backward-compat 유지).

### 4.2 `cmd/move_joint` — Joint 직접 제어

```json
{
  "payload": {
    "stepOrder": 7,
    "jointAngles": [12.0, -45.0, 90.0, -45.0, 12.0, 0.0],
    "speed": 0.05, "acceleration": 0.05,
    "dryRun": false
  }
}
```

또는 dict 형태 (`evt/status.currentJointAngles`와 호환):

```json
{ "jointAngles": {"j1": 12.0, "j2": -45.0, "j3": 90.0, "j4": -45.0, "j5": 12.0, "j6": 0.0} }
```

| 필드 | 타입 | 필수 | 기본 | 설명 |
|---|---|---|---|---|
| `stepOrder` | int | n | null | evt 회신에 echo |
| `jointAngles` | array[6] (deg) **또는** dict `{j1..j6}` | y | — | **list/dict 둘 다 지원** |
| `speed` | float (0~1) | n | 모델 default | velocity scaling factor |
| `acceleration` | float (0~1) | n | 모델 default | acceleration scaling factor |
| `dryRun` | bool | n | false | true면 plan만 |

**회신**: `evt/event STEP_STARTED actionType="JOINT"` 즉시 → `STEP_COMPLETED`/`STEP_FAILED`
**Validation**: `jointAngles.length != 6` → `STEP_FAILED errorCode:"RB-100" reason:"jointAngles must have 6 values, got N"`

**장점**: IK 우회 — ISSUE-2(자세 8-solution 고정) / ISSUE-3(frame 정합) 영향 없음. Joint 슬라이더 시연에 안정적.

### 4.3 `cmd/stop` — 즉시 정지 (SW halt)

```json
{ "payload": { "reason": "USER_REQUEST", "graceful": false } }
```

| 필드 | 타입 | 필수 | 기본 | 설명 |
|---|---|---|---|---|
| `reason` | string | n | `"USER_REQUEST"` | 정지 사유 (감사 로그) |
| `graceful` | bool | n | false | true=감속 정지, false=즉시 정지. **둘 다 SW halt** |

**우선순위 최상**: 다른 cmd 처리 중이어도 즉시 우선.
**회신**: `evt/event STOP_TRIGGERED trigger:"user"` + (부수) `evt/safety` PROTECTIVE_STOP 진입.

⚠️ **cmd/stop은 전기 차단형 E-Stop 아님**. URScript stopj 발행이며 driver가 결과적으로 SafetyMode를 PROTECTIVE_STOP으로 진입시킴. 진짜 E-Stop은 펜던트 빨간 버튼 → `evt/safety` `ROBOT_EMERGENCY_STOP(7)` / `SYSTEM_EMERGENCY_STOP(6)`.

### 4.4 `cmd/freedrive` — Free Drive 토글

```json
{ "payload": { "enabled": true, "timeoutSeconds": 30 } }
```

| 필드 | 타입 | 필수 | 기본 | 설명 |
|---|---|---|---|---|
| `enabled` | bool | y | — | true=enable, false=disable |
| `timeoutSeconds` | float | n | config default | enable 시 timeout (이후 자동 disable) |

**회신**: `evt/freedrive {active:true/false, reason, remaining?}` retain.

### 4.5 `cmd/gripper` — OnRobot 2FG 제어

```json
{ "payload": { "width": 40, "force": 40 } }
```

| 필드 | 타입 | 필수 | 기본 | 설명 |
|---|---|---|---|---|
| `width` | float (mm) | y | — | target diameter (2FG7: 33~71mm 범위) |
| `force` | float (N) | y | — | grip force (2FG7: 20~140N) |

adapter는 OnRobot 입장에서 close/open이 동일 GRIP 명령이라 `action="close"` 고정 후 호출. 실제 동작은 target diameter 절대값.

**회신**: `evt/event GRIPPER_DONE result:SUCCESS objectDetected:true|false` 또는 `GRIPPER_FAILED`.

### 4.6 `cmd/recover` — Protective Stop / SW halt 복구

```json
{ "payload": { "reason": "USER_REQUEST" } }
```

| 필드 | 타입 | 필수 | 기본 | 설명 |
|---|---|---|---|---|
| `reason` | string | n | `"USER_REQUEST"` | 복구 사유 |

ext_control이 `unlock_protective_stop` + `dashboard play` + program_running 대기 + (옵션) controller switch 수행.

**회신**: `evt/event RECOVER_DONE result:SUCCESS message:"OK unlock=1 play=1 rpr=1 fstop=1 switch=1"` 또는 `RECOVER_FAILED`.

⚠️ **POWER_OFF 상태 복구 X**: 펜던트 E-Stop release 후 RobotMode가 POWER_OFF면 cmd/recover로 RUNNING까지 못 감 (power_on/brake_release 미포함). 운영자 펜던트 직접 처리 필요.

### 4.7 `cmd/run_program` — pickplace 1회 실행

```json
{
  "payload": {
    "jobId": "exec-401",
    "jobName": "포장 시나리오 A",
    "repeatCount": 1,
    "homeName": "home",
    "approachOffsetZ": 100,
    "speed": 0.3, "acceleration": 0.1,
    "gripWidth": 37.5, "releaseWidth": 55, "gripForce": 40,
    "source": {"posX": 498.6, "posY": -200.6, "posZ": 209.5,
               "rotX": 179.8, "rotY": -0.1, "rotZ": -90.1},
    "target": {"posX": 498.9, "posY": 198.5, "posZ": 207.2,
               "rotX": 179.5, "rotY": -0.3, "rotZ": -90.3}
  }
}
```

| 필드 | 타입 | 필수 | 기본 | 설명 |
|---|---|---|---|---|
| `jobId` | string | n | `"unknown"` | recipe_log execution_id 매핑 |
| `jobName` | string | n | `""` | 표시용 |
| `repeatCount` | int | n | 1 | program 반복 횟수 |
| `homeName` | string | n | `"home"` | yaml 등록된 home waypoint |
| `approachOffsetZ` | float (mm) | n | 100.0 | source/target 위 approach 거리 |
| `speed`/`acceleration` | float (0~1) | n | 0.3 | scaling factor |
| `gripWidth` | float (mm) | n | 37.5 | grip 시 target diameter |
| `releaseWidth` | float (mm) | n | 55.0 | release 시 target diameter |
| `gripForce` | float (N) | n | 40.0 | grip force |
| `source` | object | n | (yaml 사용) | source waypoint pose override. 누락 시 yaml `B.yaml` 사용 |
| `target` | object | n | (yaml 사용) | target waypoint pose override. 누락 시 yaml `D.yaml` 사용 |

source/target 누락 시 fallback: adapter가 `frame_id=""`로 PoseStamped 채워 ext_control이 yaml waypoint 그대로 사용. **누락(키 자체 없음) ≠ 빈 dict {} ≠ {posX:0,...}** — 후자 둘은 (0,0,0) override로 동작해 IK 실패.

**회신**: `evt/event JOB_STARTED` 즉시 → 9-step 실행 (중간 evt 없음, motion_state로 간접 확인) → `JOB_COMPLETED stepsExecuted:N` 또는 `JOB_FAILED RB-400`.

---

### 4.8 `cmd/speedj` — 연속 속도 jog (PROPOSED, bridge 미구현)

> 상태: **제안 — bridge 합의/구현 대기**. 아래 ⚠️ 인터림 참조.

연속 jog(옵션 C): frontend 가 버튼 누름 시 START 1회, 뗌 시 STOP 1회. 절대목표를
고빈도 반복 전송하던 기존 방식의 적체/지연(409, bridge buffering)을 단일 토픽으로 제거.

```json
{
  "payload": {
    "jointIndex": 2,
    "direction": 1,
    "velocityDegPerSec": 30.0,
    "enable": true
  }
}
```

| 필드 | 타입 | 필수 | 기본 | 설명 |
|---|---|---|---|---|
| `jointIndex` | int 0~5 | y | — | 제어 축 |
| `direction` | int ±1 | y | — | 증감 방향 (velocity 부호) |
| `velocityDegPerSec` | float | n | 모델 default | 관절 각속도. URScript `speedj` qd |
| `enable` | bool | y | — | `true`=jog 시작/유지, `false`=정지 (speedj 0 / `stopj`) |

의도: backend 가 `START_JOG_JOINT` → `{enable:true}`, `STOP_JOG_JOINT` →
`{enable:false}` 를 **각 1회씩** 발행. bridge 가 URScript `speedj([...])` 로 연속 구동
+ deadman watchdog(권장 ≤500ms — enable 갱신/STOP 유실 시 자동 `stopj`) 유지.
단일 토픽이라 적체/지연 없음.

**회신**: `evt/event JOB_STARTED`/... 대신 `evt/event` `JOG_STARTED` (enable:true) /
`JOG_STOPPED` (enable:false 또는 watchdog), `result` SUCCESS/FAILURE, `correlationId` echo.

> ⚠️ **interim (bridge 미구현 동안)**: backend(`RealRobotJogService`)가
> `cmd/move_joint` 절대목표를 **single-flight**(직전 `STEP_COMPLETED`/`STEP_FAILED`
> 수신 후에만 다음 1건)로 wall-clock Δ(속도×경과초) 만큼 스트리밍하여 에뮬레이트한다.
> `cmd/speedj` 구현·합의 시 backend 를 이 경로로 전환(move_joint 에뮬레이션 제거).

---

## 5. evt 토픽 상세

### 5.1 `evt/status` (10Hz, retain=true)

```json
{
  "payload": {
    "robotStatus": "CONNECTED",
    "freeDriveActive": false,
    "motionState": "idle",
    "currentPosX": -486.9, "currentPosY": -109.15, "currentPosZ": 252.95,
    "currentRotX": 180.0,  "currentRotY": 0.0,    "currentRotZ": -90.0,
    "currentJointAngles": {"j1": 0, "j2": -90, "j3": 90, "j4": -90, "j5": -90, "j6": 0}
  }
}
```

| 필드 | 타입 | 설명 |
|---|---|---|
| `robotStatus` | enum | `CONNECTED` / `INITIALIZING`. **bridge ↔ ROS 연결 상태**. RobotMode 의미 아님 |
| `freeDriveActive` | bool | `motionState == "freedrive"` 때 true |
| `motionState` | string | `idle` / `planning` / `executing` / `cancelling` / `error` / `freedrive`. **`running_program`은 미사용** — recipe 단위는 evt/event JOB_* 으로 판단 |
| `currentPosX/Y/Z` | float (mm) | TCP 위치 |
| `currentRotX/Y/Z` | float (deg) | TCP RPY |
| `currentJointAngles` | dict `{j1..j6}` | joint 각도 (deg) |

### 5.2 `evt/event` (QoS 1, retain=false)

```json
{ "payload": { "eventType": "STEP_COMPLETED", "result": "SUCCESS", "stepOrder": 2, "message": "OK", "errorCode": null } }
```

eventType 카탈로그 — backend switch 분기 필요:

| eventType | result | 발생 | 추가 필드 |
|---|---|---|---|
| `STEP_STARTED` | (없음) | cmd/move /move_tcp /move_joint 수신 직후 | `stepOrder`, `actionType` (cmd/move_joint면 `"JOINT"`) |
| `STEP_COMPLETED` | SUCCESS | cmd/move 류 완료 | `stepOrder`, `message`, `errorCode:null` |
| `STEP_FAILED` | FAILURE | cmd/move 류 실패 | `errorCode`, `reason`, `message` |
| `EXECUTION_FAILED` | FAILURE | service 호출 자체 실패 (가용성 등) | `errorCode:"BR-001"`, `reason` |
| **`STOP_TRIGGERED`** | SUCCESS/FAILURE | cmd/stop 처리 완료 또는 motion_state error 진입 | `trigger:"user"/"external"`, `reason` |
| `GRIPPER_DONE` | SUCCESS | cmd/gripper 성공 | `objectDetected`, `message` |
| `GRIPPER_FAILED` | FAILURE | cmd/gripper 실패 | `errorCode`, `message` |
| `RECOVER_DONE` | SUCCESS | cmd/recover 성공 | `reason`, `message` |
| `RECOVER_FAILED` | FAILURE | cmd/recover 실패 | `errorCode`, `message` |
| `JOB_STARTED` | (없음) | cmd/run_program 수신 직후 | `jobId`, `jobName`, `repeatCount` |
| `JOB_COMPLETED` | SUCCESS | cmd/run_program 시퀀스 성공 | `jobId`, `stepsExecuted`, `message` |
| `JOB_FAILED` | FAILURE | cmd/run_program 시퀀스 실패 | `errorCode`, `jobId`, `stepsExecuted`, `message` |
| `RECONNECTED` | (없음) | adapter broker (재)접속 | — |
| `DISCONNECTED` | (없음) | adapter 종료 (LWT 또는 정상 종료) | `reason:"bridge_lwt"` |

### 5.3 `evt/safety` (retain=true)

```json
{ "payload": { "safetyMode": "PROTECTIVE_STOP", "modeId": 3, "previousMode": "NORMAL" } }
```

| safetyMode | id | 의미 |
|---|---|---|
| `NORMAL` | 1 | 정상 |
| `REDUCED` | 2 | reduced mode |
| **`PROTECTIVE_STOP`** | 3 | 충돌/과부하 또는 SW halt(cmd/stop) 결과 |
| `RECOVERY` | 4 | 복구 모드 |
| `SAFEGUARD_STOP` | 5 | 안전 입력 (펜스 등) |
| **`SYSTEM_EMERGENCY_STOP`** | 6 | **시스템 estop 회로** |
| **`ROBOT_EMERGENCY_STOP`** | 7 | **펜던트 빨간 버튼** |
| `VIOLATION` | 8 | safety limit 위반 |
| `FAULT` | 9 | fault |
| (10~13 — UR 공식 enum) | | |

**진짜 E-Stop**: mode 6/7 — cmd path로 못 트리거. 펜던트 또는 외부 안전 회로만.
**SW halt vs 자연 PROTECTIVE_STOP 구분**: 직전 `evt/event STOP_TRIGGERED trigger:"user"` 있으면 SW halt, 없으면 외부 발 protective.

### 5.4 `evt/freedrive` (retain=true)

```json
{ "payload": { "active": true, "reason": "user_request", "remaining": 30.0 } }
```

| 필드 | 타입 | 설명 |
|---|---|---|
| `active` | bool | 현재 freedrive 활성 여부 |
| `reason` | string | `user_request` / `timeout` / `service_unavailable` 등 |
| `remaining` | float (sec) | enable 직후만. timeout까지 남은 시간 |

### 5.5 `evt/conversation` (QoS 1, retain=false)

LLM 대화 한 줄. STT 입력(user) + LLM 응답(assistant) 둘 다 같은 토픽으로 흐름.

```json
{
  "payload": {
    "role": "user",
    "content": "안녕",
    "turnId": 3
  }
}
```

| 필드 | 타입 | 설명 |
|---|---|---|
| `role` | enum | `"user"` (STT 발화) / `"assistant"` (LLM 응답) |
| `content` | string | 텍스트 본문 |
| `turnId` | int | 같은 사용자 발화 그룹 (user 1개 + assistant N개가 같은 id로 묶임) |

**발행 시점**:
- `user`: `/voice/transcript` 받자마자 (LLM round-trip 전, persona/stop-keyword 분기보다 먼저)
- `assistant`: LLM이 text block 반환할 때마다. multi-turn tool_use loop면 turn마다 발생 가능

**retain=false 이유**: streaming 흐름이라 새 subscriber는 진행 중인 대화부터만. 과거 대화는 backend가 자체 history로 관리.

**frontend 표시 권장**: 같은 `turnId`의 메시지를 그룹화. `assistant`는 동일 `turnId`로 여러 번 올 수 있어 **append 패턴**으로 누적.

### 5.6 `omnikit/system/heartbeat` (1Hz)

```json
{ "payload": { "uptimeSec": 12345.6 } }
```

adapter 살아있음 + uptime 표시. robotId 별이 아닌 system 단일 토픽 (한 backend가 여러 robot 어댑터 모니터링 시 단일 채널로 처리).

⚠️ **토픽 path 확인**: `omnikit/system/heartbeat` (omnikit/ prefix 포함). `system/heartbeat`은 잘못된 표기.

---

## 6. errorCode 카탈로그

`BR-*` = bridge 가용성 문제 / `RB-*` = robot/planner/gripper 실행 문제.

| code | 발생 토픽 | 의미 |
|---|---|---|
| `BR-001` | cmd/stop EXECUTION_FAILED | emergency_stop service 가용 불가 |
| `BR-002` | cmd/move 류 STEP_FAILED | move_to_pose action server 가용 불가 |
| `BR-003` | cmd/move 류 STEP_FAILED | send_goal 실패 (action client → server) |
| `BR-004` | cmd/move 류 STEP_FAILED | action server가 goal reject |
| `BR-005` | cmd/gripper GRIPPER_FAILED | SetGripper service 가용 불가 / timeout |
| `BR-006` | cmd/recover RECOVER_FAILED | recover service 가용 불가 |
| `BR-007` | cmd/run_program JOB_FAILED | SaveProgram / RunProgram service 가용 불가 |
| `RB-100` | cmd/move 류 STEP_FAILED | planner/controller fail. `message`에 상세 (예: INVALID_MOTION_PLAN, CONTROL_FAILED, jointAngles length mismatch) |
| `RB-200` | cmd/gripper GRIPPER_FAILED | gripper hardware timeout / SetGripper success=false |
| `RB-300` | cmd/recover RECOVER_FAILED | recover 호출됐지만 SafetyMode NORMAL 미복귀 |
| `RB-400` | cmd/run_program JOB_FAILED | RunProgram 도중 step 실패. `message`에 상세 |

---

## 7. cmd → evt 응답 매핑

| cmd 토픽 | 성공 evt | 실패 evt |
|---|---|---|
| `cmd/move`, `cmd/move_tcp`, `cmd/move_joint` | `STEP_STARTED` → `STEP_COMPLETED` | `STEP_FAILED` 또는 `EXECUTION_FAILED` (`BR-002`/`003`/`004`/`RB-100`) |
| `cmd/stop` | `STOP_TRIGGERED` (SUCCESS) | `EXECUTION_FAILED` (`BR-001`) |
| `cmd/freedrive` | `evt/freedrive {active}` retain | `evt/freedrive {reason:"service_unavailable"}` |
| `cmd/gripper` | `GRIPPER_DONE` | `GRIPPER_FAILED` (`BR-005`/`RB-200`) |
| `cmd/recover` | `RECOVER_DONE` | `RECOVER_FAILED` (`BR-006`/`RB-300`) |
| `cmd/run_program` | `JOB_STARTED` → `JOB_COMPLETED` | `JOB_FAILED` (`BR-007`/`RB-400`) |
| `cmd/speedj` (PROPOSED §4.8) | `JOG_STARTED` / `JOG_STOPPED` | `EXECUTION_FAILED` |

**correlationId echo**: 모든 evt 응답에 cmd 발행 시 박았던 `correlationId` 그대로 echo. backend가 그 값으로 execution 매핑.

---

## 8. 발견 이슈 (backend 매핑 시 참조)

| ISSUE | 영향 |
|---|---|
| ISSUE-2 | cmd/move_tcp(MoveToPose pose mode) 도착 자세가 IK 8-solution 중 하나로 고정. **frontend Joint 슬라이더는 cmd/move_joint로 보내야 안전** |
| ISSUE-3 | cmd/move_tcp 좌표 frame 정합 불일치 — evt/status currentPos 그대로 보내면 IK 실패 가능. dryRun:true 먼저 |

상세: [`known_issues.md`](../known_issues.md)

---

## 9. 검증 환경 (참고)

- Adapter는 `ros2 launch ur5_ext_control bringup.launch.py robot_ip:=<ip>` + `ros2 launch web_bridge web_bridge.launch.py broker_host:=k14s303.p.ssafy.io ...` 로 기동.
- backend가 직접 mosquitto_pub으로 검증 가능 — `docs/mqtt_bridge/validation_scenarios.md` S1~S9 시나리오 참조.
- 2026-05-15: 실로봇 + 원격 broker로 cmd/move_joint + cmd/move_tcp(HOME) + cmd/move_joint dict/잘못된 length 모두 검증 완료.
