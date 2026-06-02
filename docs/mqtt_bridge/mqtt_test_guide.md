# MQTT 통신 테스트 가이드

백엔드 ↔ MQTT 브로커 ↔ 로봇 어댑터 간 통신을 검증하는 단계별 테스트 가이드.

> 최종 갱신: 2026-05-14

---

## 테스트 레벨 개요

| 레벨 | 종류 | 브로커 필요 | 로봇 필요 | 소요 시간 |
|------|------|:---------:|:--------:|---------|
| L1 | 자동화 테스트 (unit + IT) | X | X | ~1분 |
| L2 | 로컬 수동 테스트 | O (Docker) | X | ~15분 |
| L3 | EC2 + 실제 로봇 테스트 | O | O | ~30분 |

---

## L1 — 자동화 테스트

### 유닛 테스트 (MqttEvtServiceTest)

브로커 없이 mock 기반으로 JOB 이벤트 핸들러 동작을 검증한다.

```bash
cd web/backend
./gradlew test --tests "com.omnikit.mqtt.MqttEvtServiceTest"
```

| 케이스 | 검증 내용 |
|--------|---------|
| `jOB_STARTED_*` | title='STARTED' 로그 INSERT + WS broadcastExecutionProgress |
| `jOB_COMPLETED_*` | title='SUCCESS' 로그 + robot_status IDLE UPDATE + WS broadcast |
| `jOB_FAILED_*` | title='FAILED' 로그 + robot_status ERROR UPDATE + errorCode content 포함 |
| `missing_correlationId_*` | correlationId 없으면 무시 (recipeLogRepository 미호출) |
| `non_numeric_correlationId_*` | 숫자 아닌 correlationId 무시 |
| `unknown_robotRecipeId_*` | DB에 없는 executionId 무시 |
| `retained_event_*` | retain=true 메시지 무시 |

### 전체 통합 테스트

```bash
./gradlew test
```

- `application-test.yml`의 `broker-url: tcp://localhost:11883` → 연결 불가 → graceful skip (WARN 로그)
- SIM 로봇(`SIM-` prefix) 사용 → MQTT publish 없이 DB/WS 흐름만 검증
- 모든 테스트 통과 시 기본 동작 이상 없음

---

## L2 — 로컬 수동 테스트

실제 MQTT 메시지 흐름을 손으로 확인한다. 로봇 없이 `mosquitto_pub`으로 evt를 시뮬레이션한다.

### 사전 준비

#### 1. Mosquitto 브로커 기동

```bash
docker run -d -p 1883:1883 --name mqtt eclipse-mosquitto:2
```

브로커 정상 확인:
```bash
docker logs mqtt
```

#### 2. DB에 비-SIM 테스트 로봇 설정

SIM 로봇은 MQTT를 스킵하므로, 실제 MQTT 흐름을 타려면 `serial_number`에 `SIM-` prefix가 없고 `mqtt_topic`이 설정된 로봇이 필요하다.

로컬 DB에서 기존 로봇을 임시로 변경:
```sql
-- 기존 SIM 로봇을 실제 로봇으로 전환 (테스트 후 원복)
UPDATE robot
SET serial_number = 'UR-REAL-001',
    mqtt_topic    = 'omnikit/2019350996'
WHERE robot_id = <your_robot_id>;
```

#### 3. Waypoint + PICK/PLACE 스텝 추가

`cmd/run_program`의 `source`/`target` 좌표를 채우려면 스텝에 waypointId가 연결되어 있어야 한다.

```sql
-- Waypoint 추가 (pick 위치)
INSERT INTO waypoint (waypoint_id, site_id, name,
    pos_x, pos_y, pos_z, rot_x, rot_y, rot_z, created_by, created_at)
VALUES (
    9000000000001,            -- 임의 ID
    <site_id>,
    'pick_pos',
    300.0, -200.0, 50.0,     -- TCP 위치 (mm)
    180.0, 0.0, 90.0,        -- TCP 자세 (deg)
    '<admin_user_uuid>',
    now()
);

-- Waypoint 추가 (place 위치)
INSERT INTO waypoint (waypoint_id, site_id, name,
    pos_x, pos_y, pos_z, rot_x, rot_y, rot_z, created_by, created_at)
VALUES (
    9000000000002,
    <site_id>,
    'place_pos',
    -300.0, -200.0, 50.0,
    180.0, 0.0, -90.0,
    '<admin_user_uuid>',
    now()
);
```

