# [web-backend] PPT 삽입용 정보

> **프로젝트**: omni-kit — AI Agent 기반 지능형 협동 로봇·온로봇 그리퍼 제어 플랫폼
> **파트 범위**: Spring Boot 기반 API 서버(`web/backend/`), MQTT bridge, WebSocket broadcast, 인증·세션·도메인 서비스 전반

---

## 1. 한 줄 요약

웹 프런트와 로봇 ROS2 스택 사이의 **단일 게이트웨이**.
사용자 인증·권한·세션을 책임지고, REST 호출을 MQTT 명령으로 변환해 로봇으로 보내며, 로봇 상태 이벤트를 다시 WebSocket으로 프런트에 실시간 브로드캐스트하는 **명령·이벤트 허브**.

---

## 2. 기술 스택

| 영역 | 채택 기술 | 비고 |
|---|---|---|
| 런타임 | Java 21 (toolchain) | record·pattern matching 적극 활용 |
| 프레임워크 | Spring Boot 3.5.14 | starter-web·data-jpa·data-redis·websocket·integration |
| DB | PostgreSQL 16 + **pgvector** | 임베딩 768차원 HNSW 인덱스 준비(3차 MVP) |
| 캐시·세션 | Redis 7 + Lettuce | JWT blacklist, idempotency sliding window |
| 메시지 브로커 | Eclipse Paho MQTT v3 + Spring Integration MQTT | ROS2 ↔ Backend bridge |
| 실시간 | Spring WebSocket (TextWebSocketHandler) | STOMP 미사용, 자체 envelope |
| 인증 | JWT(jjwt 0.12) + WebAuthn(Yubico 2.8) + TOTP(samstevens 1.7) | access 15분 / refresh 30일 sliding |
| ORM | Spring Data JPA + Hibernate (`ddl-auto: validate`) | SQL 단일 출처는 `schema_postgres.sql/01-schema.sql` |
| 테스트 | JUnit 5 + Testcontainers (Postgres·Redis) | IT suite로 실제 DB 기반 검증 |

---

## 3. 도메인 모듈 (`com.omnikit`)

