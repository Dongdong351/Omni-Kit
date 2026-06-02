# Postman MQTT 테스트 가이드 (EC2 통합 broker)

mosquitto CLI 대신 **Postman MQTT 클라이언트**로 EC2 통합 broker 도달·인증·수신을
검증하는 가이드. mosquitto CLI 기반 전체 시나리오(L1/L2/L3)와 SQL 셋업은
[`mqtt_test_guide.md`](mqtt_test_guide.md), 토픽/페이로드 SSOT는
[`topic_reference.md`](topic_reference.md) 참조.

> 최종 갱신: 2026-05-16

---

## 검증 범위 (먼저 읽을 것)

Postman MQTT로 증명되는 것과 안 되는 것을 분리해야 한다.

| Leg | 내용 | Postman 자기완결? |
|---|---|---|
| **Leg 0** | broker 도달 + 인증 + pub/sub 왕복 | ✅ Postman 안에서 완결 |
| **Leg 1** | broker → backend 수신 (backend inbound 파이프라인) | ❌ 발행은 Postman, **확인은 EC2 `docker logs`** |
| **Leg 2** | 실로봇 PC wss 접속 + 실제 모션 (S1~S9) | ❌ Postman 불가 — 로봇팀 합동 |

핵심: Leg 0은 혼자 끝낼 수 있다. Leg 1은 "Postman 발행 + EC2 backend 로그 관측"
두 개를 같이 봐야 완성된다 (Postman만으론 절반).

---

## 0. 전제

- **Postman 데스크톱 앱** 필요 — MQTT는 웹 버전 불가
- broker 비밀번호 `<pw>` 확보 (`omnikit` 계정)
- 경로 결정:
  - TCP: `mqtt://k14s303.p.ssafy.io:1883`
  - wss(nginx 경유, 로봇 실제 경로): `wss://k14s303.p.ssafy.io/mqtt`
- **토픽 base 규칙(2026-05): `omnikit/{robot.serial_number}`** — 더 이상 고정 `2019350996` 아님.
  실로봇 등록(`POST /admin/robots`) 시 backend 가 시리얼에서 강제 파생, 응답
  `mqttTopic` 에 그대로 노출. 시리얼은 토픽-safe(`[A-Za-z0-9_-]`)여야 등록됨.
  아래 예시의 `2019350996` 은 **등록한 로봇의 실제 시리얼로 치환**해 읽을 것.

---

## 1. MQTT 요청 생성

1. Postman 좌상단 **New → MQTT Request**
2. URL 입력 (위 경로 중 택1)
3. 연결 설정 패널:
   - **Client ID**: `postman-test-1` — 반드시 고유값. backend(`omnikit-backend-inbound`/`-outbound`)·로봇과 겹치면 상대가 강제 disconnect 됨
   - **Username**: `omnikit`
   - **Password**: `<pw>`
   - Clean Session: on, Keep Alive: 60
4. **Connect** → 상태 Connected 확인

> Connect 자체 실패 = 인프라 문제. 체크포인트:
> - 포트 미개방 (TCP면 EC2 보안그룹 1883, wss면 nginx `/mqtt` 미배포)
> - broker `allow_anonymous false` 인데 계정/비번 불일치
> - **spring.env ↔ mqtt.env 계정 정합 함정** (backend도 같은 계정이어야 함 — `mqtt_test_guide.md` L3 참조)
> 여기서 막히면 backend는 볼 것도 없음.

---

## 2. Leg 0 — pub/sub 왕복 (Postman 자기완결)

1. **Subscribe** 패널: Topic `omnikit/#`, QoS 0 → Subscribe
2. **Publish** 패널: Topic `omnikit/test`, Payload `hello` → Publish
3. 메시지 창에 `omnikit/test  hello` 수신 → **broker 작동·인증·pub/sub OK** ✅

이게 통과하면 broker + 외부 도달 + 인증이 증명된 것. (wss URL로 했다면 nginx
`/mqtt` 프록시 경로까지 같이 검증됨 — 로봇 실제 경로라 의미 큼.)

---

## 3. Leg 1 — 로봇 흉내 evt 발행 + EC2 로그 확인

`omnikit/#` 구독 유지한 채 발행. **발행 후 반드시 EC2 backend 로그를 봐야 완성.**

### 3-1. 수신 증명 (가장 단순 — robot row 불필요)

Topic `omnikit/2019350996/evt/status`, Payload:

```json
{
  "messageId": "11111111-1111-7111-8111-111111111111",
  "timestamp": "2026-05-16T00:00:00.000Z",
  "correlationId": "leg1-status",
  "payload": {
    "robotStatus": "CONNECTED",
    "freeDriveActive": false,
    "motionState": "idle"
  }
}
```