JOB 생성 시 스텝에 `waypointId`를 연결하거나 기존 스텝 UPDATE:
```sql
UPDATE step SET waypoint_id = 9000000000001 WHERE action_type = 'PICK' AND recipe_id = <recipe_id>;
UPDATE step SET waypoint_id = 9000000000002 WHERE action_type = 'PLACE' AND recipe_id = <recipe_id>;
```

---

### 터미널 구성 (4개)

| 터미널 | 역할 | 명령 |
|--------|------|------|
| **T1** | 백엔드 실행 | `./gradlew bootRun` |
| **T2** | cmd 감청 (백엔드 → 브로커 방향 확인) | `mosquitto_sub -h localhost -p 1883 -t "omnikit/#" -v` |
| **T3** | HTTP API 호출 | curl / Postman / HTTP 클라이언트 |
| **T4** | evt 발행 (로봇 응답 시뮬레이션) | `mosquitto_pub ...` |

백엔드 기동 후 로그에서 아래 확인:
```
[INFO] MQTT inbound adapter started — subscribed to evt/+ and system/heartbeat
```

---

### 시나리오 1 — JOB 실행 성공 흐름

**목표**: `cmd/run_program` 발행 → `JOB_STARTED` → `JOB_COMPLETED` → DB SUCCESS / robot IDLE

**T3 — 로봇 IDLE 상태로 PUBLISHED 레시피 실행** (또는 MAINTENANCE + DRAFT):
```bash
# 먼저 로봇 상태를 IDLE로 설정하고 레시피를 PUBLISHED 상태로 준비
curl -X POST http://localhost:8080/api/v1/jobs/<jobId>/execute \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: test-exec-001" \
  -d '{"robotId": <robotId>, "repeatCount": 1}'
```

응답에서 `executionId` 복사:
```json
{"data": {"executionId": 123456789, "status": "RUNNING", ...}}
```

**T2 — cmd/run_program 수신 확인**:
```
omnikit/2019350996/cmd/run_program {"messageId":"...","correlationId":"123456789","payload":{"jobId":...,"source":{...},"target":{...},...}}
```
`correlationId` = `executionId` 값 확인.

**T4 — JOB_STARTED 발행** (correlationId에 executionId 사용):
```bash
mosquitto_pub -h localhost -p 1883 \
  -t "omnikit/2019350996/evt/event" \
  -m '{"correlationId":"123456789","payload":{"eventType":"JOB_STARTED","jobId":401}}'
```

**T4 — JOB_COMPLETED 발행**:
```bash
mosquitto_pub -h localhost -p 1883 \
  -t "omnikit/2019350996/evt/event" \
  -m '{"correlationId":"123456789","payload":{"eventType":"JOB_COMPLETED","result":"SUCCESS","stepsExecuted":2}}'
```

**DB 확인**:
```sql
SELECT title, status, created_at FROM recipe_log
WHERE robot_recipe_id = 123456789
ORDER BY created_at;
-- 기대값: RUNNING → STARTED → SUCCESS

SELECT operation_status FROM robot_status WHERE robot_id = <robotId>;
-- 기대값: IDLE
```

---

### 시나리오 2 — STALE 타임아웃 (30초 무응답)

**목표**: evt 미도착 시 30~40초 후 STALE 처리 + alert 생성 확인

**T3 — JOB 실행** (T4에서 evt 발행 안 함):
```bash
curl -X POST http://localhost:8080/api/v1/jobs/<jobId>/execute \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: test-stale-001" \
  -d '{"robotId": <robotId>, "repeatCount": 1}'
```

**30~40초 대기 후 DB 확인**:
```sql
SELECT title, status FROM recipe_log
WHERE robot_recipe_id = <executionId>
ORDER BY created_at;
-- 기대값: RUNNING → STALE

SELECT operation_status FROM robot_status WHERE robot_id = <robotId>;
-- 기대값: ERROR

SELECT alert_type, severity, title FROM alert ORDER BY created_at DESC LIMIT 1;
-- 기대값: EXECUTION_STALE / WARN / 'JOB 실행 응답 없음'
```

---

### 시나리오 3 — JOB 실패

**목표**: 로봇이 실패 evt 반환 시 FAILED 처리 확인

**T3 — JOB 실행**:
```bash
curl -X POST http://localhost:8080/api/v1/jobs/<jobId>/execute \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: test-fail-001" \
  -d '{"robotId": <robotId>, "repeatCount": 1}'
```

