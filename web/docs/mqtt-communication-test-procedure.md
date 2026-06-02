# MQTT 통신 테스트 절차서

> **목표**: EC2에 Mosquitto Docker 컨테이너를 띄우고, 로봇과 웹페이지 간 MQTT 통신을 단계적으로 검증한다.
> **원칙**: 이전 단계가 통과해야 다음 단계로 넘어간다. 단계를 건너뛰면 어디서 막혔는지 추적할 수 없다.

---

## 0단계: 사전 준비 — 통신 구조 그리기

본격 테스트 전에 누가 어디서 무엇을 publish/subscribe할지 정해야 한다.

```
[로봇]  ──publish──► omnikit/{robotId}/evt/+  ──► [Broker]  ──► subscribe ──► [웹페이지]
[웹]    ──publish──► omnikit/{robotId}/cmd/+  ──► [Broker]  ──► subscribe ──► [로봇]
```

종이에라도 그려두고 테스트한다. "왜 안 오지?"의 80%는 토픽 이름 오타거나 방향 착각이다.

### 체크리스트
- [ ] 토픽 네이밍 규칙 확정 (`omnikit/{robotId}/{direction}/{action}`)
- [ ] 페이로드 JSON 스키마 확정 (`messageId`, `timestamp`, `payload` 등)
- [ ] 누가 publisher이고 누가 subscriber인지 매트릭스 작성

---

## 1단계: EC2에 Mosquitto 컨테이너 띄우기

### 1-1. 보안그룹 인바운드 규칙

| 포트 | 프로토콜 | 용도 | 단계 |
|------|---------|------|------|
| 1883 | TCP | MQTT 평문 (백엔드 ↔ 브로커, 로봇 ↔ 브로커) | 테스트 1단계 |
| 8883 | TCP | MQTT over TLS | 운영 전 필수 |

> **9001(WebSocket) 포트는 불필요.** 브라우저는 브로커에 직접 연결하지 않는다.
> 브라우저 → Spring 백엔드(WebSocket/STOMP) → 브로커(TCP 1883) 구조이므로 9001은 개방 대상 아님.
>
> ⚠️ **소스 IP는 최대한 좁힐 것.** `0.0.0.0/0`으로 열면 인터넷 봇들이 즉시 발견해서 무차별 connect 시도한다. 로봇 IP, 백엔드 서버 IP, 관리자 IP만 화이트리스트.

### 1-2. Mosquitto config 파일 (`mosquitto.conf`)

```conf
listener 1883

# 테스트 1단계: 익명 허용 (반드시 인증으로 전환할 것)
allow_anonymous true

persistence true
persistence_location /mosquitto/data/
log_dest stdout
```

### 1-3. docker-compose.yml

```yaml
services:
  mosquitto:
    image: eclipse-mosquitto:2
    ports:
      - "1883:1883"
    volumes:
      - ./mosquitto.conf:/mosquitto/config/mosquitto.conf
      - ./data:/mosquitto/data
      - ./log:/mosquitto/log
    restart: unless-stopped
```

### 1-4. 실행 및 확인

```bash
docker compose up -d
docker logs mosquitto
```

### 체크리스트
- [ ] 보안그룹 1883 포트 인바운드 허용 (제한된 IP)
- [ ] `mosquitto.conf` 작성
- [ ] `docker compose up -d` 정상 부팅
- [ ] `docker logs`에 에러 없음

---

## 2단계: 로컬 PC에서 CLI 양방향 테스트 (브로커 자체 검증)

EC2 broker가 인터넷에서 접근 가능한지부터 확인. **이게 안 되면 그 위에 뭘 올려도 다 안 된다.**

### 2-1. 로컬 PC 터미널 A (구독)

```bash
mosquitto_sub -h <EC2_PUBLIC_IP> -p 1883 -t "test/#" -v
```

### 2-2. 로컬 PC 터미널 B (발행)

```bash
mosquitto_pub -h <EC2_PUBLIC_IP> -p 1883 -t "test/hello" -m "ping"
```

### 2-3. 기대 결과

터미널 A에 `test/hello ping`이 즉시 찍히면 broker 정상.

### 2-4. 안 되면 확인할 것

- 보안그룹 인바운드 다시 확인
- EC2 OS 방화벽(`ufw`, `firewalld`) 확인
- `docker ps`로 컨테이너 살아있는지, 포트 매핑 됐는지 확인
- `telnet <EC2_PUBLIC_IP> 1883`으로 TCP 연결 자체가 되는지 확인

### 체크리스트
- [ ] CLI 양방향 통신 성공
- [ ] 안 될 경우 위 4가지 원인 확인 완료