| 패키지 | 책임 |
|---|---|
| `auth` | 회원·세션·MFA·WebAuthn·세션 garde |
| `mfa` | TOTP factor 등록·검증, challenge TTL 5분 |
| `site` | 사업장·그룹·멤버 위임, site_code BCrypt 해시 |
| `device` | 클라이언트 장치 화이트리스트·heartbeat·잠금 해제 |
| `robot` | 로봇 마스터/할당, 명령 발행(`RobotCommandService`), 일괄 명령·정지, 실 로봇 jog(`RealRobotJogService`), Free Drive auto-disable worker |
| `gripper` | 그리퍼 마스터·할당·상태 |
| `recipe` | 작업 레시피(`Recipe`), waypoint, 실행 이력(`RecipeLog`) |
| `alert` | 시스템 알림·공지(ALERT-001~004) + idempotency |
| `dashboard` · `monitoring` | 운영 지표·실시간 모니터링 |
| `mqtt` | broker 연결, evt/* 라우팅, cmd/* 발행, dedup LRU |
| `websocket` | 4개 핸들러(`RobotStatusWsHandler`, `ExecutionProgressWsHandler`, `AlertWsHandler`, `LlmConversationWsHandler`) + `SessionKicker` 단일 세션 강제만료 |
| `simulator` | SIMULATED 어댑터 — 실 로봇 미연결 시 명령을 받아 가짜 joint motion 생성 |
| `common` | 공통 유틸 — JWT, IdGenerator, advisory lock, idempotency, rate limit, audit log |
| `config` | MQTT·WebSocket·WebMvc·PasswordEncoder 빈 구성 |

---

## 4. 핵심 흐름

### 4.1 ROBOT-004 명령 발행 (`POST /robots/{robotId}/commands`)

```
[Frontend] ─REST─▶ RobotController
                       │
                       ▼
                RobotCommandService
                       │ 1. IdempotencyService (Redis 키 캐시)
                       │ 2. scope 검증 (admin=사이트 / manager=group / operator=본인)
                       │ 3. robot_status 1:1 lookup (없으면 disconnected/idle 기본값)
                       │ 4. Free Drive ON이면 reject (정책 P-ROB-06)
                       │ 5. commandType + model max 기반 sanity check
                       │ 6. AdvisoryLockHelper.runWithRobotLock(robotId)  ← PG advisory lock
                       │ 7-A. SIMULATED → robot_status UPDATE + SimRobotJointMotion
                       │ 7-B. REAL      → MqttPublisher.publish(cmd/* envelope)
                       │ 8. UserLogService audit (log_type=ROBOT)
                       ▼
                  ApiResponse
```

### 4.2 MQTT evt/* 흐름 (`MqttEvtService`)

| 토픽 | DB | WS broadcast |
|---|---|---|
| `evt/status` (10 Hz) | `robot_status` 컬럼 UPDATE만 | X (과부하 방지) |
| `evt/freedrive` | `robot_status.freedrive_active` UPDATE | O (저빈도) |
| `evt/event` (JOB_STARTED / COMPLETED / FAILED) | `recipe_log` INSERT + status UPDATE | O |
| `evt/safety` | 로그만 | — |
| `evt/conversation` (LLM 메시지) | — | O (`LlmConversationEvent`) |
| `system/heartbeat` | 인메모리 lastSeen 추적 | — |

**dedup**: 종료 이벤트(JOB_/STEP_COMPLETED·FAILED)는 QoS1 at-least-once 재전송에 대비해 messageId LRU로 1회만 처리.

### 4.3 WebSocket 4채널

- `RobotStatusWsHandler` — robot.status.updated (TCP·관절·연결 상태)
- `ExecutionProgressWsHandler` — execution.progress.updated (step 단위)
- `AlertWsHandler` — alert.created (시스템/공지)
- `LlmConversationWsHandler` — LLM 대화 메시지(사용자·로봇 발화)

모두 `JwtHandshakeInterceptor`로 첫 핸드셰이크에서 access token 검증. `SessionKicker`가 동일 계정 신규 연결 시 기존 세션에 4401(SUPERSEDED) 전송 후 강제만료 — 단일 세션 정책 정합.

---

## 5. 보안·정책

### 5.1 인증 다층 구조

| 레이어 | 메커니즘 |
|---|---|
| 비밀번호 | BCrypt strength 12 (정책 user-2-d) |
| 1차 로그인 | siteCode + employeeNumber + password |
| 2차 인증 | TOTP (Google Authenticator) — 등록·검증 |
| WebAuthn | Yubico FIDO2 패스키 (RP origin·ID config) |
| 세션 | access 15분 / refresh 30일 sliding |
| 잠금 | 단기 5분 5회 + 장기 24h 30회 (정책 §7-6-①) |

### 5.2 권한·접근 통제

- `AuthSessionGuard` — 모든 요청에 access token + device 화이트리스트 + 사이트 스코프 검증.
- `AuthSessionService` — Redis 기반 세션 invalidate, takeover.
- `IdempotencyService` — 위험 명령(Free Drive enable, ROBOT_COMMAND, AGENT_ACCEPT 등) 중복 제어.
- `AdvisoryLockHelper` — PostgreSQL advisory lock으로 robotId 단위 직렬화 → 동시 명령 충돌 차단.
- `RateLimit` — ALERT 공지 분당 10건 등 도메인별 정책.

---

## 6. 데이터 모델 (핵심)

- 단일 출처: `web/docs/spec/schema_postgres.sql/01-schema.sql`
- 주요 테이블:
  - `user`, `site`, `group_`, `user_log`, `mfa_factor`, `webauthn_credential`
  - `robot`, `robot_model`, `robot_status`, `robot_recipe`, `recipe`, `recipe_log`, `waypoint`
  - `gripper`, `gripper_model`, `tool_configuration`, `external_device`, `io_signal_mapping`
  - `alert`, `announcement`, `client_device`
  - `agent_conversations`, `agent_messages`, `agent_suggestions`, `embeddings`(pgvector) — 3차 MVP 준비
- 모든 도메인 INDEX: `web/docs/work/{auth,robots,jobs,executions,alerts,...}/INDEX.md`

---

## 7. 외부 연동 단면

| 대상 | 프로토콜 | 포트·경로 |
|---|---|---|
| ROS2 web_bridge | MQTT (paho v3) | `tcp://mosquitto:1883` 또는 `wss://.../mqtt` |
| AI Agent (FastAPI) | HTTP | `http://ai-agent:8001` (Gemini RAG, 3차 MVP) |
| Frontend WebSocket | ws/wss | `/ws/robot-status`, `/ws/execution-progress`, `/ws/alerts`, `/ws/llm-conversation` |
| 운영 모니터 | actuator | `/actuator/health`, `/actuator/info` |

---

## 8. 시연·발표에서 보여줄 포인트

1. **단일 게이트웨이** — 모든 사용자 요청은 백엔드를 통과해 권한·idempotency·advisory lock을 거친 뒤에만 로봇에 도달.
2. **SIMULATED ↔ REAL 동일 코드** — 로봇 미연결 환경에서도 `SimRobotJointMotion`이 같은 흐름으로 joint motion을 시뮬레이션 → 데모 안정성.
3. **MQTT evt/* 수신 + WebSocket broadcast** — 10 Hz 스트림은 DB만, 저빈도 이벤트는 즉시 프런트로 push.
4. **단일 세션 정책** — 동일 계정 동시 로그인 차단(4401 SUPERSEDED).
5. **3차원 인증** — Password + TOTP + WebAuthn 모두 백엔드에서 통합 관리.

---

## 9. 향후 개선 후보

- AI Agent FastAPI 서비스와 RAG 통합(`agentSuggestions` 라이프사이클 PENDING→ACCEPTED).
- MQTT 메시지 dedup LRU를 Redis로 이전해 멀티 인스턴스 정합.
- 실 로봇 jog 흐름의 PG advisory lock TTL/Heartbeat 보강.