**T4 — JOB_FAILED 발행**:
```bash
mosquitto_pub -h localhost -p 1883 \
  -t "omnikit/2019350996/evt/event" \
  -m '{"correlationId":"<executionId>","payload":{"eventType":"JOB_FAILED","result":"FAILURE","errorCode":"RB-400","message":"step execution failed at target approach"}}'
```

**DB 확인**:
```sql
SELECT title, status, content FROM recipe_log
WHERE robot_recipe_id = <executionId>
ORDER BY created_at;
-- 기대값: RUNNING → FAILED (content에 RB-400 포함)

SELECT operation_status FROM robot_status WHERE robot_id = <robotId>;
-- 기대값: ERROR
```

---

## L3 — EC2 + 실제 로봇 테스트

### 브로커 위치 결정

전체 흐름:
```
로봇 어댑터 → MQTT 브로커 → 백엔드(EC2)
```

| 브로커 위치 | MQTT_BROKER_URL | 추가 작업 |
|------------|----------------|---------|
| EC2에 설치 | `tcp://localhost:1883` (백엔드 기준) | EC2 보안그룹 1883 포트 오픈 (로봇 → EC2) |
| 로봇 네트워크 내 별도 서버 | `tcp://<브로커_서버_IP>:1883` | EC2에서 해당 IP:1883 아웃바운드 허용 |
| 동일 로컬 네트워크 공유 | `tcp://<공유_IP>:1883` | 네트워크 라우팅 확인 |

### EC2 환경변수 설정

`docker-compose.yml` 또는 `.env` 파일에 설정:
```bash
MQTT_BROKER_URL=tcp://<브로커_IP>:1883
MQTT_CLIENT_ID=omnikit-backend-prod
MQTT_USERNAME=        # 인증 필요 시
MQTT_PASSWORD=        # 인증 필요 시
```

`application.yml`이 이미 env 주입 방식으로 작성되어 있으므로 환경변수만 설정하면 된다:
```yaml
mqtt:
  broker-url: ${MQTT_BROKER_URL:tcp://localhost:1883}
  client-id:  ${MQTT_CLIENT_ID:omnikit-backend-dev}
```

### 확인 순서

```
1. 백엔드 배포 후 로그 확인
   → [INFO] MQTT inbound adapter started — subscribed to evt/+ and system/heartbeat

2. 로봇 어댑터 기동 → heartbeat 수신 확인
   → [DEBUG] heartbeat — robotId=2019350996 uptime=...s

3. DB에서 로봇 mqtt_topic 설정 확인
   SELECT robot_id, serial_number, mqtt_topic FROM robot WHERE deleted_at IS NULL;

4. 실제 JOB 실행 (PICK/PLACE Waypoint 설정된 레시피)
   POST /api/v1/jobs/{id}/execute

5. 로봇이 cmd/run_program 수신 후 동작 시작

6. 동작 완료 후 DB 확인
   recipe_log: RUNNING → STARTED → SUCCESS
   robot_status: operation_status = 'IDLE'
```

### 주의 사항

- 실제 로봇 동작 전 **주변 안전 확인** (동작 반경 내 장애물 제거)
- 첫 테스트는 `repeatCount: 1` + 낮은 speed(`0.1`)로 시작
- 이상 동작 시 E-STOP 버튼 또는 `POST /api/v1/robots/{id}/stop` 즉시 호출
- `mqtt_topic`이 로봇 어댑터 설정과 **정확히 일치**해야 함 (대소문자 구분)

---

## 자주 발생하는 문제

| 증상 | 원인 | 해결 |
|------|------|------|
| `cmd/run_program` T2에서 안 보임 | 로봇이 SIM 로봇 (`SIM-` prefix) | `serial_number` 변경 |
| `cmd/run_program` payload에 `source: null` | 스텝에 waypointId 미연결 | `step.waypoint_id` UPDATE |
| `[WARN] MQTT not connected — discarding cmd` | 브로커 미연결 | Mosquitto Docker 확인 |
| evt 발행해도 DB 변화 없음 | `mqtt_topic`이 DB 로봇과 불일치 | `robot.mqtt_topic` vs 토픽 경로 확인 |
| STALE이 30초 아닌 40초에 감지 | `MqttEvtStaleChecker` 폴링 주기 10초 | 정상 동작 (최대 지연 40초) |