---

## 3단계: 인증 추가

1단계의 익명 허용 상태로 로봇 붙이면 안 된다. 누구나 명령을 쏠 수 있다는 뜻이다.

### 3-1. password 파일 생성

```bash
docker exec -it mosquitto sh
mosquitto_passwd -c /mosquitto/config/passwd robot
mosquitto_passwd /mosquitto/config/passwd webapp
exit
```

### 3-2. config 수정

```conf
allow_anonymous false
password_file /mosquitto/config/passwd
```

### 3-3. 재시작 및 검증

```bash
docker compose restart mosquitto
```

CLI에 `-u robot -P <password>` 붙여서 2단계 다시 테스트. 인증 없으면 거부되어야 정상.

### 체크리스트
- [ ] `robot`, `webapp` 계정 생성
- [ ] `allow_anonymous false` 적용
- [ ] 인증 없는 접속 거부 확인
- [ ] 인증 있는 접속 정상 동작 확인

---

## 4단계: 로봇 ↔ Broker 단독 테스트

로봇 쪽 MQTT 클라이언트를 EC2 broker에 붙인다. 이 단계에서 **로봇이 어떤 토픽 구조와 페이로드 포맷을 쓰는지 확정**해야 한다. 웹페이지 만들기 전에.

### 4-1. 로봇 → 웹 방향 검증

로컬 PC에서 구독자 역할:
```bash
mosquitto_sub -h <EC2> -t "omnikit/+/evt/+" -v -u webapp -P <password>
```

로봇이 살아나면 상태 메시지를 자동으로 evt 토픽에 쏠 것 → 로컬 PC 터미널에 메시지가 찍혀야 한다.

**안 찍히면:**
- 로봇의 broker 주소/포트/인증정보 확인
- 로봇 쪽 로그 확인
- 토픽 이름 오타 확인 (대소문자, 슬래시 위치)

### 4-2. 웹 → 로봇 방향 검증

로컬 PC에서 발행자 역할:
```bash
mosquitto_pub -h <EC2> -t "omnikit/ur5-01/cmd/move" -m '{"x":100}' -u webapp -P <password>
```

로봇이 명령 받았다는 로그/동작이 나와야 한다.

### 체크리스트
- [ ] 로봇 → broker → CLI 메시지 도달 확인
- [ ] CLI → broker → 로봇 명령 도달 확인
- [ ] 토픽 구조 최종 확정
- [ ] 페이로드 JSON 스키마 최종 확정

---

## 5단계: 백엔드 ↔ Broker 연결 확인

> **아키텍처 주의**: 브라우저는 브로커에 직접 연결하지 않는다.
> 브라우저는 **Spring 백엔드의 WebSocket(STOMP)** 에 붙고, 백엔드가 MQTT 브로커와 TCP 1883으로 통신한다.
>
> ```
> 브라우저 ──STOMP WebSocket──► Spring 백엔드 ──MQTT tcp://1883──► Broker ◄── 로봇
> ```
>
> 따라서 이 단계는 백엔드 서버가 브로커에 정상 연결됐는지 확인하는 단계다.

### 5-1. 백엔드 환경변수 설정

`docker-compose.yml` 또는 `.env`:

```bash
MQTT_BROKER_URL=tcp://<EC2_BROKER_IP>:1883
MQTT_CLIENT_ID=omnikit-backend-prod
MQTT_USERNAME=webapp
MQTT_PASSWORD=<password>
```

### 5-2. 백엔드 기동 후 로그 확인

```bash
docker logs -f omnikit-backend
```

연결 성공 시:
```
[INFO] MQTT adapters started — subscribed to evt/+ and system/heartbeat
```

연결 실패 시:
```
[WARN] MQTT broker unreachable (tcp://<IP>:1883) — MQTT features disabled. Retry in 30s.
```

실패하면 1883 보안그룹, 컨테이너 기동 여부, 인증정보 다시 확인.

### 5-3. 모니터링 API로 연결 상태 확인

```bash
curl -H "Authorization: Bearer <token>" http://<EC2>/api/v1/monitoring/status
```

기대 응답:
```json
{
  "mqttStatus": "UP",
  "postgresStatus": "UP",
  "redisStatus": "UP"
}
```

`mqttStatus`가 `"DOWN"`이면 백엔드-브로커 연결 미완.

### 5-4. CLI로 백엔드 구독 확인

백엔드가 `omnikit/+/evt/+` 토픽을 구독하는지 CLI에서 발행 후 백엔드 로그로 확인:

```bash
mosquitto_pub -h <EC2_BROKER_IP> -p 1883 \
  -t "omnikit/ur5_main/evt/event" \
  -m '{"correlationId":"999","payload":{"eventType":"JOB_STARTED","jobId":1}}' \
  -u webapp -P <password>
```

백엔드 로그에서 확인:
```
[INFO] evt/event — robot=omnikit/ur5_main eventType=JOB_STARTED correlationId=999
```

### 체크리스트
- [ ] 백엔드 시작 로그에 `MQTT adapters started` 확인
- [ ] `GET /monitoring/status` 응답 `mqttStatus: "UP"` 확인
- [ ] CLI publish → 백엔드 로그 수신 확인

---

## 6단계: 로봇 ↔ 웹 통합 (실제 시나리오)

여기서 처음으로 양쪽을 동시에 띄운다.

### 6-1. 기본 시나리오

- [ ] 웹에서 명령 전송 → 로봇이 받아서 실행 → 로봇이 결과 evt 전송 → 웹이 받아서 UI 업데이트

### 6-2. 장애 시나리오

- [ ] 로봇이 갑자기 죽었을 때 웹이 그 상태를 알 수 있는가? (**LWT 설정 필요**)
- [ ] 웹이 새로고침되면 마지막 상태를 즉시 볼 수 있는가? (**retained 메시지 활용**)
- [ ] 동시에 여러 웹 클라이언트가 붙어도 다 같이 evt를 받는가?
- [ ] 같은 명령 메시지가 두 번 도착했을 때 로봇이 두 번 실행하지 않는가? (**messageId 기반 dedup**)

### 6-3. 부하 시나리오

- [ ] 초당 N개 메시지를 발행해도 누락 없이 전달되는가?
- [ ] 네트워크가 잠시 끊겼다가 복구되면 자동 재연결되는가?

---

## 7단계: 관측성 — 디버깅 필수 도구

테스트 중 "메시지가 안 와요"가 가장 흔한 문제. 원인을 추적할 수단을 항시 띄워둔다.

### 7-1. MQTT Explorer

- 로컬 PC에 설치
- EC2 broker에 붙여서 트리 뷰로 모든 토픽 흐름 관찰
- 디버깅 효율 10배

### 7-2. `$SYS` 토픽 모니터링

```bash
mosquitto_sub -h <EC2> -t '$SYS/#' -v -u <admin> -P <password>
```

broker 자체 통계 (접속 클라이언트 수, 메시지 수 등) 실시간 확인.

### 7-3. Mosquitto 로그

```bash
docker logs -f mosquitto
```

connect/disconnect/subscribe 실시간 관찰.

### 체크리스트
- [ ] MQTT Explorer로 broker 연결 및 토픽 트리 확인
- [ ] `$SYS/#` 구독으로 broker 상태 모니터링
- [ ] `docker logs -f`로 broker 로그 실시간 추적

---

## 8단계: TLS 적용 (운영 직전)

평문 1883로 운영 들어가면 안 된다. Let's Encrypt로 인증서 발급받아 broker에 적용하고 8883(TLS)으로 전환한다.

> 브라우저는 브로커에 직접 연결하지 않으므로 9001/wss 리스너 불필요.
> 백엔드 서버가 TLS로 브로커에 연결하므로 로봇·백엔드 양쪽만 전환하면 된다.

### 8-1. 인증서 발급

```bash
certbot certonly --standalone -d mqtt.example.com
```

### 8-2. Mosquitto config 수정

```conf
listener 8883
cafile /mosquitto/certs/chain.pem
certfile /mosquitto/certs/cert.pem
keyfile /mosquitto/certs/privkey.pem

allow_anonymous false
password_file /mosquitto/config/passwd
```

### 8-3. 클라이언트 측 변경

- 로봇 어댑터: `tcp://` → `ssl://`, 포트 1883 → 8883
- 백엔드 환경변수: `MQTT_BROKER_URL=ssl://<IP>:8883`

### 체크리스트
- [ ] TLS 인증서 발급
- [ ] broker TLS 리스너(8883) 설정
- [ ] 로봇 측 TLS 연결 확인
- [ ] 백엔드 `MQTT_BROKER_URL` ssl:// 변경 후 `mqttStatus: "UP"` 확인
- [ ] 기존 평문 포트(1883) 외부 차단 (보안그룹 인바운드 제거)

---

## 추천 진행 순서 요약