EC2에서 (Postman 아님):
```
docker logs spring-<active> 2>&1 | grep -i "omnikit/2019350996"
```
- `No active robot found for mqttTopic=omnikit/2019350996` → **수신 증명 OK**
  (실로봇 row 미등록일 뿐 broker→backend 전달은 정상)
- 실로봇 row 등록 후 → `evt/status synced — omnikit/2019350996 opStatus=IDLE`

### 3-2. JOB 흐름 (실로봇 row + 실제 실행 선행 필요)

`correlationId`가 **실제 실행된 robotRecipeId(숫자)** 여야 backend가 매칭한다.
숫자 아니면 `correlationId not a robotRecipeId`로 무시. 따라서:

1. 실로봇 등록 (serial non-`SIM-`, `mqtt_topic='omnikit/2019350996'`) — `POST /api/v1/admin/robots`
2. job execute → 응답의 `executionId`(=robotRecipeId) 복사
3. 그 값을 `correlationId`에 넣어 발행:

JOB_STARTED — Topic `omnikit/2019350996/evt/event`:
```json
{
  "messageId": "22222222-2222-7222-8222-222222222222",
  "timestamp": "2026-05-16T00:00:01.000Z",
  "correlationId": "<executionId>",
  "payload": { "eventType": "JOB_STARTED" }
}
```

JOB_COMPLETED:
```json
{
  "messageId": "33333333-3333-7333-8333-333333333333",
  "timestamp": "2026-05-16T00:00:30.000Z",
  "correlationId": "<executionId>",
  "payload": { "eventType": "JOB_COMPLETED", "result": "SUCCESS", "stepsExecuted": 2 }
}
```

JOB_FAILED:
```json
{
  "messageId": "44444444-4444-7444-8444-444444444444",
  "timestamp": "2026-05-16T00:00:30.000Z",
  "correlationId": "<executionId>",
  "payload": { "eventType": "JOB_FAILED", "result": "FAILURE", "errorCode": "RB-400", "message": "step execution failed" }
}
```

DB 확인 (EC2 postgres):
```sql
SELECT title, status FROM recipe_log WHERE robot_recipe_id = <executionId> ORDER BY created_at;
-- JOB_COMPLETED: RUNNING → STARTED → SUCCESS / robot_status IDLE
-- JOB_FAILED:    RUNNING → STARTED → FAILED  / robot_status ERROR
```

전체 SUCCESS/FAILED/STALE 시나리오는 `mqtt_test_guide.md` L2 시나리오 1~3과 동일
(도구만 mosquitto → Postman). 그 backend 로직은 로컬에서 이미 검증 완료 —
EC2에서는 **수신 도달(3-1)만** 새로 확인하면 충분.

---

## 4. 함정 / 주의

| 항목 | 내용 |
|---|---|
| Client ID 충돌 | backend/로봇과 같으면 상대가 강제 disconnect. 항상 고유값 |
| wss 불안정 | Postman MQTT가 `mqtt` 서브프로토콜 wss에서 불안정할 수 있음 → TCP `mqtt://...:1883` 폴백 또는 그 경로만 mosquitto CLI |
| retained | `evt/status`/`evt/safety`는 retain=true — 구독 시 과거 retained가 먼저 옴 (정상) |
| correlationId | JOB_*는 숫자 robotRecipeId 필수. 임의 문자열이면 backend 무시 |
| Leg 1 한계 | Postman은 **발행만** 증명. "backend 수신"은 EC2 `docker logs`라 Postman 밖 |
| envelope 누락 | `messageId`/`timestamp`/`correlationId`/`payload` 4개 wrapper 필수 (`topic_reference.md` §2) |

---

## 5. 권장 순서

1. **EC2 내부 진단 먼저** (가장 빨리 #1 함정 노출):
   ```
   grep MQTT /opt/omnikit/env/spring.env /opt/omnikit/env/mqtt.env
   docker logs spring-<active> 2>&1 | grep -i mqtt   # "adapters started" vs "unreachable"
   ```
2. **Postman Leg 0** (외부 도달·인증, wss면 nginx 경로까지)
3. **Postman Leg 1 발행 + EC2 로그** (수신 도달 1회 확인)
4. 실로봇 등록 → 로봇 PC wss launch → 로봇팀 합동 S1~S9

Postman으로 끝낼 수 있는 건 1~3의 외부 절반. EC2 내부 관측과 로봇 PC leg는
EC2 SSH/로봇팀이 필요하다.