```
1. EC2에 Mosquitto Docker 띄우기 + 보안그룹 열기 (1883만, 9001 불필요)
2. 로컬 CLI 두 개로 EC2 broker 양방향 통신 확인     ← 여기 막히면 인프라 문제
3. 인증(username/password) 추가
4. 로봇 ↔ broker 단독 (CLI로 반대편 역할)         ← 토픽/페이로드 스펙 확정
5. 백엔드 ↔ broker 연결 확인                      ← 브라우저는 브로커 직접 연결 안 함
   (startup log + GET /monitoring/status + CLI pub → backend log)
6. 로봇 ↔ 백엔드 ↔ 웹 통합, 시나리오 체크리스트 실행
7. MQTT Explorer 항시 띄워두기 (병행)
8. TLS 전환 (운영 전 필수)
```

---

## 부록 A: 자주 막히는 포인트

| 증상 | 원인 후보 |
|------|----------|
| EC2 broker에 connect 실패 | 보안그룹, OS 방화벽, 컨테이너 미동작 |
| 인증 실패 | password 파일 경로, `allow_anonymous` 미수정, 컨테이너 재시작 누락 |
| 백엔드 `mqttStatus: "DOWN"` | `MQTT_BROKER_URL` 오타, 1883 보안그룹 미개방, 브로커 미기동 |
| 백엔드 로그에 evt 수신 안 됨 | 토픽 오타, 와일드카드 위치, 로봇의 mqtt_topic DB 값 불일치 |
| 프론트 실시간 갱신 안 됨 | 백엔드 WebSocket(8080/ws) 연결 문제 (MQTT 브로커와 무관) |
| 메시지가 중복으로 옴 | QoS 1 재전송 + dedup 로직 부재 |
| 로봇 꺼졌는데 웹이 모름 | LWT 미설정 또는 백엔드 heartbeat 타임아웃 미처리 |

## 부록 B: 핵심 명령어 모음

```bash
# 구독
mosquitto_sub -h <host> -p 1883 -t "topic/#" -v -u <user> -P <pass>

# 발행
mosquitto_pub -h <host> -p 1883 -t "topic/name" -m "payload" -u <user> -P <pass>

# retained 메시지로 발행
mosquitto_pub -h <host> -t "topic/name" -m "payload" -r

# QoS 지정
mosquitto_pub -h <host> -t "topic/name" -m "payload" -q 1

# broker 상태 모니터링
mosquitto_sub -h <host> -t '$SYS/#' -v

# Docker 로그 실시간
docker logs -f mosquitto

# 컨테이너 재시작
docker compose restart mosquitto
```

---

# 합동 연동테스트 체크리스트 (L1 MQTT 계약 + L2 로봇제어 API E2E)

> 위 0~8단계는 **초기 broker 셋업 절차(이력)**. 인프라 구축·검증이 끝난 현재
> 시점의 **실제 합동 테스트 실행용**은 이 섹션을 사용한다.
> 스코프: **L1(MQTT 계약 S1~S9) + L2(로봇제어 API E2E)**. L3(로봇 무관 API 회귀)는 별도.

## 검증 완료 전제 (재확인 불필요, 이력)

- spring.env ↔ mqtt.env ↔ mosquitto passwd 해시 3자 정합 (Leg 0 실증)
- mosquitto: `listener 1883`(TCP) + `listener 9001 protocol websockets` + `allow_anonymous false` + auth
  — *0~8단계의 "9001 불필요" 기술은 outdated. wss 경로 위해 9001 사용.*
- nginx `/mqtt`(443→mqtt:9001) + `/ws/`(Spring WebSocket) — repo↔EC2 동기, 라이브 검증
- wss 전구간(외부→443→nginx→mqtt:9001→인증→pub/sub 라운드트립) 실증 PASS
- Blue/Green MQTT 게이팅: 활성 색 컨테이너만 연결 (client ID 충돌 폭풍 해소)
- 백엔드 (a) heartbeat prefix / (b) motionState `executing` / (c) `STOP_TRIGGERED` / 8085dd0 run_program SSOT — 코드 반영·배포 완료

## 0. 세션 직전 사전 준비 (~5분)

- [ ] **사전 헬스체크 1회** — 활성 컨테이너·MQTT 연결·`session taken over` 0건 확인
- [ ] **REAL 로봇 등록** — serialNumber가 `SIM-`로 시작하면 안 됨 (SIM- → 시뮬레이터 어댑터, MQTT 미발행)
- [ ] **mqttTopic 매핑 일치** — 등록 로봇 mqttTopic = 브릿지 실제 토픽 베이스(예 `omnikit/ur5_main`). 브릿지팀과 합의
- [ ] **경로 결정** — 1883(검증됨) 또는 wss(검증됨, 클라이언트 HTTP/1.1 핸드셰이크 — paho `transport=websockets` 기본 충족)
- [ ] **관찰 하네스 3종 기동**
  - 와이어: `docker exec mqtt mosquitto_sub -h localhost -u omnikit -P <pw> -t 'omnikit/#' -v`
  - 백엔드: `docker logs -f <active-spring> | grep -E 'MqttEvt|MqttPublisher|cmd/|evt/'`
  - 브릿지: 로봇 측 로그 (브릿지팀)

## L1 — MQTT 계약 (브릿지/실로봇 드라이브)

| # | 시나리오 | 기대 결과 |
|---|----------|-----------|
| S1 | evt/status 수신 | robot_status 동기화, motionState `executing`→**RUNNING** (b 검증) |
| heartbeat | 브릿지 1Hz | 백엔드 `omnikit/system/heartbeat` 수신 (a 검증 — prefix) |
| S2 | cmd/recover → RECOVER_DONE | evt 수신·복구 |
| S3/S4 | cmd/move dryRun + 실이동 | 페이로드 SSOT 정합 (sniffer raw 확인) |
| S5 | cmd/freedrive | evt/freedrive synced, UI 반영 |
| S6 | cmd/gripper close/open | evt 반영 |
| S7 | cmd/stop → **STOP_TRIGGERED** | operationStatus IDLE + WS broadcast (c 검증) |
| S8 | cmd/run_program → JOB_STARTED/COMPLETED | run_program 페이로드 = topic_reference SSOT (8085dd0), recipe_log 적재 |
| S9 | idempotency dedup | 동일 Idempotency-Key 재요청 시 캐시 응답, 중복 publish 0 |
| estop | 펜던트 → evt/safety | ROBOT_EMERGENCY_STOP(7) ↔ NORMAL(1) |

## L2 — 로봇제어 API E2E (웹UI 드라이브 = 프로덕션 경로)

플로우: 등록 → 점검모드 진입 → 조작 → 해제 (REAL 로봇 MAINTENANCE 게이트 필수)

- [ ] 로봇 등록(REAL, mqttTopic 매핑) → `GET /robots` 반영
- [ ] `POST /robots/{id}/maintenance/enter` → MAINTENANCE, UI 즉시 반영 (연타해도 409 1회만 — in-flight 가드)
- [ ] `GET /robots/{id}/free-drive` → 500 없음 (실 Long ID 호출), seed ID 버그 회귀 확인
- [ ] free-drive enable/disable → cmd/freedrive publish(sniffer) → evt 반영 → UI 토글
- [ ] sendRobotCommand(JOG/HOME) → cmd/* publish 페이로드 확인
- [ ] 작업 실행(recipe assign + run) → cmd/run_program → JOB_STARTED → executions/UI 진행
- [ ] `POST /robots/{id}/stop` → cmd/stop → STOP_TRIGGERED → UI IDLE 즉시 반영
- [ ] status WebSocket `/ws/robots/{id}/status` → 실시간 푸시 (nginx /ws/ 검증)
- [ ] `maintenance/exit` → IDLE, UI 즉시 반영
- [ ] `GET /executions` + 상세 → JOB_* → recipe_log 정확 적재

## 합격 판정 핵심 (이번 수정분 직접 검증)

- (a) heartbeat: 백엔드 `omnikit/system/heartbeat` 구독·수신
- (b) evt motionState `executing` → operationStatus **RUNNING** (running_program 아님)
- (c) cmd/stop 결과 eventType = **`STOP_TRIGGERED`** → IDLE + WS broadcast
- 8085dd0: cmd/run_program 페이로드 ↔ topic_reference SSOT 1:1
- Blue/Green: 테스트 중 active 컨테이너만 MQTT 연결, `session taken over` 0건 유지

## 실패 시 진단 순서

1. sniffer에 cmd/* 없음 → 백엔드 미발행 (SIM- 등록? mqttTopic 불일치? 활성 컨테이너 MQTT 끊김?)
2. cmd/* 보이는데 로봇 무반응 → 브릿지 측 (페이로드 스키마 / S8 gripper_timeout 오픈아이템)
3. evt 오는데 UI 미반영 → 백엔드 파싱(b/c) 또는 WS(/ws/ 경로)
4. UI 조작이 API 500/409 → API 레이어 (free-drive 500·ROBOT_014 409 패턴)

## 참고 문서

- `docs/mqtt_bridge/topic_reference.md` — 토픽/페이로드 SSOT
- `docs/mqtt_bridge/validation_scenarios.md` — S1~S9 원 시나리오 정의
- `docs/mqtt_bridge/backend_handoff.md` — 브릿지팀 인계 (B안 rename 사유 등)
