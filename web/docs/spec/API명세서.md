# 웹 API 명세 — 수정본 (omni-kit.sql 정합)

> **목적**: `omni-kit.sql` (22테이블) 기준 1차 MVP 작동 가능한 API 정리본. 원본 `API명세서.md`는 HEAD에 보존(아카이브).
> **정합화 과정 (2026-05-09 ~ 2026-05-11) 폐기 사유별 분류**:
> - **정책 결정 폐기**: SITE-001/002/003/013~017 (단일 사이트·DB seed 부트스트랩), CLIENT-001/002 (AUTH-020 단일화·heartbeat 폐지), NOTIF-001~007 + DELIVERY-001~003 (외부 알림 채널 1차 미지원, 정책 AL-1), Worker Tasks (기획 단계 폐기)
> - **하드웨어 차단으로 대체**: SEC-001~010 (소프트 IP 차단·감사·denylist 조회 UI 불필요)
> - **현 단순 step 좌표 모델로 충분**: WAYPOINT-001~005, FRAME-001~004, TRANSFORM-001~004 (재사용 좌표 도구 미사용)
> - **작업 에디터 단순화**: VERSION/MODULE/FUNCTION/TEMPLATE (작업 에디터 내부 구조 별도 테이블 미분리), FLOW-001/002 (드래그앤드롭 순서 변경은 JOB-004 저장 시 `copy_from` 자동 처리, 정책 3-c), OPERATOR-001~003 (1차 단순 시나리오 동적 입력 폼 불필요)
> - **2차 MVP 후보 (포장 시나리오)**: GRID-001~004 (행/열/층 박스 패턴 도구) — SQL `job_grid` + 4 API 함께 도입 예정
> - **별도 진행 중**: STT, Agent, Robot/Gripper, ERD 동기화는 다른 팀원 작업

> **자동 치환** (SQL 정합 기준): `clientDevices`→`device`, `robotCurrentStatus`→`robot_status`, `alertRecipients`→`alert_receiver`, `userSessions`→`login_session`, `jobSteps`→`recipe_step`, `alerts.type`→`alert.alert_type`, `acknowledgedAt`→`readAt`, `acknowledged`→`isRead`, `alert.user_id`→`alert.sender_id`.

> **인프라 정책 ①~⑤** (방법 A — DB 변경 없음): 잠금은 `device.failed_attempt_count`+`first_failed_attempt_at`, heartbeat는 `login_session.last_seen_at`, `install_id` 글로벌 UNIQUE, 감사 로그는 `user_log.log_type='AUDIT'` 통합 (정책 9-a), fingerprintHash 모두 제거.

> **잔여 1차 MVP 도메인**:
> - Auth (12) — 회원가입·로그인·세션·프로필·WebAuthn
> - Site admin (12) — 사이트·그룹·멤버 관리
> - Dashboard (1)
> - Robots + Models (22) — 로봇·그리퍼·실시간 제어·Free Drive·시뮬레이션 (Robot 도메인 진행 중)
> - Client Devices (7) — WebAuthn 화이트리스트
> - Recipes/Jobs (9) — `recipe` + `recipe_step` + `step` + `robot_recipe`
> - Executions (2) — `robot_recipe` 실행 이력
> - Alerts (4) — `alert` + `alert_receiver` polymorphic
> - Monitoring (1) + WebSocket (3 events)
> - MFA (6, 2차 MVP)

Base URL: `/api/v1`

## 0. 도메인별 작업량 + 예상 소모 시간 (AI 에이전트 협업 기준)

> 작업량은 엔드포인트 수 / MVP 단계로 표시. 시간은 **백엔드 1인 + AI 에이전트 페어 작업** 기준 추정 — DTO·서비스·컨트롤러·검증·통합 스모크 테스트 포함, 통합 테스트 슈트·운영 강화(rate limit·denylist 등) 별도. 사용자 단독 작업은 1.5~2배 가산.

| 섹션 | 도메인 | 전체 EP | 1차 | 2차 | 3차 | 1차 예상 시간 | 2차 추가 | 3차 추가 | 상태 |
| --- | --- | ---: | ---: | ---: | ---: | --- | --- | --- | --- |
| §2 | Auth | 18 | 12 | 6 (MFA) | — | **18~25h** | +8~12h | — | ✅ 18/18 완료 |
| §2.2 | Site admin (사업장·그룹·위임) | 12 | 12 | — | — | **16~20h** | — | — | ✅ 완료 |
| §3 | Dashboard | 1 | 1 | — | — | 2~4h | — | — | ⏸ |
| §4 | Robots (제어/모델/Tool/IO/장비/안전/프리셋) | 63 | 59 | 4 (batch·sim·FD enable) | — | **60~90h** | +10~15h | — | ⏸ |
| §5 | Client Devices (Tauri/모바일) | 10 | 4 | 6 (BAN/policies) | — | **8~12h** | +8~12h | — | ✅ 1차 + deviceType 검증 완료 |
| §6 | STT | 1 | 1 | — | — | 4~6h | — | — | ⏸ |
| §7 | Agent (Gemini, RAG) | 11 | — | — | 11 | — | — | +30~45h | — |
| §8 | Jobs (Recipe) | 9 | 9 | — | — | **15~25h** | — | — | ⏸ |
| §9 | Executions | 2 | 2 | — | — | 5~8h | — | — | ⏸ |
| §10 | Alerts | 4 | 4 (ALERT-001~004) | — | — | 6~10h | — | — | ✅ 완료 (정책 AL-1: NOTIF-001~007 + DELIVERY-001~003 폐기, 외부 채널은 2차 MVP 확장 후보) |
| §11 | Monitoring | 1 | 1 | — | — | 2~3h | — | — | ⏸ |
| §12 | WebSocket (3 이벤트) | 3 | 3 | — | — | **12~16h** | — | — | ⏸ |
| ~~§13~~ | ~~MQTT (9 토픽 + envelope)~~ | 9 | — | — | — | ⏸ **1차 MVP 보류** (로봇 팀 협의 후 도입) | — | — | — |
| (대체) | **SIMULATED 어댑터** (1차 MVP) | — | — | — | — | **8~12h** — 백엔드 내부 시뮬레이터가 robot_status 직접 갱신 + WS broadcast | +15~20h (MQTT 도입 시) | — | ❌ |
| **합계** | — | **166** | **115** | **33** | **18** | **~163~239h** | **+61~94h** | **+45~70h** | — |

### 단계별 합계 (AI 페어 작업 기준)

| 단계 | 엔드포인트 (누적) | 예상 시간 (누적) |
| --- | ---: | --- |
| **1차 MVP** | **115** | **~163~239h** |
| 1차 + 2차 | 148 | ~224~333h |
| **전체 (1차+2차+3차)** | **166** | **~269~403h** |

**누적 진행** (2026-05-01): Auth 핵심 일부, Site(사업장·그룹·위임), Client+화이트리스트, 인프라 일부 완료. 잔여 1차 MVP는 로봇·작업·실시간·알림·통합 E2E 중심.

**리스크 가산 항목** (위 표에 포함되지 않음):
- 통합 테스트 슈트(Testcontainers Postgres+pgvector) 작성: +20~30h
- 운영 보안(rate limit·jti denylist·CSRF 인터셉터·감사 로그 보강): +15~20h
- IK/FK 변환 라이브러리 통합 (KDL/Pinocchio 또는 자체 DH 파라미터): +15~25h
- Blue/Green 배포 + Jenkins 파이프라인: +10~15h

---

## 1. 공통

### 인증
- 인증 방식: JWT Access Token + Refresh Token Rotation
- Access Token은 **15분(900초) 만료**의 JWT로 발급한다. 응답의 `accessTokenExpiresIn` 값은 초 단위로 `900`이다.
- Refresh Token은 서버에 해시로 저장하고 `HttpOnly`, `Secure`, `SameSite` 쿠키로 전달한다.
- 포장 현장의 장시간 작업을 위해 Refresh Token은 장기 유효 기간과 sliding expiration을 적용한다.
- 요청 사용자는 클라이언트 요청값이 아니라 서버가 검증한 Access Token의 subject로 식별한다.
- 관리자는 특정 사용자/작업대 세션의 Refresh Token을 강제 만료할 수 있다.
- 모든 보호 API는 백엔드에서 `IP 접근 규칙 검사 -> JWT/세션 검증 -> 계정 상태 검사 -> 역할 권한 검사 -> Controller 실행` 순서로 처리한다.
- 프론트엔드 화면 제어는 편의 기능이며, 실제 권한 판단은 반드시 백엔드 Filter/Security Layer에서 수행한다.
- 하드웨어 락/화이트리스트는 **WebAuthn**(브라우저 표준)으로 구현한다 — TPM/Secure Enclave에 봉인된 비밀키로 device-bound 인증. Tauri 데스크톱 앱·네이티브 모바일 앱 모두 폐기, 단일 React 앱이 모든 디바이스를 처리한다.
- 1차 MVP 권한 모델: 사업장 단위 `admin` / `manager` / `operator` 세 역할만 운영. 기존 플랫폼/장비/사이트별 세분화 역할은 폐기되었다(자세한 내용은 §1 역할/권한 스코프 참고).
- 사업장 내부 API는 `siteId` 스코프를 기준으로 접근을 제한하고, `user.authority` (`admin` / `manager` / `operator`)로 권한을 판단한다 (1차 MVP). `user.site_id`가 NOT NULL 단일 사이트 모델.
- 로그인, 회원가입은 단일 도메인 브라우저 접속 시 모든 viewport에서 허용한다. 회원가입 시 `siteCode`로 사이트가 자동 매핑되므로 사이트 미소속 사용자는 존재하지 않는다(`user.site_id NOT NULL`). 로그인 이후 **현재 장치의 WebAuthn 등록·승인이 미완료**인 사용자(`device.status='PENDING'` 또는 등록 자체가 없는 상태)는 `/pending-approval`(WS-022)로 이동하여 해당 사업장 admin의 하드웨어 화이트리스트 승인을 대기한다.
- Refresh Token 쿠키를 사용하는 POST/PATCH/PUT/DELETE 요청은 CSRF Token 검증을 적용한다.
- CORS는 운영 도메인 + 개발용 localhost만 허용하고 wildcard origin은 사용하지 않는다 (Tauri custom protocol 정책 폐기 — 시나리오 B 확장).
- 로그인, 로봇 제어, 작업 실행 API에는 IP/계정/세션 기준 rate limit을 적용한다.
- 세션 강제 만료, 보안 사고 대응처럼 즉시 차단이 필요한 경우 Access Token의 `jti`를 denylist에 등록한다.
- 비밀번호는 평문으로 저장·전송하지 않으며, **BCrypt(strength 12)** 로 해싱하여 `user.password_hash` 컬럼에 저장한다. 로그인 시 입력값을 동일 알고리즘으로 검증한다.
- **사이트–장치 화이트리스트 (정책 D8 site-bound device 모델)**: 위험 API(작업 진행, 로봇 제어, 작업 실행, STT 명령 등)는 JWT 클레임 `webauthnCredentialId`로 device를 식별하고 4단계 검증한다 — (1) credentialId로 `device` 행 lookup, (2) `device.site_id == JWT.siteId` (사이트 일치, 소유자 확인 X), (3) `device.status='APPROVED'` (PENDING/REVOKED/BLOCKED 거부), (4) 경로별 허용 `device_type`(MOBILE/PC/TABLET). 실패 시 `CLIENT_005` 또는 `CLIENT_006`. 한 번 admin 승인된 device는 같은 사이트의 모든 ACTIVE 사용자가 사번+비밀번호로 로그인 가능 (kiosk 모델).
  - **`device.registered_by` 의미**: 최초 등록자의 `user.user_id` 저장 (감사·추적용). AUTH-020에서 `JWT.sub` 자동 채움 (정책 D3-a, 클라이언트 입력 X). **4단계 검증에는 사용 X** — site_id로만 검증 (정책 D8). registered_by는 "누가 등록했는지" 사후 확인용일 뿐 권한 게이트 아님.
- **사업장 경계 정합성**: DB는 `robot`, `recipe`, `alert`의 사용자/그룹/로봇 참조를 `site_id`로 일관 제한한다. 서비스 계층은 여기에 더해 `user.status='ACTIVE'`, `manager`의 `user_group` 매핑 범위, 직접 할당 로봇 실행 정책을 검증한다.
- **장치 설치 ID 유일성**: `device.install_id`는 **글로벌 UNIQUE**다 (omni-kit.sql `UNIQUE (install_id)`). 같은 브라우저 설치본은 전 시스템에서 단 하나의 디바이스 행으로만 등록되며, 다른 사업장에서 동일 install_id를 재사용하면 `AUTH_025`로 거부된다 (정책 D8 — device는 site 단위 귀속이라 사용자 식별과 무관).
- **장치 폼팩터 분리**: `device.device_type` (`MOBILE` / `PC` / `TABLET`)을 등록 시 자체 보고. 작업 편집·STT·Free Drive·프리셋 recall처럼 PC/태블릿 전용이거나 MOBILE whitelist 밖인 경로는 `MOBILE`을 거부(`CLIENT_006`/`MOBILE_002`)하여 휴대폰 사용자가 태블릿·데스크톱 기능에 접근하지 못하게 한다. 단, 모바일 작업자는 whitelist에 포함된 작업 조회·시작 API만 제한적으로 사용할 수 있다.
- **MOBILE 장치 API whitelist**: `device_type=MOBILE` 세션은 인증, 권한/하드웨어 인증 대기, 모바일 전용 기능에 필요한 API만 허용한다.
  - 인증/계정: `AUTH-001~006`, `AUTH-011~018`
  - 권한/하드웨어 인증 대기: `AUTH-019/020` WebAuthn 등록, `CLIENT-003` 현재 세션 device 조회
  - 모바일 로봇 정지: `ROBOT-001/003/006/013`
  - 모바일 작업 선택·시작: `JOB-001/003/006`
  - 모바일 알림/공지: `ALERT-001/002/003`
  - whitelist 밖 API 또는 PC/태블릿 전용 route 접근은 `MOBILE_002`/`CLIENT_006`으로 거부하고, `MOBILE_FORBIDDEN_ACCESS` 감사 로그 기록, 사이트 `admin` 보안 알림 생성, 해당 `login_session` 강제 만료와 Access Token `jti` denylist 등록을 즉시 수행한다.

### 보안 강화 적용 범위

| 우선순위 | 항목 | 적용 계획 | 선택한 이유 | 보안 효과 |
| --- | --- | --- | --- | --- |
| P0 | CORS 허용 도메인 제한 | 바로 추가 | 운영 웹 도메인이 단일이라 화이트리스트가 짧고 명확하다. 설정 비용 대비 차단 효과가 크다. | 임의 도메인에서 API 호출을 방지한다. |
| P1 | Access Token `jti` denylist | 바로 추가 | 세션 강제 종료, 사고 대응처럼 즉시 차단이 필요한 흐름이 있다. | 세션 차단 직후 Access Token도 즉시 무효화할 수 있다. |
| P1 | 중요 API Idempotency Key | 바로 추가 | 로봇 실행/중단/명령은 중복 요청이 실제 장비 동작 중복으로 이어질 수 있다. | 로봇 실행/중단/명령 중복 처리를 방지한다. |
| P1 | 보안 헤더 | 바로 추가 | Nginx 또는 백엔드 공통 설정으로 적용 가능하고 브라우저 기본 방어선을 높일 수 있다. | HSTS, X-Frame-Options, CSP 등 기본 브라우저 보안 정책을 적용한다. |
| P1 | 관리자 작업 2차 확인 | 바로 추가 | IP 규칙 삭제, 세션 강제 종료, 로봇 삭제는 실수나 탈취 계정 악용 시 영향이 크다. | 위험 관리자 작업을 한 번 더 확인해 오작동과 오남용을 줄인다. |
| P1 | WebSocket URL 토큰 금지 | 바로 추가 | WebSocket은 장시간 연결되고 URL query는 프록시/NGINX/브라우저 로그에 남기 쉽다. | Access Token이 URL, 프록시 로그, 브라우저 히스토리에 남는 것을 방지한다. |
| P1 | MQTT 접근 제한/TLS | 바로 추가 | MQTT는 로봇 제어 메시지 경로라서 API 권한 검사를 우회한 위조 명령 위험이 크다. | 로봇 제어 메시지 브로커의 외부 노출과 위조 명령을 방지한다. |
| P1 | 브라우저 장치 등록 + 활성 추적 | 바로 추가 | 단일 React 앱에서 위험 API를 호출하므로 어떤 브라우저 장치가 명령을 보냈는지 추적해야 한다 (정책 ②: 활성 추적은 `login_session.last_seen_at`, CLIENT-002 폐지). | 차단된 장치의 위험 제어를 막고 사고 추적성을 높인다. |
| P1 | 사업장 공지 발송 권한·sanitization | 바로 추가 | admin 공지(ALERT-003)는 외부망 모바일에서 발행되어 자동으로 사이트 전체 직원 알림함에 노출된다. 권한·대상 검증과 본문 sanitization이 필수다. | 비인가 발송, 사이트 외부로의 정보 누출, 공지 본문 XSS, 발송 봇/오발송을 방지한다. |
| P1 | 사업장 공지 rate limit | 바로 추가 | 모바일에서 외부망으로 빠르게 반복 발송이 가능하다. 분당 한도(기본 10건/관리자)와 일일 한도를 두어 오발송을 제한한다. | 관리자 계정 탈취 시에도 대량 스팸/혼선 알림을 막는다. |
| P1 | 모바일 외부망 토큰 보호 | 바로 추가 | 모바일은 데스크톱 fingerprint가 없어 토큰 탈취 시 차단 신호가 약하다. 짧은 Refresh 만료, 발송 시 추가 검증, 비정상 발송 알림을 둔다. | 모바일 토큰 탈취 시 위험 노출 시간을 줄인다. |
| P2 | WebAuthn 기반 하드웨어 락/화이트리스트 | 2차 MVP | 1차에서 WebAuthn 장치 등록/승인 기반을 먼저 만들고, 2차에서 잠금·차단 정책과 감사 추적을 고도화한다. | 허용되지 않은 브라우저 장치나 차단된 장치에서 로봇 위험 제어를 수행하지 못하게 한다. |
| P2 | 관리자 MFA | 추후 추가 | 관리자 계정 탈취 위험을 줄이는 효과는 크지만 4주 MVP 구현 범위에서는 인증 복잡도가 늘어난다. | 관리자 계정 보안 설명력을 높이고 계정 탈취 피해를 줄인다. |
| P2 | 민감 정보 마스킹 로그 | 추후 추가 | 운영 로그를 남겨야 하므로 장기적으로 필요하지만, 우선은 민감값 원문 저장 금지로 최소 위험을 통제한다. | 토큰, 비밀번호, 이메일 일부, IP 일부를 마스킹해 로그 노출 피해를 줄인다. |
| P2 | DB 백업 암호화 | 추후 추가 | 운영 백업 체계가 확정된 뒤 적용해야 하며, MVP 단계에서는 백업 방식부터 정해야 한다. | 운영 안정성과 백업 데이터 보안을 강화한다. |

### 공통 응답 형식

```json
{
  "success": true,
  "data": {},
  "error": null
}
```

### 공통 페이지 응답 형식

목록 조회 API는 특별한 사유가 없으면 아래 페이지 응답 형식을 사용한다.

```json
{
  "success": true,
  "data": {
    "items": [],
    "page": 0,
    "size": 20,
    "totalElements": 100,
    "totalPages": 5
  },
  "error": null
}
```

### 공통 오류 형식

```json
{
  "success": false,
  "data": null,
  "error": {
    "code": "SYS_003",
    "message": "Invalid input"
  }
}
```

### 공통 규칙
- 요청/응답 형식: `application/json`
- 시간 표기: ISO 8601
- 식별자 기준: `userId`, `sessionId`, `robotId`, `jobId`, `executionId`, `stepLogId`, `alertId`는 모두 `UUID v7`
- DB의 기본키 컬럼명은 `id`로 통일하되, API 응답에서는 화면 가독성을 위해 `robotId`, `jobId`, `executionId`처럼 엔티티명을 붙여 노출한다.
- API/화면 DTO의 6축 각도 필드는 `jointAngles`, 현재 6축 각도 필드는 `currentJointAngles`로 사용한다.
- DB 저장 컬럼에서는 JSON 저장 목적을 드러내기 위해 `jointAnglesJson`, `currentJointAnglesJson`을 사용한다.
- 일반 기능 요청은 `HTTPS REST API`로 처리한다.
- 실시간 상태 반영은 `WSS(WebSocket Secure)`로 처리한다.
- 명령 실행, 저장, 수정, 삭제 같은 사용자 요청은 REST API를 기준으로 한다.
- 로봇 현재 자세, 6축 joint angle, 그리퍼 상태, 실행 step, 진행률, 연결 상태, 알림 push는 WebSocket 이벤트로 전달한다.
- Nginx 뒤에서 실제 요청 IP는 `X-Real-IP`, `X-Forwarded-For`로 전달하고, 백엔드는 신뢰 가능한 프록시에서 온 헤더만 사용한다.
- IP 접근 제어는 `BLOCK` 규칙을 먼저 적용한 뒤, `ADMIN_API`, `ROBOT_CONTROL`처럼 화이트리스트가 필요한 scope에서는 `ALLOW` 규칙에 매칭되는 요청만 허용한다.
- 로그인 실패, 권한 거부, IP 차단, 세션 강제 만료, 로봇 제어 명령, **사업장 공지 발송(`ANNOUNCEMENT_SEND`)** 은 감사 로그로 남긴다.
- 응답 보안 헤더는 Nginx 또는 백엔드에서 `Strict-Transport-Security`, `X-Frame-Options`, `X-Content-Type-Options`, `Referrer-Policy`, `Content-Security-Policy`를 기본 적용한다.
- 로봇 제어/그리퍼 제어/중단/작업 실행/**사업장 공지 발송** 요청은 `Idempotency-Key` 헤더를 필수로 받아 중복 명령을 방지한다 (`idempotencyKeys.scope` enum 참조). 키 유일성은 전역이 아니라 `(userId, scope, idempotencyKey)` 기준이다.
- 사용자 입력 텍스트(공지 제목·본문 등)는 서버에서 길이 제한과 위험 패턴 sanitization을 거친 뒤 저장하고, 클라이언트는 텍스트 노드로만 렌더링해 XSS를 차단한다.
- IP 규칙 삭제, 세션 강제 만료, 로봇/장비 삭제 같은 관리자 위험 작업은 `confirmText` 또는 `reason` 기반 2차 확인을 요구한다.
- WebSocket 인증 토큰은 URL query string으로 전달하지 않는다. 쿠키 기반 upgrade 검증 또는 짧은 만료 시간의 1회용 WebSocket ticket을 사용한다.
- MQTT broker는 외부 인터넷에 직접 노출하지 않고 내부망/VPN에서만 접근시키며, 운영에서는 인증과 TLS를 적용한다.

### 역할/권한 스코프

1차 MVP는 사업장 단위 **3-역할**을 운영한다. 기존 플랫폼/장비/사이트별 세분화 역할은 폐기되었다.

| 역할 | 범위 | 허용 요약 |
| --- | --- | --- |
| `admin` (최상위) | 자기 사업장 (사이트당 **1명**) | **manager 모든 권한 + 권한 부여**: manager 임명, 그룹 생성/이름 변경/삭제, operator 추가/제거, 멤버 역할 변경, 사이트 정보·상태 변경, **장치 화이트리스트 신규 추가**(`PATCH /admin/client-devices/{id}/approve`), 사이트 마스터 데이터(로봇 마스터, Tool/I/O 등) 등록·수정·삭제, 사이트 전체 로봇 정지·전체 공지(`type=ANNOUNCEMENT`). 작업 실행은 관리 권한이 아니라 **본인에게 직접 할당된 로봇(`robots.userId = me`)** 에 대해서만 가능. **임명 불가, 위임만**(`POST /sites/{siteId}/admin-transfer` — 본인은 자동 manager 강등). |
| `manager` | 자기 그룹 (그룹당 **다수 허용**, 2026-04-30 인원 제한 해제) | **로봇 작업 동작 제어**(조그·이동·그리퍼·작업 실행), **모니터링**(로봇 상태·실행 이력·운영 지표), **시뮬레이션**(SIMULATED 어댑터·작업 검증), **작업 편집/저장**(JOB-001~005), **STT 음성 명령**, **Free Drive 모드**, **프리셋 등록/티칭**, 본인 그룹 operator 작업 할당, **본인 그룹·그룹 로봇 정지**, **본인 그룹 operator 한정 알림 발송**, 장치 BAN/UNBAN(신규 화이트리스트 추가는 X). admin이 임명, **위임 흐름 없음** — manager 퇴사·이동 시 admin이 다시 임명. |
| `operator` | 본인 작업 + 본인 그룹 | **할당된 작업 중에서 어떤 작업을 시작할지 선택**(`JOB-006/008` — 직접 할당 로봇만), **본인이 진행 중인 작업 정지**(`ROBOT-006`), **비상정지**(`ROBOT-013`, 안전 정책상 모두 가능), 본인 회원정보 관리, 알림 조회·확인 처리. 사이트 생성(생성자가 자동 `admin`)은 가능. **모바일 viewport(`/mobile`) 진입 가능** — 본인 직접 할당 로봇 선택·할당된 작업 선택/시작/정지·본인 알림 확인·비상정지 (알림 발송 X). **작업 편집·로봇 직접 제어(조그·이동·그리퍼)·STT·Free Drive·프리셋 등록은 권한 없음** — `AUTH_009`로 거부. |

최종 기능 허용 여부는 다음 조건을 모두 만족해야 한다.

```text
site membership valid (status = ACTIVE)
AND user role allows action (admin / manager / operator 계층 분기)
AND operator 제한 (작업 편집/로봇 직접 제어/STT/Free Drive/프리셋 등록 등은 거부)
AND group scope matches (manager 작업·정지·알림은 본인 그룹 한정)
AND robot scope matches (robot.group_id ∈ JWT.groups for manager/operator, admin은 사이트 전체)
AND operator execution target is the assigned task (robot_recipe.user_id 또는 그룹 멤버 매핑, JOB-006/008 only)
AND device whitelisted (JWT 클레임 webauthnCredentialId + status='APPROVED', 위험 API 한정)
AND device type allowed for path (MOBILE은 작업 편집·STT·Free Drive 등 거부, 작업 시작은 whitelist 범위만 허용)
```

**역할 계층 (2026-04-30 개편)**:
- `admin` ⊇ `manager` 권한 + 권한 부여 (manager 임명·그룹 CRUD·operator 추가/제거·사이트 정보·화이트리스트 승인). 사이트당 1명, 위임만.
- `manager` (그룹당 다수): 로봇 작업 동작 제어·모니터링·시뮬레이션·작업 편집·STT·operator 작업 할당.
- `operator`: 할당된 작업 시작 + 본인 진행 작업 정지 + 비상정지 + 알림 조회. 그 외 위험 동작 거부 (`AUTH_009`).

사이트 자체 생성(`POST /api/v1/sites`)은 부트스트랩 문제를 위해 인증된 사용자 누구나 호출 가능하며, 생성자가 자동으로 그 사이트의 `admin`으로 등록된다. 그 외 사이트 운영 작업(상태 변경, 멤버 추가/제거/역할 변경, 그룹 CRUD, 장치 화이트리스트 승인)은 해당 사이트의 `admin`에게만 허용된다. 장치 BAN/UNBAN은 admin·manager 모두 가능.

### 좌표·조인트각 변환 서비스 (백엔드 IK/FK)

좌표·조인트각 동시 저장 정책에 따라 사용자가 한쪽만 입력하면 서버가 정기/역기구학 변환으로 다른 표현을 채워야 한다. 1차 MVP에서는 다음과 같이 명세한다.

- **변환 책임**: Spring Boot 백엔드가 사용자 입력을 받아 변환 후 DB에 저장한다(트랜잭션 내 단일 호출). FastAPI는 STT/Agent 전용이며 IK/FK 처리에 관여하지 않는다.
- **권장 라이브러리**: 1차 MVP에서는 검증된 오픈소스 IK 라이브러리 사용을 권장 (`KDL`/`Pinocchio`/제조사 SDK). 운영 시 사용 라이브러리는 별도 운영 문서에 기록.
- **DH 파라미터**: 로봇 모델별 DH 파라미터는 별도 시드 데이터로 관리. UR5CR3 표준 DH 파라미터 사용.
- **다중해 처리**: TCP→joint 변환에서 다중해가 나올 경우 `robot_status.currentJointAngles`와 가장 가까운 해를 우선 선택.
- **변환 실패**: IK 해가 없거나 모델 spec(`robot_model.max_tcp_*`) 한계를 위반하면 `JOB_004` 또는 `ROBOT_008`(`Robot target unreachable`) 에러로 거부.
- **트랜잭션 경계**: 변환 → INSERT/UPDATE를 단일 DB 트랜잭션으로 묶어 NOT NULL CHECK 위반 방지. (SAFETY 도메인 1차 MVP 미존재 — 안전 한계 별도 검증 단계 없음, 2차 MVP 도입 검토)
- **장비 오프라인 시**: 로봇이 `DISCONNECTED`이라도 IK/FK 변환 자체는 가능(모델 spec만 있으면 됨). 단 현재 자세 캡처가 필요한 API는 CONNECTED 필수.

### 동시 명령 lock 정책 (1차 MVP)

같은 로봇에 동시에 들어오는 명령을 처리하기 위한 직렬화 정책이다.

- **로봇 단위 advisory lock**: 모든 모션·하드웨어 구성 변경 API(`ROBOT-004/005/006/012/013`, `ROBOT-015/016`, `ROBOT-018/019`, `GRIPPER-007/008`, `JOB-006/008`, `PRESET-006/007`)는 백엔드에서 PostgreSQL advisory lock(`pg_try_advisory_xact_lock(robotId)`) 또는 Redis lock을 사용해 robotId 단위로 직렬화한다.
- **lock 미획득 시**: 즉시 `ROBOT_002`(`Robot command rejected`)로 거부. 클라이언트는 재시도 가능.
- **stop 우선권**: `ROBOT-006/013`(stop)은 lock 대기 없이 어댑터에 즉시 전달하며, 진행 중 명령은 어댑터에서 중단 후 stop이 처리된다.
- **상태 갱신 lock 분리**: `evt/status`로 들어오는 `robot_status` 갱신은 로봇별 단일 publisher(MQTT 어댑터)이므로 별도 row-level lock 불필요.
- **executions 갱신**: 같은 `executionId`에 대한 step 로그 추가는 `executionId` 단위 lock 또는 step_order에 대한 UNIQUE 제약(이미 정의됨)으로 직렬화.

### 에러 코드 목록

| 코드 | 메시지 | HTTP | 설명 |
| --- | --- | --- | --- |
| AUTH_001 | Invalid credentials | 401 | 인증 실패 (비밀번호 불일치, INACTIVE/DELETED 사용자 로그인 시도 포함) |
| AUTH_002 | Unauthorized | 401 | 인증 정보 누락 또는 만료 |
| AUTH_003 | Employee number already exists in site | 409 | (site_id, employee_number) 중복. AUTH-001 회원가입 시 |
| AUTH_004 | Session not found | 404 | 세션 없음 |
| AUTH_005 | Session revoked | 401 | 만료 또는 강제 종료된 세션 |
| AUTH_006 | Password and confirmation mismatch | 400 | AUTH-001 회원가입 시 password ≠ passwordConfirm |
| AUTH_009 | Forbidden role | 403 | 역할 권한 부족 |
| AUTH_010 | IP access denied | 403 | IP 차단 또는 화이트리스트 불일치 |
| AUTH_011 | Account disabled | 403 | 비활성화 또는 차단된 계정 |
| AUTH_012 | CSRF token invalid | 403 | CSRF Token 누락 또는 불일치 |
| AUTH_013 | Token denied | 401 | Access Token jti가 denylist에 등록됨 |
| AUTH_023 | WebAuthn challenge expired | 400 | ChallengeStore에서 challenge 소비됨/만료됨. 재발행 필요 |
| AUTH_024 | WebAuthn attestation invalid | 400 | 등록 시 attestation 검증 실패 |
| AUTH_025 | WebAuthn credential or browser install already registered | 409 | 같은 credentialId 중복 등록 또는 이미 승인/차단/폐기된 installId 충돌 |
| AUTH_026 | WebAuthn RP id or origin mismatch | 400 | 도메인 불일치 (피싱 의심) |
| AUTH_027 | WebAuthn signature invalid | 401 | 인증 시 서명 검증 실패 |
| AUTH_028 | WebAuthn signature counter regression | 401 | signatureCount 역행. cloned authenticator 의심 → 장치 BLOCKED |
| AUTH_029 | WebAuthn temporarily locked | 423 | 5회 연속 실패로 5분 일시 잠금. `device.first_failed_attempt_at + 5분` 경과 후 재시도 가능 |
| AUTH_030 | WebAuthn long lockout requires admin unlock | 423 | 24h 30회 실패로 장기 잠금. admin `CLIENT-012` 해제 후 재시도 가능 |
| MFA_001 | Invalid MFA code | 401 | TOTP 또는 복구 코드가 일치하지 않음 |
| MFA_002 | MFA challenge expired | 401 | MFA challenge 만료 또는 5회 실패로 폐기됨 |
| MFA_003 | MFA factor not found | 404/409 | 인증 수단 없음 또는 활성 TOTP 없이 복구 코드 재발급 시도 |
| MFA_004 | Cannot remove last admin MFA factor | 409 | admin의 마지막 활성 MFA 수단 제거 거부 |
| SEC_001 | Confirmation required | 400 | 관리자 위험 작업 2차 확인 누락 |
| SEC_002 | Idempotency key required | 400 | 중복 방지 키 누락 |
| SEC_003 | Duplicate request in progress | 409 | 같은 Idempotency-Key 요청 처리 중 |
| ROBOT_001 | Robot not found | 404 | 로봇 없음 |
| ROBOT_002 | Robot command rejected | 409 | 로봇 상태상 명령 수행 불가 |
| ROBOT_003 | No running execution on robot | 409 | 현재 로봇에 실행 중 작업 없음 |
| ROBOT_004 | Robot serial number not found | 404 | 서버 DB에 등록된 시리얼넘버 없음 |
| ROBOT_005 | Robot already linked | 409 | 이미 사용자와 연결된 로봇 또는 중복 연결 시도 |
| ROBOT_006 | Robot model not found | 404 | 로봇 모델 없음 |
| ROBOT_007 | Robot feature not found | 404 | 로봇 기능 없음 |
| JOB_001 | Job not found | 404 | 작업 없음 |
| JOB_002 | Invalid job manager data | 400 | 작업 단계 데이터 오류 |
| JOB_003 | Job validation failed | 400 | 작업 실행 전 검증 실패 |
| JOB_004 | Invalid motion parameter | 400 | 이동 방식, 속도, 가속도, 블렌드 반경 오류 |
| ROBOT_008 | Robot target unreachable | 409 | 대상 로봇이 목표 좌표에 도달할 수 없음 |
| ROBOT_009 | Free drive not supported | 409 | 로봇 모델이 `FREE_DRIVE` 기능을 지원하지 않음 |
| ROBOT_010 | Free drive precondition failed | 409 | E-Stop 활성, 작업 실행 중, 연결 해제, 안전 한계 위반 등 사전 조건 미충족 |
| ROBOT_011 | Free drive already active | 409 | 이미 Free Drive 모드가 활성화됨 |
| ROBOT_012 | Free drive not active | 409 | Free Drive 비활성 상태에서 disable 요청 |
| ROBOT_013 | Gripper not attached | 409 | 그리퍼 명령 대상 로봇에 부착된 그리퍼가 없거나 탈착 상태 (ROBOT-005) |
| ROBOT_014 | Robot not in maintenance mode | 409 | MAINTENANCE 종료 호출 시 현재 상태가 MAINTENANCE 아님 (ROBOT-019) |
| GRIPPER_MODEL_001 | Gripper model not found | 404 | 그리퍼 모델 없음 (soft-delete 포함). GRIPPER-MODEL-002/004/005 |
| GRIPPER_MODEL_002 | Gripper model already exists | 409 | 활성 그리퍼 모델 (manufacturer, modelName) 중복. GRIPPER-MODEL-003/004 |
| GRIPPER_MODEL_003 | Invalid gripper model data | 400 | 필수 누락, min > max, 음수 등 입력값 오류. GRIPPER-MODEL-003/004 |
| GRIPPER_001 | Gripper not found | 404 | 그리퍼 없음 (soft-delete 포함). GRIPPER-002/004/005 |
| GRIPPER_002 | Gripper serial number already exists | 409 | 활성 그리퍼 시리얼 번호 중복 (uq_gripper_serial_active). GRIPPER-003/004/006 |
| GRIPPER_003 | Invalid gripper data | 400 | 필수 누락, 잘못된 enum 값 등 입력값 오류. GRIPPER-003/004/006 |
| GRIPPER_004 | Gripper already attached to this robot | 409 | 로봇에 이미 그리퍼가 부착됨 — 명시적 탈착 후 재부착 필요. GRIPPER-007 |
| GRIPPER_005 | Gripper attached to another robot | 409 | 그리퍼가 다른 로봇에 점유 중. GRIPPER-007 |
| IO_001 | I/O signal not found | 404 | I/O 신호 없음 |
| IO_002 | External device not found | 404 | 외부 장비 없음 |
| IO_003 | Invalid I/O mapping | 400 | I/O 매핑 오류 |
| EXEC_001 | Execution not found | 404 | 실행 이력 없음 |
| ALERT_001 | Alert not found | 404 | 알림 없음 |
| ANNOUNCEMENT_001 | Announcement permission denied | 403 | 발송자가 해당 사이트의 활성 `admin` 또는 `manager`가 아님 |
| ANNOUNCEMENT_002 | Target operator not in site | 422 | `targetUserId`가 같은 사이트의 `ACTIVE` 멤버가 아님 |
| ANNOUNCEMENT_003 | Rate limit exceeded | 429 | 분당 발송 한도(기본 10건) 초과 |
| ANNOUNCEMENT_004 | Invalid announcement content | 400 | 제목/본문이 비어 있거나 길이 초과(제목 200자, 본문 2000자), 또는 sanitization에서 위험 패턴 차단 |
| ANNOUNCEMENT_005 | manager can only send to own group | 403 | manager가 본인 그룹 외 대상(다른 그룹·사이트 전체·다른 그룹 operator)에 발송 시도 |
| RESOURCE_001 | Resource is in use | 409 | 다른 작업 또는 실행 이력에서 참조 중이라 삭제 불가 |
| SAFETY_001 | Safety limit not found | 404 | 안전 가동 범위 항목 없음 |
| SAFETY_002 | Safety limit exceeds model spec | 409 | 등록/수정한 한계가 `robotModels`의 최대 가동범위를 초과 |
| PRESET_001 | Preset position not found | 404 | 프리셋 위치 없음 |
| CONVERSATION_001 | Agent conversation not found | 404 | Agent 대화 세션 없음 |
| SUGGESTION_001 | Agent suggestion not found | 404 | Agent 제안 없음 |
| EMBEDDING_001 | Embedding not found | 404 | 임베딩 레코드 없음 |
| CLIENT_001 | Client device not found | 404 | 등록된 장치 없음 |
| CLIENT_002 | Active site membership required | 400 | 활성 사이트 멤버십 필요 |
| CLIENT_003 | Client device policy not found | 404 | 장치 접근 정책 없음 |
| CLIENT_004 | Policy target required | 400 | 정책 대상 필요 |
| CLIENT_005 | Device not whitelisted for this operator | 403 | JWT 클레임 `webauthnCredentialId` 매칭 실패·다른 사용자 장치·`PENDING`/`BLOCKED`/`REVOKED` |
| CLIENT_006 | Operation not allowed on this device type | 403 | `MOBILE`에서 작업 편집·STT·Free Drive·프리셋 recall·whitelist 밖 작업 실행/로봇 제어 등 거부 |
| CLIENT_007 | Device is not locked | 409 | `CLIENT-012` 잠금 해제 호출 시 장치가 잠금 상태가 아님 (`failed_attempt_count=0` 또는 잠금 윈도우 만료) |
| CLIENT_008 | Cannot reduce site's last APPROVED device | 409 | 정책 D8 lock-out 보호 — `CLIENT-005`(BLOCK) 또는 `CLIENT-013`(REVOKE) 호출 시 사이트의 마지막 APPROVED device 시도 거부. site에 APPROVED device가 1개 이상 항상 존재해야 함 |
| CLIENT_009 | Cannot approve BLOCKED device directly | 409 | 정책 D6-b — `CLIENT-011`(approve)이 BLOCKED 상태 device에 호출됨. BLOCKED는 `CLIENT-006`(unblock)으로만 해제 가능 |
| CLIENT_010 | Device already in target status | 409 | 상태 전환 API(`CLIENT-005/006/011/013`)가 이미 같은 상태인 device에 호출됨 (예: REVOKED를 다시 REVOKE 시도) |
| MOBILE_002 | Forbidden mobile route/API access | 403 | `MOBILE` 장치가 whitelist 밖 화면/API에 직접 접근. admin 보안 알림 + 세션 강제 만료 |
| SITE_001~003 | Site not found / Site code conflict / Site member not found | 404/409/404 | §2.2 Site admin 참조 |
| SITE_004 | Site member/group conflict | 409 | 같은 사용자가 이미 활성 사이트 멤버, 그룹명 중복, 또는 그룹/멤버가 다른 자원에서 참조 중 |
| SITE_005 | Cannot remove/change admin directly | 409 | 마지막 admin 제거·직접 역할 변경·자기 자신에게 위임 거부 (위임 흐름 사용) |
| SITE_006 | admin cannot be appointed | 400 | `addMember`/`updateRole`로 admin 임명 시도 — `SITE-020 admin-transfer`만 허용 |
| ~~SITE_007~~ | ~~Group already has a manager~~ | — | **2026-04-30 폐기** — manager 그룹당 다수 허용으로 인원 제한 해제. 코드 제거 예정 |
| SITE_008 | Worker group not found/required | 404 | 그룹 없음 또는 manager/admin 위임 대상의 기존 그룹 없음 |
| SITE_009 | Operator cannot belong to multiple groups | 409 | 정책 user-D. operator는 user_group 매핑 최대 1개. SITE-018/SITE-012에서 operator 다중 그룹 시도 거부 |
| SITE_010 | Site code is immutable | 400 | 정책 user-1-a. SITE-025에서 `site_code` 변경 시도 거부 |
| SITE_MEMBERSHIP_001 | Active site member required | 403 | 사이트 범위 API 호출자가 해당 사이트의 ACTIVE 멤버가 아님 |
| ANNOUNCEMENT_005 | manager can only send to own group | 403 | manager가 본인 그룹 외 대상 발송 시도 |
| SYS_001 | Internal server error | 500 | 서버 내부 오류 |
| SYS_002 | Rate limit exceeded | 429 | 요청 제한 초과 |
| SYS_003 | Invalid input | 400 | 잘못된 요청 데이터 |

> **참고**: 위 코드는 HTTP API 응답의 `error.code`이다. 도메인 에러 코드(예: `RB-001`, `RB-007`, `GR-003`, `MQ-001`, `SY-001`, `SA-001`, `JB-005`)는 별도 체계로, 알림/감사 로그/장비 이벤트에서 사용한다. 신규 모델(정책 AL-2): 도메인 에러 코드는 `user_log.content` 또는 `recipe_log.content` JSON 내부 `errorCode` 키에 저장하며, `alert`는 `log_id`+`log_type`으로 해당 로그를 polymorphic 참조한다 (ALERT-001 응답에서 백엔드가 조인 후 펼침). 두 체계는 서로 변환 매핑 없이 독립적으로 운용한다. 도메인 에러 코드 정의는 `웹_ERD명세서.md` §6.21을 참조한다.

---

## 2. Auth (`/auth`)

| API ID | Method | URI | 설명 | 인증 |
| --- | --- | --- | --- | --- |
| AUTH-001 | POST | `/auth/signup` | 회원가입 | X |
| AUTH-002 | POST | `/auth/login` | 로그인 | X |
| AUTH-003 | POST | `/auth/logout` | 로그아웃 | O |
| AUTH-004 | POST | `/auth/refresh` | Access Token 재발급 | 쿠키 |
| AUTH-005 | GET | `/auth/sessions` | 세션 목록 조회 | O |
| AUTH-006 | PATCH | `/auth/sessions/{sessionId}/revoke` | 특정 세션 강제 만료 | O |
| AUTH-011 | GET | `/auth/me` | 내 회원정보 조회 | O |
| AUTH-012 | PATCH | `/auth/me` | 내 회원정보 수정 | O |
| AUTH-013 | GET | `/auth/mfa/factors` | MFA 인증 수단 목록 조회, 2차 MVP | O |
| AUTH-014 | POST | `/auth/mfa/totp/setup` | TOTP MFA 등록 시작, 2차 MVP | O |
| AUTH-015 | POST | `/auth/mfa/totp/confirm` | TOTP MFA 등록 확인, 2차 MVP | O |
| AUTH-016 | DELETE | `/auth/mfa/factors/{factorId}` | MFA 인증 수단 제거, 2차 MVP | O |
| AUTH-017 | POST | `/auth/mfa/recovery-codes/rotate` | MFA 복구 코드 재발급, 2차 MVP | O |
| AUTH-018 | POST | `/auth/mfa/challenge/verify` | 로그인 MFA challenge 검증, 2차 MVP | O |
| **AUTH-019** | POST | `/auth/webauthn/registration/options` | **WebAuthn 등록 옵션 발행 (challenge·RP id·정책)** | O |
| **AUTH-020** | POST | `/auth/webauthn/registration/verify` | **WebAuthn 등록 결과 검증 + device 행 생성 (PENDING)** | O |
| **AUTH-021** | POST | `/auth/webauthn/authentication/options` | **WebAuthn 인증 옵션 발행 (challenge·allowCredentials)** | X |
| **AUTH-022** | POST | `/auth/webauthn/authentication/verify` | **WebAuthn 서명 검증 + signatureCount 갱신 + JWT 발급** | X |

### AUTH-001 POST `/auth/signup`

```json
// Request
{
  "siteCode": "FACTORY01",
  "employeeNumber": "1001",
  "password": "password123!",
  "passwordConfirm": "password123!",
  "name": "홍길동"
}
```

```json
// Response
{
  "success": true,
  "data": {
    "userId": "01963f6b-0f0b-7f2c-9b2d-1b5f3e9b1002",
    "siteCode": "FACTORY01",
    "siteId": "1",
    "employeeNumber": "1001",
    "name": "홍길동",
    "authority": "operator",
    "status": "ACTIVE"
  },
  "error": null
}
```

- 요청 필드 (정책 user-1-a + 정책 user-C):
  - `siteCode`: 사이트 식별 코드(`site.site_code`). 사용자가 속할 사이트를 식별
  - `employeeNumber`: 사번(`user.employee_number`). 사이트 내 UNIQUE
  - `password`: 비밀번호 (`user.password_hash`로 해시)
  - `passwordConfirm`: 비밀번호 확인. 서버가 `password === passwordConfirm` 검증 (불일치 시 `AUTH_006`)
  - `name`: 사용자명
- **자동 가입 흐름 (정책 user-C)**:
  - 회원가입은 사이트 코드 사전 입력으로 시작. `user.site_id`는 NOT NULL 제약이라 사이트 미소속 가입 불가. `siteCode`로 사이트 lookup 후 `user.site_id` 자동 매핑.
  - 가입 시점에 admin 승인 불필요. 자동으로 `authority='operator'`, `status='ACTIVE'`로 활성화.
  - **권한 승급(operator → manager)은 `SITE-012`로 admin이 별도 처리** (admin 허가 필수).
  - **그룹 합류는 `SITE-018`로 manager 또는 admin이 별도 처리** (그룹 책임자 허가 필수).
  - 가입자는 즉시 로그인 가능하지만 WebAuthn 등록·승인 완료(`device.status='APPROVED'`) 전까지는 위험 API 호출 차단 (WS-022 `/pending-approval` 화면에 머무름).
- 에러: `SITE_003` siteCode 미존재, `AUTH_003` (site_id, employeeNumber) 중복, `AUTH_006` password/passwordConfirm 불일치.

### AUTH-002 POST `/auth/login`
- 식별 정책 (user-1-a): `siteCode + employeeNumber + password` 3필드. 서버는 `site.site_code`로 사이트 lookup → `user (site_id, employee_number)`로 사용자 lookup → password 검증.
- 보안 정책:
  - (siteCode + employeeNumber)/IP 기준 로그인 실패 횟수를 제한한다.
  - 예: 5회 연속 실패 시 10분 잠금 또는 추가 인증 요구.
  - 실패/성공 이벤트는 `user_log INSERT`로 기록 — 실패: `(log_type='LOGIN', title='LOGIN_FAILED', severity='WARN')`, 성공: `(log_type='LOGIN', title='LOGIN_SUCCESS', severity='INFO')` (정책 9-a).
- `user.status` 가드: `INACTIVE`/`DELETED` 사용자는 `AUTH_001`로 거부.

```json
// Request
{
  "siteCode": "FACTORY01",
  "employeeNumber": "1001",
  "password": "password"
}
```

```json
// Response
{
  "success": true,
  "data": {
    "userId": "01963f6b-0f0b-7f2c-9b2d-1b5f3e9b1001",
    "siteId": "1",
    "siteCode": "FACTORY01",
    "siteName": "포장 공장 1호점",
    "authority": "admin",
    "groups": [
      { "groupId": "1", "groupName": "포장팀 A" }
    ],
    "name": "홍길동",
    "mfaRequired": false,
    "mfaChallengeId": null,
    "accessToken": "jwt-access-token",
    "accessTokenExpiresIn": 900,
    "clientDevice": null
  },
  "error": null
}
```

- 응답 구조 (user-1-a + 단일 사이트 모델):
  - `siteId`/`siteCode`/`siteName`: 사용자가 속한 단일 사이트(`user.site_id` 단일값)
  - `authority`: `user.authority` 값 (`admin` / `manager` / `operator`)
  - `groups[]`: `user_group` 조인 결과 (정책 user-D — `admin`은 0개(그룹 무관), `manager`는 1개+(다수 가능), `operator`는 0~1개(최대 1))
- `authority` 값 정의 (2026-04-30 권한 모델):
  - `admin`: 사업장 최상위 관리자. manager 모든 권한 + 권한 부여 (manager 임명·그룹 CRUD·operator 추가/제거·사이트 정보·화이트리스트 승인). 사이트당 1명, 위임만.
  - `manager`: 그룹당 다수 허용. 로봇 작업 동작 제어·모니터링·시뮬레이션·작업 편집·STT·operator 작업 할당.
  - `operator`: 할당된 작업 시작/정지 + 비상정지 + 알림 조회. 그 외 위험 동작 거부.
- 비밀번호 로그인 응답의 `clientDevice`는 항상 `null`이며, 승인된 장치 정보는 WebAuthn 인증 검증(`AUTH-022`) 응답에서만 채운다.
- 2차 MVP에서 관리자 MFA가 활성화된 계정은 비밀번호 검증 후 `mfaRequired=true`와 challenge 식별자를 반환하고, `AUTH-018` 검증 완료 후 토큰을 발급한다.

### AUTH-003 POST `/auth/logout`
- 현재 세션의 Refresh Token을 서버 저장소에서 폐기한다.
- Access Token은 짧은 만료 시간으로 자연 만료되며, 필요 시 `jti` denylist를 함께 사용할 수 있다.

### AUTH-004 POST `/auth/refresh`
- 설명: Refresh Token 쿠키를 검증하고 Access Token을 재발급한다.
- 요청 헤더: 기존 Access Token이 있으면 `Authorization: Bearer <oldAccessToken>`을 함께 보낸다. 서버는 signature가 맞고 같은 세션이면 이전 `jti`를 denylist에 등록해 rotation 직후 재사용을 차단한다.
- 처리:
  - Refresh Token Rotation을 적용한다.
  - 기존 Refresh Token은 폐기하고 새 Refresh Token을 쿠키로 재설정한다.
  - Refresh Token 재사용이 감지되면 해당 사용자/작업대 세션을 폐기한다.
  - 쿠키 기반 요청이므로 CSRF Token을 검증한다.
  - `Authorization` 헤더가 함께 온 경우 기존 Access Token의 `jti`를 `accessTokenDenylist`에 등록한다.

```json
// Response
{
  "success": true,
  "data": {
    "accessToken": "jwt-access-token",
    "accessTokenExpiresIn": 900
  },
  "error": null
}
```

### AUTH-005 GET `/auth/sessions`
- 권한 규칙:
  - `admin`: 전체 사용자 세션 조회 가능
  - `manager`, `operator`: 본인 세션만 조회 가능
- 쿼리 파라미터:
  - `userId`: `admin`만 사용 가능
  - `activeOnly`
  - `page`
  - `size`
- 응답 필드:
  - `sessionId`
  - `userId`
  - `employeeNumber` (= `user.employee_number`)
  - `authority` (= `user.authority`, admin/manager/operator)
  - `deviceName`
  - `lastUsedAt`
  - `expiresAt`
  - `revokedAt`
- 목록 응답은 공통 페이지 응답 형식을 사용한다.

### AUTH-006 PATCH `/auth/sessions/{sessionId}/revoke`
- 설명: 특정 세션의 Refresh Token을 즉시 만료 처리한다.
- 권한 규칙:
  - `admin`만 수행할 수 있다.
- 비고:
  - 일반 사용자의 현재 세션 종료는 `POST /auth/logout`을 사용한다.
  - 세션 강제 만료 후 해당 세션은 Access Token 재발급이 불가능하다.
  - 이미 발급된 Access Token은 짧은 만료 시간 내에 자연 만료된다.
  - 즉시 차단이 필요한 경우 Access Token `jti` denylist를 함께 사용한다.

```json
// Request
{
  "reason": "관리자에 의한 작업대 세션 종료",
  "confirmText": "REVOKE_SESSION"
}
```

- 2차 확인:
  - `confirmText`는 `REVOKE_SESSION`과 일치해야 한다.
  - 처리 후 대상 세션의 Refresh Token을 폐기하고, 필요 시 해당 세션에서 발급된 Access Token `jti`를 denylist에 등록한다.

### 보안 이벤트 기반 자동 세션 만료
- `device_type=MOBILE` 장치가 MOBILE API whitelist 밖 route/API에 직접 접근하면 서버는 관리자 수동 승인 없이 해당 세션을 즉시 만료한다.
- 처리 순서:
  1. 요청을 실행하지 않고 `MOBILE_002` 또는 `CLIENT_006`으로 거부한다.
  2. `user_log INSERT (log_type='AUDIT', title='MOBILE_FORBIDDEN_ACCESS', severity='ERROR')`를 기록한다 (`userId`, `siteId`, `clientDeviceId`, `requestPath`, `method`, `ip`, `userAgent`는 content JSON 포함).
  3. 사이트 `admin`에게 `alert_type='WARNING'`, `errorCode='MOBILE_FORBIDDEN_ACCESS'` 보안 알림을 `alert` INSERT(`sender_id='SYSTEM'`, `log_id`/`log_type`은 위 user_log 참조)하고 `alert_receiver`로 펼친 후 WS-003 `alert.created`로 즉시 통지한다(정책 AL-1·AL-2).
  4. 현재 `login_session.revokedAt`을 기록하고, 해당 Access Token `jti`를 `accessTokenDenylist`에 등록한다.
  5. 이후 같은 세션의 요청은 `AUTH_005`로 거부한다.


### AUTH-011 GET `/auth/me`
- 설명: 현재 로그인한 사용자의 회원정보를 조회한다.
- 응답 필드 (정책 user-5-b: 주소·우편번호 컬럼 미보유):
  - `userId`
  - `employeeNumber`
  - `name`
  - `authority` (admin/manager/operator)
  - `status` (ACTIVE/INACTIVE/DELETED)
  - `siteId`
  - `siteCode`
  - `siteName`
  - `createdAt`
- 사용자의 그룹 매핑은 `AUTH-002` 응답의 `groups[]` 또는 향후 `/auth/me/groups`에서 확인한다.

```json
// Response
{
  "success": true,
  "data": {
    "userId": "01963f6b-0f0b-7f2c-9b2d-1b5f3e9b1002",
    "employeeNumber": "1001",
    "name": "홍길동",
    "authority": "operator",
    "status": "ACTIVE",
    "siteId": "1",
    "siteCode": "FACTORY01",
    "siteName": "포장 공장 1호점",
    "createdAt": "2026-04-16T09:00:00+09:00"
  },
  "error": null
}
```

### AUTH-012 PATCH `/auth/me`
- 설명: 현재 로그인한 사용자의 회원정보를 수정한다.
- 수정 가능 필드 (정책 user-5-b):
  - `name` 만 수정 가능
- 비고:
  - `employeeNumber`, `authority`, `siteId`, `status`는 이 API에서 수정하지 않는다 (각각 SITE-012 / SITE-019 등 admin 전용 API 사용).
  - 비밀번호 변경은 별도 API에서 처리한다.

```json
// Request
{
  "name": "홍길동"
}
```

```json
// Response
{
  "success": true,
  "data": {
    "userId": "01963f6b-0f0b-7f2c-9b2d-1b5f3e9b1002",
    "name": "홍길동",
    "updatedAt": "2026-04-16T09:08:00+09:00"
  },
  "error": null
}
```

### AUTH-013 GET `/auth/mfa/factors`
- 적용 단계: 2차 MVP
- 설명: 현재 사용자에게 등록된 MFA 인증 수단을 조회한다.
- 구현 상태: `MfaService` 1차 구현 완료. admin + 승인된 WebAuthn 장치 세션만 접근 가능.
- 운영 정책:
  - 관리자 MFA를 우선 적용한다.
  - 일반 사용자 MFA는 추후 옵션으로 확장할 수 있다.

### AUTH-014 POST `/auth/mfa/totp/setup`
- 적용 단계: 2차 MVP
- 설명: TOTP 등록을 시작하고 QR 등록에 필요한 secret URI를 발급한다.
- 구현: 임시 미활성 TOTP factor를 생성하고 `secret`/`otpauthUri`를 1회 응답한다. 복구 코드는 `AUTH-017`에서 사용자가 명시적으로 재발급한다.
- 보안:
  - secret 원문은 응답 후 다시 조회할 수 없다.
  - DB에는 AES-GCM으로 암호화된 secret만 저장한다.
  - AES-GCM key는 `auth.mfa.encryption-key`를 우선 사용하고, 미설정 시 기존 환경 호환을 위해 `jwt.secret`로 fallback한다.

```json
// Response
{
  "success": true,
  "data": {
    "factorId": "01963f6b-0f0b-7f2c-9b2d-1b5f3e9d0101",
    "otpauthUri": "otpauth://totp/Omni-Kit:admin?secret=...",
    "secret": "JBSWY3DPEHPK3PXP"
  },
  "error": null
}
```

### AUTH-015 POST `/auth/mfa/totp/confirm`
- 적용 단계: 2차 MVP
- 설명: TOTP 인증 코드를 검증해 MFA 인증 수단을 활성화한다.
- 구현: 30초 period, 6자리 TOTP, 서버 현재 시각 기준 ±1 window 허용. 이미 활성화된 factor는 `MFA_003`으로 거부한다.

```json
// Request
{
  "factorId": "01963f6b-0f0b-7f2c-9b2d-1b5f3e9d0101",
  "code": "123456"
}
```

### AUTH-016 DELETE `/auth/mfa/factors/{factorId}`
- 적용 단계: 2차 MVP
- 설명: 등록된 MFA 인증 수단을 제거한다.
- 보안:
  - 관리자 계정의 마지막 활성 MFA 수단 제거는 `MFA_004`로 제한한다.

### AUTH-017 POST `/auth/mfa/recovery-codes/rotate`
- 적용 단계: 2차 MVP
- 설명: 기존 미사용 복구 코드를 폐기하고 새 복구 코드를 발급한다.
- 구현: 활성 TOTP 수단이 있을 때만 가능하며 80-bit base32 복구 코드 10개를 `XXXX-XXXX-XXXX-XXXX` 형식으로 1회 응답한다.

### AUTH-018 POST `/auth/mfa/challenge/verify`
- 적용 단계: 2차 MVP
- 설명: 로그인 중 MFA challenge를 검증하고 토큰을 발급한다.
- 구현:
  - admin 계정에 활성 TOTP factor가 있으면 `AUTH-002` 비밀번호 검증 후 `mfaRequired=true`, `mfaChallengeId`만 반환하고 access token/refresh cookie는 발급하지 않는다.
  - TOTP 또는 미사용 복구 코드로 challenge를 검증하면 `AUTH-002`와 같은 `LoginResponse`와 refresh cookie를 발급한다.
  - TOTP 검증은 `mfa_factor.last_used_counter` 이하 counter 재사용을 거부한다.
  - challenge TTL은 5분이며 실패 5회 도달 시 폐기된다.
  - 검증 endpoint는 IP 기준 `MFA_VERIFY_IP` rate limit을 적용한다.

```json
// Request
{
  "challengeId": "01963f6b-0f0b-7f2c-9b2d-1b5f3e9d0201",
  "code": "123456"
}
```

### AUTH-019 POST `/auth/webauthn/registration/options`
- 적용 단계: 1차 MVP (시나리오 B 확장 — Tauri·iOS·Android 네이티브 앱 모두 폐기 + WebAuthn 전면 도입)
- 인증: 비밀번호 로그인 통과 후 호출 (임시 토큰 또는 정식 Access Token).
- 설명: 인증된 사용자가 현재 기기를 등록하기 위한 WebAuthn `PublicKeyCredentialCreationOptions`를 발행한다. 응답 그대로 브라우저 `navigator.credentials.create()`에 넘긴다.
- 처리:
  - 백엔드가 32바이트 랜덤 challenge를 생성하고 `ChallengeStore`(Redis 기반, TTL 60초)에 `(userId, challenge)` 형태로 보관한다.
  - `RelyingParty.id`는 운영 도메인(예: `omnikit.example.com`). 도메인 변경 시 모든 사용자 재등록 필요.
  - `excludeCredentials`에 같은 **사이트의 APPROVED `device`**의 credentialId를 모두 넣어 같은 기기 중복 등록을 방지한다 (정책 D8 — site 귀속 모델).
  - **WebAuthn `user` 식별자 (정책 D8 갱신)**:
    - `user.id` = `device.device_id` UUID (등록 후 발급되며, 사전 임시 UUID로 시작)
    - `user.name` = `${site.site_code}-${deviceName}` 형식 (예: `FACTORY01-포장1번PC`). 사이트 단위로 device 식별
    - `user.displayName` = `deviceName` (사용자 입력 별명)
  - 인증기 화면(Touch ID, 1Password 등)에 "Omni-Kit · FACTORY01-포장1번PC" 형태로 표시되어 어느 사이트의 어느 PC인지 즉시 인지.

```json
// Response
{
  "challenge": "Y29tcGxleC1iYXNlNjR1cmwtZW5jb2RlZA",
  "rp": { "id": "omnikit.example.com", "name": "Omni-Kit" },
  "user": {
    "id": "01963f6b-0f0b-7f2c-9b2d-device0001",
    "name": "FACTORY01-포장1번PC",
    "displayName": "포장1번PC"
  },
  "pubKeyCredParams": [
    { "type": "public-key", "alg": -7 },
    { "type": "public-key", "alg": -257 }
  ],
  "authenticatorSelection": {
    "authenticatorAttachment": "platform",
    "userVerification": "preferred",
    "residentKey": "preferred"
  },
  "timeout": 60000,
  "attestation": "none",
  "excludeCredentials": [
    { "type": "public-key", "id": "기등록된-credentialId-base64url" }
  ]
}
```

### AUTH-020 POST `/auth/webauthn/registration/verify`
- 적용 단계: 1차 MVP (시나리오 B)
- 인증: AUTH-019와 동일 사용자 토큰. 호출자는 사이트의 어느 사용자든 가능 (정책 D8 — device는 사이트 귀속).
- **단일 책임 (정책 D4-a)**: 본 API가 `device` 행 INSERT의 유일한 진입점. 옛 CLIENT-001 폐기, 모든 메타 정보(installId/deviceName/osName/browserName/appVersion/deviceType)를 본 API Request에 포함.
- 설명: 브라우저가 만든 attestation 응답을 검증하고 `device` 행을 `status='PENDING'`로 생성한다. `registered_by = JWT.sub` 자동 채움 (정책 D3-a — 인증된 사용자 본인의 user_id, 클라이언트 입력 X). 같은 사이트의 같은 `installId` 기존 PENDING 행이 있으면 새 행 생성 X, 최신 credential 정보로 갱신. 이미 APPROVED/REVOKED/BLOCKED 상태의 installId는 `AUTH_025`로 거부. admin이 CLIENT-011로 승인해야 APPROVED 전환.
- 처리:
  - `ChallengeStore`에서 1회용으로 challenge 소비 (재사용 불가)
  - Yubico `webauthn-server-core`의 `finishRegistration` 호출
  - RP id·origin 일치 확인 (피싱 방지)
  - 공개키(COSE)·credentialId·signatureCount 추출
  - `device.site_id = JWT.siteId` 자동 채움 (정책 D8 — 사이트 귀속)
  - `device.registered_by = JWT.sub` 자동 채움 (정책 D3-a)
  - User-Agent에서 `osName`/`browserName`/`deviceType` 추정 + 사용자 자기 보고
  - `installId`는 브라우저 설치 단위 식별자. 웹 클라이언트는 `localStorage('omni-kit.install-id')`에 저장한 값을 전송
  - `device(install_id)` 글로벌 UNIQUE 기준으로 `INSERT ... ON CONFLICT DO UPDATE` 단일문 처리
  - 같은 사이트의 기존 PENDING row만 UPDATE — `webauthn_credential_id`, `webauthn_public_key`, `signature_count`, `status='PENDING'`
  - 같은 install의 다른 사이트 또는 APPROVED/BLOCKED/REVOKED 충돌은 `AUTH_025`로 변환
  - **사이트 lock-out 방지 보조 흐름**: 사이트의 첫 device 등록 시 admin이 즉시 CLIENT-011로 승인 — 그 전까지 사이트 운영팀이 DB seed admin 계정으로만 PENDING 승인 가능
  - 감사 로그 `user_log INSERT (log_type='DEVICE', title='REGISTER', severity='INFO')` 기록

```json
// Request (siteId는 JWT에서 자동 추출, 클라이언트 입력 X)
{
  "credential": {
    "id": "credentialId-base64url",
    "rawId": "credentialId-base64url",
    "type": "public-key",
    "response": {
      "clientDataJSON": "base64url-encoded",
      "attestationObject": "base64url-encoded"
    },
    "clientExtensionResults": {},
    "authenticatorAttachment": "platform"
  },
  "installId": "browser-install-uuid",
  "deviceName": "포장1번PC",
  "osName": "Windows 11",
  "browserName": "Chrome",
  "deviceType": "PC",
  "appVersion": "web"
}

// Response
{
  "clientDeviceId": "01963f6b-0f0b-7f2c-9b2d-1b5f3e9c0101",
  "siteId": "1",
  "siteCode": "FACTORY01",
  "credentialIdMasked": "Y29tcGxle...",
  "deviceName": "포장1번PC",
  "deviceType": "PC",
  "status": "PENDING",
  "registeredAt": "2026-04-30T14:00:00+09:00",
  "approvalGuide": "사이트 관리자(admin)에게 위 정보를 보여주고 화이트리스트 승인을 요청하세요."
}
```
- 에러:
  - `AUTH_023` 등록 challenge 만료/소비됨 (400)
  - `AUTH_024` attestation 검증 실패 (400)
  - `AUTH_025` 동일 credentialId 중복 등록 또는 이미 승인/차단/폐기된 installId 충돌 (409)
  - `AUTH_026` RP id 또는 origin 불일치 (피싱 의심, 400)

### AUTH-021 POST `/auth/webauthn/authentication/options`
- 적용 단계: 1차 MVP (시나리오 B)
- 인증: 비밀번호 로그인 통과 후 호출. `siteCode + employeeNumber` 또는 임시 토큰 기준으로 사용자 식별 (정책 user-1-a).
- 설명: **사이트의 APPROVED device**를 모아 `PublicKeyCredentialRequestOptions`를 발행한다 (정책 D8 — site-bound device 모델, 사용자별 매핑 X). 브라우저 `navigator.credentials.get()`에 넘김.
- 처리:
  - 새 32바이트 challenge 생성 + `ChallengeStore` 저장 (TTL 60초)
  - **사이트**의 `device WHERE site_id = :siteId AND status='APPROVED' AND webauthn_credential_id IS NOT NULL` 모두 조회 (siteId는 비밀번호 인증 단계에서 식별된 사용자의 `user.site_id` 사용)
  - 각 credentialId를 `allowCredentials`에 포함
  - `userVerification` 정책은 호출 컨텍스트별 차등 — 일반 로그인은 `preferred`, admin 위험 동작은 `required`
  - 미존재 사용자/credential 0인 경우에도 응답 시간·형태를 동일하게 유지하기 위해 더미 challenge를 발급한다 (사용자 enumeration 가드).
  - **IP 기준 rate limit** (`WEBAUTHN_AUTH_OPTIONS_IP`, 1분 30회) 적용 — 더미 challenge 양산·Redis 키 누적 방지.

```json
// Request
{ "siteCode": "FACTORY01", "employeeNumber": "1001" }

// Response
{
  "challenge": "next-random-challenge-base64url",
  "rpId": "omnikit.example.com",
  "allowCredentials": [
    { "type": "public-key", "id": "credentialId1-base64url", "transports": ["internal"] },
    { "type": "public-key", "id": "credentialId2-base64url", "transports": ["internal"] }
  ],
  "userVerification": "preferred",
  "timeout": 60000
}
```

### AUTH-022 POST `/auth/webauthn/authentication/verify`
- 적용 단계: 1차 MVP (시나리오 B)
- 인증: AUTH-021과 동일 흐름.
- 설명: 브라우저가 만든 assertion 서명을 검증하고 JWT를 발급한다.
- 처리:
  - `ChallengeStore`에서 challenge 1회용 소비
  - 응답의 credentialId로 `device` 행 조회 (없으면 `CLIENT_005`)
  - **사이트 귀속 검증 (정책 D8)**: `device.site_id == 비밀번호 인증된 사용자의 site_id` 확인. 다르면 `CLIENT_005` (다른 사이트 device로 로그인 시도)
  - **상태 검증**: `device.status='APPROVED'` 확인. `PENDING`/`REVOKED`/`BLOCKED`는 `CLIENT_005`로 거부
  - **잠금 사전 검사** (DB 컬럼 추가 없이 카운터+시각으로 판정):
    - 단기 잠금: `device.failed_attempt_count >= 5 AND now() - device.first_failed_attempt_at < 5분` → `AUTH_029` (서명 검증 skip, 카운터 증가 없음)
    - 장기 잠금: `device.failed_attempt_count >= 30 AND now() - device.first_failed_attempt_at < 24h` → `AUTH_030` (서명 검증 skip)
  - Yubico `finishAssertion` 호출 → 공개키로 서명 검증 + RP id/origin 일치 확인
  - **검증 실패 시 (NotAllowedError 또는 서명 무효)**:
    - `failedAttemptCount++`
    - `firstFailedAttemptAt`이 NULL이거나 24h 이전이면 `firstFailedAttemptAt = now()` (윈도우 시작 또는 리셋)
    - 단기 잠금: 5회 연속 실패 시 `failed_attempt_count >= 5` 도달 (윈도우는 `first_failed_attempt_at` 기준 5분) 설정
    - 장기 잠금: 24h 윈도우 내 30회 실패 시 `failed_attempt_count >= 30` 도달 (24h 미경과 동안 카운터 유지로 잠금 지속) + admin 보안 알림 + 사용자 세션 강제 만료
    - 거부 응답 `AUTH_027` (서명 무효), 단기 잠금 시 `AUTH_029`, 장기 잠금 시 `AUTH_030`
  - **`signatureCount` 역행 검증** — 새 카운터가 저장된 값보다 작거나 같으면 cloned authenticator 의심:
    - `device.status` → `BLOCKED`
    - 감사 로그 `user_log INSERT (log_type='DEVICE', title='BLOCK', severity='CRITICAL', content={"reason":"SIGNATURE_COUNTER_REGRESSION"})` (정책 9-a)
    - admin 보안 알림 발송
    - 거부 응답 `AUTH_028`
  - **정상 검증 통과**:
    - `device.signature_count`를 새 값으로 갱신
    - `device.failed_attempt_count=0`, `device.first_failed_attempt_at=NULL` 초기화 (잠금 카운터 리셋)
    - `login_session.last_seen_at = now()` (디바이스 활성 추적은 세션 기반, 정책 ②)
    - JWT 발급 — `claims.webauthnCredentialId`에 credentialId 포함, `claims.deviceType`에 device.device_type 포함 (4단계 인터셉터에서 사용)

```json
// Request — @simplewebauthn/browser의 startAuthentication 결과
{
  "id": "credentialId-base64url",
  "rawId": "credentialId-base64url",
  "type": "public-key",
  "response": {
    "clientDataJSON": "base64url",
    "authenticatorData": "base64url",
    "signature": "base64url",
    "userHandle": "deviceId-base64url"
  },
  "clientExtensionResults": {},
  "authenticatorAttachment": "platform"
}

// Response
{
  "accessToken": "eyJ...",
  "refreshToken": "eyJ...",
  "tokenType": "Bearer",
  "expiresIn": 900,
  "siteId": "1",
  "siteCode": "FACTORY01",
  "authority": "operator",
  "groups": [
    { "groupId": "1", "groupName": "포장팀 A" }
  ]
}
```
- 에러:
  - `AUTH_023` 인증 challenge 만료/소비됨 (400)
  - `AUTH_027` 서명 검증 실패 (401)
  - `AUTH_028` signatureCount 역행 (보안 사고, 401 + 장치 BLOCKED)
  - `CLIENT_005` 장치 status가 APPROVED 아님 (PENDING/REVOKED/BLOCKED) 또는 다른 사이트 device로 로그인 시도 (정책 D8) (403)
  - `AUTH_026` RP id 또는 origin 불일치 (400)
  - `AUTH_029` 단기 잠금 (5분 윈도우 5회 실패) (423)
  - `AUTH_030` 장기 잠금 (24h 30회 실패, admin CLIENT-012로 해제 필요) (423)

---

### WebAuthn 공통 정책

- **HTTPS 강제** — 운영 환경은 정식 인증서 필수. dev는 `localhost`만 동작 (브라우저 보안 정책).
- **RP id·origin** — `RelyingPartyConfig.java`에서 단일 도메인 + 허용 origin 화이트리스트로 고정. 도메인 변경 = 모든 사용자 재등록.
- **ChallengeStore TTL 60초** — 짧은 만료 + 1회용 소비. Redis 권장 (Spring Session·Idempotency 인프라와 공유).
- **userVerification 차등** — 일반 로그인 `preferred`, admin 위험 동작(위임·승인·삭제) `required`.
- **모바일 Passkey** — 1차 MVP는 device-bound 권장 (iCloud/Google 동기화 비허용). 2차 MVP에서 정책 재검토.
- **플랫폼 호환성** — WebAuthn은 표준 API라 데스크톱·모바일 동일하게 동작:
  - 데스크톱: Chrome / Edge / Firefox / Safari (Mac) — Windows Hello·Touch ID
  - 모바일: **iOS Safari 16+** (Face ID/Touch ID), **Android Chrome 7+** (지문/얼굴/StrongBox)
  - MOBILE 등록 시 `device_type='MOBILE'`으로 자기 보고. WebAuthn credential은 같은 메커니즘.
  - 미지원 환경 (구식 브라우저·TPM 없는 PC): YubiKey 등 외부 보안키 fallback 또는 등록 거부 후 안내
- **OS-level 사용자 본인 확인 fallback (자동 위임)** ⭐ — WebAuthn은 사용자 본인 확인(생체/PIN)을 OS 플랫폼 인증기에 위임한다. 우리 앱은 `navigator.credentials.create/get()`만 호출하면 OS가 알아서 다음 흐름을 처리:
  - **iOS**: Face ID 2~3회 실패 → 자동으로 폰 잠금 해제 패스코드 입력 화면 → 통과 시 인증 성공
  - **Android**: 지문 5회 실패 → 자동으로 패턴/PIN/비밀번호 화면 → 통과 시 성공
  - **Windows Hello**: 얼굴 실패 → PIN 자동 화면 → 통과 시 성공
  - **macOS**: Touch ID 3회 실패 → 사용자 비밀번호 화면 → 통과 시 성공
  - 우리 앱은 **별도 PIN 입력 화면을 만들지 않는다**. OS가 본인 확인 결과만 attestation/assertion으로 반환하면 처리.
- **앱 차원 Retry/Lockout 정책** — OS fallback이 모두 실패하거나 사용자 취소 시 브라우저는 `NotAllowedError` 반환:
  - **등록 실패**: 자유 retry. 사용자가 잘못 댄 경우라 안전 위험 낮음. UI에서 "다시 시도" 버튼 노출.
  - **인증 실패 카운터** (`device.failedAttemptCount` + `firstFailedAttemptAt`):
    - 첫 실패 시 `firstFailedAttemptAt = now()` 기록. `firstFailedAttemptAt`가 24h 이전이면 카운터 리셋.
    - 인증 성공 시 카운터·시작 시각 초기화.
  - **단기 잠금 (5분)**: 5회 연속 실패 시 `failed_attempt_count >= 5` 도달 (윈도우는 `first_failed_attempt_at` 기준 5분). 사용자 잠시 시도 차단. 만료 후 자동 해제.
  - **장기 잠금 (admin 해제까지)**: `failed_attempt_count >= 30` 도달 → admin 보안 알림 + 사용자 세션 강제 만료. **CLIENT-012**(admin only) 호출로 카운터·시각 컬럼을 리셋해야 해제. 별도 sentinel 컬럼 없이 카운터 유지로 잠금 지속.
  - 잠금 중 인증 시도는 단기 잠금 `AUTH_029`, 장기 잠금 `AUTH_030`으로 즉시 거부한다 (카운터 증가 없음).

---

### Access Token (JWT) claims 표준 카탈로그 (정책 G-a)

> **목적**: Access Token = JWT 형식. 매 API 요청 시 서버 인터셉터가 토큰만 검증해 사용자·권한·장치 정보를 즉시 분기 (DB 조회 0). 본 카탈로그는 모든 백엔드·프런트엔드 코드가 동일한 필드명을 사용하도록 표준 정의.
> **변경 영향**: SQL 변경 없음. 데이터 출처는 모두 기존 테이블 컬럼.

#### 표준 claims 11개

| Claim | 타입 | 필수 | 출처 (SQL) | 설명 |
|---|---|---|---|---|
| `sub` | UUID string | ✅ | `user.user_id` | JWT 표준 (subject = 사용자 식별자) |
| `iat` | UNIX timestamp | ✅ | 발급 시각 | JWT 표준 (issued at) |
| `exp` | UNIX timestamp | ✅ | 만료 시각 | JWT 표준 (expiration). Access Token TTL = 15분 |
| `jti` | UUID string | ✅ | 토큰 식별자 (서버 생성) | JWT 표준. denylist 등록·재사용 차단용 |
| `siteId` | string (BIGINT 직렬화) | ✅ | `user.site_id` | 사이트 스코프 검증 |
| `siteCode` | string | ✅ | `site.site_code` (JOIN) | 클라이언트 표시용 (UI에 사이트명 노출) |
| `authority` | string | ✅ | `user.authority` | `admin` / `manager` / `operator` (권한 분기) |
| `employeeNumber` | string | ✅ | `user.employee_number` | 클라이언트 표시·로그용 |
| `name` | string | ✅ | `user.name` | 클라이언트 표시 (한글 이름) |
| `webauthnCredentialId` | string (base64url) | ✅ | `device.webauthn_credential_id` | 4단계 인터셉터에서 device 행 lookup → `device.site_id == JWT.siteId` 검증 (정책 D8) |
| `deviceType` | string | ✅ | `device.device_type` | `MOBILE` / `PC` / `TABLET` (라우트 가드) |
| `groups` | string[] (BIGINT 직렬화 배열) | 옵션 | `user_group.group_id` (JOIN) | 그룹 ID 배열. operator는 길이 ≤1, manager는 다수 가능, admin은 빈 배열 |

#### JWT payload 예시

```json
{
  "sub": "01963f6b-0f0b-7f2c-9b2d-1b5f3e9b1001",
  "iat": 1746748800,
  "exp": 1746749700,
  "jti": "01963f6b-0f0b-7f2c-9b2d-1b5f3e9b9001",
  "siteId": "1",
  "siteCode": "FACTORY01",
  "authority": "manager",
  "employeeNumber": "1001",
  "name": "홍길동",
  "webauthnCredentialId": "Y29tcGxleC1jcmVkZW50aWFsLWlk",
  "deviceType": "PC",
  "groups": ["1", "2"]
}
```

#### 발급 흐름

1. **로그인 성공 시점** (AUTH-002 비밀번호 검증 통과 또는 AUTH-022 WebAuthn 검증 통과)
2. 서버: 위 11개 claims를 `user` + `site` + `device` + `user_group` 조인으로 1회 SELECT
3. JWT payload로 조립 + 서버 비밀키로 HS256 서명
4. 응답 본문 `accessToken` 필드로 전달
5. 클라이언트: `Authorization: Bearer <accessToken>` 헤더로 매 요청 전송

#### 검증 흐름 (매 API 요청)

1. `Authorization` 헤더에서 토큰 추출
2. 서명 검증 (서버 비밀키) — DB 조회 0
3. `exp` 만료 확인 — DB 조회 0
4. `jti` denylist 조회 (Redis, 평소 비어있어 캐시 hit) — DB 조회 0
5. claims 파싱 → `sub`, `siteId`, `authority`, `deviceType`, `webauthnCredentialId`로 권한·라우트 분기 — DB 조회 0
6. **위험 API만 추가 검증**: `webauthnCredentialId` → `device` 행 lookup → `status='APPROVED'` 확인 (4단계 검증)

#### 코드 작성 시 가이드

- 백엔드: `JwtClaims` DTO 클래스의 필드명을 본 카탈로그와 1:1 일치 (camelCase)
- 프런트엔드: 토큰 디코딩 후 `siteCode`/`name`/`authority`/`employeeNumber`를 그대로 UI 표시
- ID 직렬화: BIGINT 컬럼 (siteId, groups[]) 모두 string으로 직렬화 (JSON Number 정밀도 손실 방지)
- groups: admin은 그룹 무관이므로 빈 배열, operator는 0~1개, manager는 1개+
- 토큰 변경 시점: 사용자 권한·그룹·장치 변경 후 다음 refresh 시 새 claims 반영. 즉시 적용이 필요하면 기존 jti를 denylist 등록 후 강제 refresh

---

## 2.2 Site admin (`/api/v1/sites`, `/api/v1/sites/{id}/members`)

사업장 단위 운영 API이다. 1차 MVP는 단일 회사·단일 사이트 가정(정책 user-3-b). 사이트 생성·첫 admin 등록은 운영팀이 **DB seed로 직접 INSERT**. 사이트 관리는 `admin`이 자기 사이트 안에서 수행하고, 사이트 메타 정보 수정은 SITE-025를 사용한다.

구현 상태(2026-05-09): `SiteController`/`SiteService` 1차 구현. 사이트 조회·멤버·그룹·위임·메타 수정 API는 `AuthSessionGuard`를 통해 Bearer JWT, 세션, Access Token denylist, 승인된 WebAuthn 장치 세션, 같은 사이트 장치 여부를 공통 검증한다.

| ID | Method | Path | 설명 | MVP |
| --- | --- | --- | --- | --- |
| SITE-010 | GET | `/api/v1/sites/{siteId}` | 사업장 단건 조회 (자기 사이트 ACTIVE 멤버) | O |
| SITE-011 | GET | `/api/v1/sites/{siteId}/members` | 사업장 구성원 조회 | O |
| SITE-012 | PATCH | `/api/v1/sites/{siteId}/members/{memberId}/role` | 사업장 구성원 역할 변경 (**admin only**, `admin` 임명은 거부 — 위임만) | O |
| SITE-018 | POST | `/api/v1/sites/{siteId}/members` | 사업장 구성원 직접 추가 (**admin only**, manager/worker만 추가, manager는 그룹당 다수 가능) | O |
| SITE-019 | DELETE | `/api/v1/sites/{siteId}/members/{memberId}` | 사업장 구성원 제거 (**admin only**) | O |
| **SITE-020** | POST | `/api/v1/sites/{siteId}/admin-transfer` | **admin 위임** (target 기존 그룹 필요, 현 admin→해당 그룹 manager 자동 강등, target→admin) | O |
| **SITE-021** | POST | `/api/v1/sites/{siteId}/groups` | **그룹 생성** (`admin`) | O |
| **SITE-022** | GET | `/api/v1/sites/{siteId}/groups` | **그룹 목록 조회** | O |
| **SITE-023** | PATCH | `/api/v1/sites/{siteId}/groups/{groupId}` | **그룹 이름·설명 변경** (`admin`) | O |
| **SITE-024** | DELETE | `/api/v1/sites/{siteId}/groups/{groupId}` | **그룹 삭제** (`admin`, `confirmText="DELETE_GROUP"`) | O |
| **SITE-025** | PATCH | `/api/v1/sites/{siteId}` | **사이트 정보 수정** (`admin`, name/address/contactNumber 변경, site_code 불변) | O |

#### `site.site_code` 형식 정책 (참조)
- 타입: `VARCHAR`. 영문 + 숫자 조합 허용 (예: `FACTORY01`, `OMNIKIT2026`).
- **글로벌 UNIQUE** (전체 서비스 범위, 사이트 간 중복 불가). 회사와 사전 합의 후 운영팀이 발급.
- 변경 불가 (UPDATE 금지). 한 번 발급되면 영구 식별자.

### SITE-025 PATCH `/api/v1/sites/{siteId}` (NEW)
- 적용 단계: 1차 MVP (정책 user-B)
- 설명: 사이트 메타 정보(이름·주소·연락처)를 수정한다.
- 권한 규칙:
  - 해당 사이트의 `admin`만 수행 가능.
  - 승인된 WebAuthn 장치 세션과 같은 사이트 장치가 필요하다.
- 요청 (모두 선택 필드, 1개 이상 필수):
```json
{
  "name": "포장 공장 1호점 (이전)",
  "address": "서울특별시 송파구 ...",
  "contactNumber": "02-1234-5678"
}
```
- 처리:
  1. 기존 site row를 SELECT (감사 로그 before 값 캡처)
  2. UPDATE site SET ... WHERE site_id = :siteId
  3. **감사 로그 (정책 user-F)**: `user_log INSERT (log_type='SITE', title='UPDATE', user_id=호출자, severity='INFO', content={"before": {...변경 전 컬럼...}, "after": {...변경 후 컬럼...}})` — 변경된 컬럼만 diff 기록
- 비고:
  - `site_code`는 변경 불가 (요청에 포함되어도 무시 또는 `SITE_010` 거부)
  - 1개 컬럼만 변경해도 OK
- 응답: 갱신된 site 정보 (`siteId`, `siteCode`, `name`, `address`, `contactNumber`, `updatedAt`)
- 에러: `SITE_003` 사이트 없음, `AUTH_009` admin 권한 부족, `SITE_010` site_code 변경 시도. 모든 수정 필드가 누락된 경우 일반 400 (Bad Request).

### SITE-010 GET `/api/v1/sites/{siteId}`
- 권한 규칙:
  - 해당 사이트의 ACTIVE 멤버(`admin`/`manager`/`operator`) 누구나 조회 가능 (`user.site_id=:siteId AND user.status='ACTIVE'`).
  - 승인된 WebAuthn 장치 세션과 같은 사이트 장치가 필요하다.
- 응답: `siteId`, `siteCode`, `name`, `address`, `contactNumber`, `createdAt`, `memberCount`(user 조인), `groupCount`(group 조인).
- 에러: `SITE_003` 사이트 없음 또는 멤버 아님.

### SITE-011 GET `/api/v1/sites/{siteId}/members`
- 권한 규칙:
  - 해당 사이트의 ACTIVE 멤버 누구나 조회 가능.
  - 승인된 WebAuthn 장치 세션과 같은 사이트 장치가 필요하다.
- 데이터 출처: `user WHERE site_id=:siteId` + `user_group` 조인 (siteMembers 테이블 없음).
- 응답: `items[]` 각 항목 — `userId`, `employeeNumber`, `name`, `authority`(admin/manager/operator), `status`(ACTIVE/INACTIVE/DELETED), `groups[]`(`{groupId, groupName}` 배열, 정책 user-D — admin은 0개, manager는 1+개, operator는 0~1개), `createdAt`.
- 비고: WS-016 멤버 테이블과 admin 위임 대상 선택의 기준 데이터.

### SITE-012 PATCH `/api/v1/sites/{siteId}/members/{userId}/authority`
- 권한 규칙 (정책 user-C 적용):
  - 해당 사이트의 `admin`만 수행 가능 (operator → manager 승급 = admin 허가 필수).
  - 승인된 WebAuthn 장치 세션과 같은 사이트 장치가 필요하다.
- 요청: `authority` (`manager` / `operator`), `groupIds[]`
- **D 정책: 그룹 매핑 가드**:
  - `authority='operator'` 강등: `groupIds[]` 길이 0 또는 1 (operator는 **최대 1개 그룹**)
  - `authority='manager'` 승급: `groupIds[]` 길이 1 이상 필수 (manager는 **다수 그룹 가능**)
- 처리: `user.authority` UPDATE + `user_group` 테이블 재구성 (기존 행 DELETE 후 새 groupIds[]에 대해 INSERT). manager → operator 강등 시 user_group 1개만 남기고 나머지 정리.
- 비고: `admin` 임명은 거부한다. admin 변경은 `SITE-020` 위임 API만 사용한다.
- 에러: `SITE_003` user 없음, `SITE_006` admin 임명 시도, `SITE_008` 그룹 없음 또는 필수 그룹 누락, `SITE_009` operator 다중 그룹 매핑 시도, `SITE_005` 기존 admin 직접 변경 시도.

### SITE-018 POST `/api/v1/sites/{siteId}/members`
- 권한 규칙 (정책 user-C 적용):
  - **admin**: 모든 멤버 추가 (역할 `manager` 또는 `operator`) + 사이트 내 모든 그룹에 추가 가능
  - **manager**: 본인이 속한 그룹에 한해 `authority='operator'` 사용자만 추가 가능. `authority='manager'` 임명은 거부 (`AUTH_009`)
  - operator: 진입 차단 (`AUTH_009`)
  - **`authority='admin'`은 거부**(`SITE_006`) — 위임(`SITE-020`)만 가능
  - 승인된 WebAuthn 장치 세션과 같은 사이트 장치가 필요하다.
- 사용 시맨틱: 본 API는 **이미 회원가입(AUTH-001)된 사용자**의 권한·그룹을 부여하는 용도. 신규 사용자 생성은 AUTH-001에서 처리.
- 요청: `userId` (필수, AUTH-001 가입 완료 사용자), `authority` (`manager` / `operator`), `groupIds[]`
- **D 정책: 그룹 매핑 가드**:
  - `authority='operator'`: `groupIds[]` 길이 0 또는 1 (operator는 **최대 1개 그룹**만 가능). 1보다 크면 `SITE_009` 거부
  - `authority='manager'`: `groupIds[]` 길이 1 이상 필수 (manager는 **다수 그룹 가능**)
- 처리: `user.authority` UPDATE + `user_group` INSERT (groupIds[] 각 행). 기존 user_group 행이 있으면 호출자 권한에 따라 처리 (manager는 본인 그룹만 추가/제거 가능, admin은 전체 가능). **그룹당 manager 다수 허용** (인원 제한 해제 — `SITE_007` 폐기).
- 응답: 갱신된 사용자 정보 (`userId`, `authority`, `status`, `groups[]`).
- 에러: `SITE_004` 이미 admin/manager/operator 권한 보유, `SITE_006` admin 임명 시도, `SITE_008` 그룹 없음, `SITE_009` operator 다중 그룹 매핑 시도, `AUTH_002` userId 미존재, `AUTH_009` manager가 본인 그룹 외 추가 시도 또는 manager가 manager 임명 시도.

### SITE-019 DELETE `/api/v1/sites/{siteId}/members/{userId}`
- 권한 규칙 (2026-05-01 구현):
  - **admin only**: 모든 멤버 제거(`manager`/`operator`). 권한 부여 단일 책임에 따라 멤버 제거도 admin 전용.
  - manager / operator: 진입 차단 (`AUTH_009`).
  - 승인된 WebAuthn 장치 세션과 같은 사이트 장치가 필요하다.
- **admin 비활성화 차단 (정책 7-b 위임 강제)**:
  - target의 `user.authority='admin'`이면 무조건 `SITE_005`로 거부.
  - 메시지: "admin은 SITE-019로 비활성화할 수 없습니다. SITE-020 (admin 위임)으로 다른 사용자에게 admin 권한을 먼저 넘긴 뒤(본인은 자동으로 manager 강등) 다시 시도하세요."
  - 결과: 사이트는 항상 최소 1명의 ACTIVE admin을 보장 (admin이 0명이 되어 사이트 운영 마비되는 시나리오 원천 차단).
- 처리 (정책 user-2-d soft delete, target이 manager/operator인 경우):
  1. `user.status` UPDATE → `'INACTIVE'` (퇴사) 또는 `'DELETED'` (영구 차단). 물리 DELETE 안 함.
  2. `user_group` 행 모두 DELETE (그룹 매핑 해제).
  3. `login_session` 모든 행 `revoked_at`/`revoked_reason='MEMBER_REMOVED'` UPDATE (강제 로그아웃).
  4. `user_log INSERT (log_type='USER', title='SITE_MEMBER_REMOVE', user_id=호출자, content={"targetUserId":..., "newStatus":...})`.
- 비고: `user_log`/`recipe_log`의 user_id FK는 그대로 유지 — 이력 추적성 보존.
- 에러: `SITE_005` admin 비활성화 시도 (위임 강제), `SITE_003` user 없음 또는 다른 사이트 사용자.

### SITE-020 POST `/api/v1/sites/{siteId}/admin-transfer`
- 권한 규칙:
  - 현 `admin`만 호출 가능.
  - 승인된 WebAuthn 장치 세션과 같은 사이트 장치가 필요하다.
- 요청:
```json
{
  "targetUserId": "01963f6b-...",
  "fallbackGroupIds": ["1"],
  "confirmText": "TRANSFER_ADMIN"
}
```
- `fallbackGroupIds`: 호출자(이전 admin)가 강등 후 매핑될 manager 그룹들. 최소 1개 필수.
- 처리(트랜잭션):
  1. 호출자 = 현 `admin` 확인
  2. 승인된 장치 세션과 같은 사이트 장치 확인
  3. target = 같은 사이트 ACTIVE 사용자 확인 (`user.site_id=:siteId AND user.status='ACTIVE'`)
  4. target의 `user.authority`을 `'admin'`으로 변경 + target의 모든 `user_group` 행 DELETE (admin은 그룹 무관)
  5. 호출자 본인의 `user.authority`을 `'manager'`로 자동 강등 + `user_group` INSERT (`fallbackGroupIds[]`)
  6. **이전 admin의 MFA 자동 정리** — `mfa_factor`/`mfa_recovery_code`를 모두 삭제하고 `user_log INSERT (log_type='MFA', title='DEACTIVATE_ON_DEMOTION', severity='INFO')`을 기록한다.
  7. `user_log INSERT (log_type='USER', title='ADMIN_TRANSFER', severity='WARN')` 기록 (actor·target·시각은 content JSON)
- 응답: 새 admin 정보 (`userId`, `employeeNumber`, `authority='admin'`) + 이전 admin 강등 정보 (`userId`, `authority='manager'`, `groups[]`).
- 에러: `SITE_003` target 미존재, `SITE_008` fallbackGroupIds 미지정/그룹 없음, `SEC_001` confirmText 불일치, `AUTH_009` 호출자가 admin 아님.

### SITE-021 POST `/api/v1/sites/{siteId}/groups`
- 권한 규칙:
  - 해당 사이트의 `admin`만 호출 가능.
  - 승인된 WebAuthn 장치 세션과 같은 사이트 장치가 필요하다.
- 요청: `name` (필수, 사이트 내 unique), `description` (선택)
- 응답: 생성된 `group` (`groupId`, `siteId`, `name`, `description`, `createdAt`). 생성자 추적은 `user_log INSERT (log_type='GROUP', title='CREATE', content={"groupId":...})`로 기록 (정책 user-4-b).
- 에러: `SITE_004` 중복 이름(또는 별도 코드), `AUTH_009` 권한 부족.

### SITE-022 GET `/api/v1/sites/{siteId}/groups`
- 권한 규칙:
  - 사이트 활성 멤버 누구나(admin/manager/operator).
  - 승인된 WebAuthn 장치 세션과 같은 사이트 장치가 필요하다.
- 응답: `items[]` (각 group 정보 + `managerCount`, `workerCount`)

### SITE-023 PATCH `/api/v1/sites/{siteId}/groups/{groupId}`
- 권한 규칙:
  - `admin`만.
  - 승인된 WebAuthn 장치 세션과 같은 사이트 장치가 필요하다.
- 요청: `name` (선택), `description` (선택)
- 에러: `SITE_008` 그룹 없음.

### SITE-024 DELETE `/api/v1/sites/{siteId}/groups/{groupId}`
- 권한 규칙:
  - `admin`만. `confirmText="DELETE_GROUP"` 필수.
  - 승인된 WebAuthn 장치 세션과 같은 사이트 장치가 필요하다.
- 처리: 그룹에 멤버·로봇·공지 대상 참조가 남아 있으면 삭제를 거부한다. 삭제 전 멤버/로봇을 다른 그룹으로 이동하거나 그룹 참조를 해제해야 한다.
- 에러: `SITE_008` 그룹 없음, `SITE_004` 그룹 참조 남음.

---

## 3. Dashboard (`/dashboard`)

| API ID | Method | URI | 설명 | 인증 |
| --- | --- | --- | --- | --- |
| DASH-001 | GET | `/dashboard/summary` | 대시보드 요약 조회 | O |

### DASH-001 GET `/dashboard/summary`
- 권한 규칙:
  - `admin`, `manager`, `operator`가 자기 사업장 범위에서 조회할 수 있다.
  - `manager`는 본인 그룹 로봇/작업 요약만, `operator`는 본인에게 허용된 로봇/작업 요약만 응답에 포함된다.
  - 플랫폼 단위 헬스 조회(`/server/sites/health`)는 1차 MVP에서 제공하지 않는다.
- 응답 필드:
  - `robots`
  - `selectedRobotId`
  - `currentRobotStatus`
  - `currentExecution`
  - `recentLogs`: 1차 MVP에서 표시하는 최근 작업/장비 로그 요약
  - `recentAlerts`: 2차 MVP 이후 표시하는 최근 오류/경고/유지보수 알림 요약

```json
// Response
{
  "success": true,
  "data": {
    "selectedRobotId": "01963f6b-0f0b-7f2c-9b2d-1b5f3e9b2001",
    "robots": [
      {
        "robotId": "01963f6b-0f0b-7f2c-9b2d-1b5f3e9b2001",
        "name": "포장 로봇 1호기",
        "robotModelId": "01963f6b-0f0b-7f2c-9b2d-1b5f3e9b2101",
        "modelName": "UR5e",
        "robotStatus": "CONNECTED",
        "mqttStatus": "CONNECTED"
      }
    ],
    "currentRobotStatus": {
      "robotId": "01963f6b-0f0b-7f2c-9b2d-1b5f3e9b2001",
      "robotStatus": "CONNECTED",
      "gripperStatus": "OPEN",
      "currentJobId": null,
      "updatedAt": "2026-04-16T09:10:00+09:00"
    },
    "currentExecution": {
      "executionId": "01963f6b-0f0b-7f2c-9b2d-1b5f3e9b3001",
      "robotId": "01963f6b-0f0b-7f2c-9b2d-1b5f3e9b2001",
      "robotName": "포장 로봇 1호기",
      "jobId": "01963f6b-0f0b-7f2c-9b2d-1b5f3e9b4001",
      "jobName": "포장 시나리오 A",
      "status": "RUNNING",
      "startedAt": "2026-04-16T09:08:00+09:00"
    },
    "recentLogs": [
      {
        "logType": "ROBOT_STATUS",
        "message": "포장 로봇 1호기 MQTT 연결 상태가 CONNECTED로 갱신되었습니다.",
        "createdAt": "2026-04-16T09:10:00+09:00"
      }
    ],
    "recentAlerts": []
  },
  "error": null
}
```

- 비고:
  - 1차 MVP에서는 `recentLogs`를 통해 최근 작업/장비 상태 로그를 단순 표시한다.
  - `recentAlerts`는 2차 MVP의 알림 기능이 활성화된 이후 오류/경고/유지보수 알림 요약으로 사용한다.

---

## 4. Robots (`/robots`)

| API ID | Method | URI | 설명 | 인증 |
| --- | --- | --- | --- | --- |
| ROBOT-001 | GET | `/robots` | 사용자 소속 로봇 목록 조회 | O |
| ROBOT-002 | GET | `/robots/{robotId}` | 로봇 상세 조회 | O |
| ROBOT-003 | GET | `/robots/{robotId}/status` | 로봇 최신 상태 조회 | O |
| ROBOT-004 | POST | `/robots/{robotId}/commands` | 로봇 제어 명령 실행 | O |
| ROBOT-005 | POST | `/robots/{robotId}/gripper/commands` | 그리퍼 제어 명령 실행 | O |
| ROBOT-006 | POST | `/robots/{robotId}/stop` | 로봇의 현재 작업 중단 | O |
| ~~ROBOT-007~~ | ~~POST~~ | ~~`/robots`~~ | **폐기** (1차 MVP SQL에 user-robot 매핑 없음. 등록은 ROBOT-010 단일화) | — |
| ROBOT-008 | PUT | `/robots/{robotId}` | 로봇 수정 | O |
| ROBOT-009 | DELETE | `/robots/{robotId}` | 로봇 삭제 | O |
| ROBOT-010 | POST | `/admin/robots` | 서버 DB 로봇 마스터 등록 | O |
| ROBOT-011 | PUT | `/admin/robots/{robotId}` | 서버 DB 로봇 마스터 수정 | O |
| ROBOT-012 | POST | `/robots/batch/commands` | 선택 로봇 일괄 제어 명령 실행 | O |
| ROBOT-013 | POST | `/robots/batch/stop` | 선택 로봇 일괄 중단 | O |
| ROBOT-014 | POST | `/admin/robots/simulated` | 시뮬레이션용 가상 로봇 등록 | O |
| ROBOT-015 | POST | `/robots/{robotId}/free-drive/enable` | Free Drive(수동 가이드) 모드 활성 | O |
| ROBOT-016 | POST | `/robots/{robotId}/free-drive/disable` | Free Drive 모드 비활성 | O |
| ROBOT-017 | GET | `/robots/{robotId}/free-drive` | Free Drive 상태 조회 | O |
| ROBOT-018 | POST | `/robots/{robotId}/maintenance/enter` | 로봇 MAINTENANCE 진입 | O |
| ROBOT-019 | POST | `/robots/{robotId}/maintenance/exit` | 로봇 MAINTENANCE 종료 (IDLE 복귀) | O |
| SAFETY-001 | GET | `/robots/{robotId}/safety-limits` | 안전 가동 범위 목록 조회 | O |
| SAFETY-002 | POST | `/robots/{robotId}/safety-limits` | 안전 가동 범위 등록 | O |
| SAFETY-003 | GET | `/safety-limits/{limitId}` | 안전 가동 범위 상세 조회 | O |
| SAFETY-004 | PUT | `/safety-limits/{limitId}` | 안전 가동 범위 수정 | O |
| SAFETY-005 | PATCH | `/safety-limits/{limitId}/enable` | 안전 가동 범위 활성화 | O |
| SAFETY-006 | PATCH | `/safety-limits/{limitId}/disable` | 안전 가동 범위 비활성화 | O |
| SAFETY-007 | DELETE | `/safety-limits/{limitId}` | 안전 가동 범위 삭제 | O |
| PRESET-001 | GET | `/robots/{robotId}/preset-positions` | 프리셋 위치 목록 조회 | O |
| PRESET-002 | POST | `/robots/{robotId}/preset-positions` | 프리셋 위치 등록 | O |
| PRESET-003 | GET | `/preset-positions/{presetId}` | 프리셋 위치 상세 조회 | O |
| PRESET-004 | PUT | `/preset-positions/{presetId}` | 프리셋 위치 수정 | O |
| PRESET-005 | DELETE | `/preset-positions/{presetId}` | 프리셋 위치 삭제 | O |
| PRESET-006 | POST | `/preset-positions/{presetId}/recall` | 프리셋 위치로 빠른 복귀 | O |
| PRESET-007 | POST | `/robots/{robotId}/preset-positions/{presetId}/teach` | 현재 자세를 프리셋에 덮어쓰기 | O |
| IO-001 | GET | `/robots/{robotId}/io` | 로봇 I/O 신호 조회 | O |
| IO-002 | PATCH | `/robots/{robotId}/io/{signalId}` | 로봇 출력 I/O 제어 | O |
| IO-003 | POST | `/admin/robots/{robotId}/io-signals` | 로봇 I/O 신호 등록 | O |
| IO-004 | PUT | `/admin/io-signals/{signalId}` | 로봇 I/O 신호 수정 | O |
| IO-005 | DELETE | `/admin/io-signals/{signalId}` | 로봇 I/O 신호 삭제 | O |
| DEVICE-001 | GET | `/admin/external-devices` | 외부 장비 목록 조회 | O |
| DEVICE-002 | POST | `/admin/external-devices` | 외부 장비 등록 | O |
| DEVICE-003 | PUT | `/admin/external-devices/{deviceId}` | 외부 장비 수정 | O |
| DEVICE-004 | DELETE | `/admin/external-devices/{deviceId}` | 외부 장비 삭제 | O |
| IO-MAP-001 | POST | `/admin/io-mappings` | I/O 매핑 등록 | O |
| IO-MAP-002 | PUT | `/admin/io-mappings/{mappingId}` | I/O 매핑 수정 | O |
| IO-MAP-003 | DELETE | `/admin/io-mappings/{mappingId}` | I/O 매핑 삭제 | O |
| MODEL-001 | GET | `/robot-models` | 로봇 모델 목록 조회 | O |
| MODEL-002 | GET | `/robot-models/{robotModelId}` | 로봇 모델 상세 조회 | O |
| MODEL-003 | POST | `/admin/robot-models` | 로봇 모델 등록 | O |
| MODEL-004 | PUT | `/admin/robot-models/{robotModelId}` | 로봇 모델 수정 | O |
| MODEL-005 | DELETE | `/admin/robot-models/{robotModelId}` | 로봇 모델 삭제 | O |
| GRIPPER-MODEL-001 | GET | `/gripper-models` | 그리퍼 모델 목록 조회 | O |
| GRIPPER-MODEL-002 | GET | `/gripper-models/{gripperModelId}` | 그리퍼 모델 상세 조회 | O |
| GRIPPER-MODEL-003 | POST | `/admin/gripper-models` | 그리퍼 모델 등록 | O |
| GRIPPER-MODEL-004 | PUT | `/admin/gripper-models/{gripperModelId}` | 그리퍼 모델 수정 | O |
| GRIPPER-MODEL-005 | DELETE | `/admin/gripper-models/{gripperModelId}` | 그리퍼 모델 삭제 | O |
| GRIPPER-001 | GET | `/grippers` | 사이트 풀 그리퍼 목록 조회 | O |
| GRIPPER-002 | GET | `/grippers/{gripperId}` | 그리퍼 상세 조회 | O |
| GRIPPER-003 | POST | `/admin/grippers` | 그리퍼 등록 (사이트 풀) | O |
| GRIPPER-004 | PUT | `/admin/grippers/{gripperId}` | 그리퍼 수정 | O |
| GRIPPER-005 | DELETE | `/admin/grippers/{gripperId}` | 그리퍼 삭제 (soft-delete) | O |
| GRIPPER-006 | POST | `/admin/grippers/simulated` | 시뮬레이션용 가상 그리퍼 등록 | O |
| GRIPPER-007 | POST | `/robots/{robotId}/gripper-attach` | 로봇에 그리퍼 부착 | O |
| GRIPPER-008 | POST | `/robots/{robotId}/gripper-detach` | 로봇에서 그리퍼 탈착 | O |
| GRIPPER-009 | GET | `/grippers/{gripperId}/status` | 그리퍼 연결 상태 단독 조회 | O |
| FEATURE-001 | GET | `/robot-features` | 로봇 기능 목록 조회 | O |
| FEATURE-002 | POST | `/admin/robot-features` | 로봇 기능 등록 | O |
| FEATURE-003 | PUT | `/admin/robot-features/{robotFeatureId}` | 로봇 기능 수정 | O |
| FEATURE-004 | DELETE | `/admin/robot-features/{robotFeatureId}` | 로봇 기능 삭제 | O |
| MODEL-FEATURE-001 | PUT | `/admin/robot-models/{robotModelId}/features` | 모델별 사용 가능 기능 일괄 수정 | O |

### ROBOT-001 GET `/robots`
- 설명: 사용자 소속 그룹의 로봇 목록을 조회한다.
- 권한 규칙:
  - `admin`: 사이트 범위 모든 로봇.
  - `manager`: 본인 그룹 로봇.
  - `operator`: 본인 그룹 로봇.
- 쿼리 파라미터:
  - `operationStatus`: `IDLE`/`RUNNING`/`PAUSED`/`STOPPED`/`ERROR`/`MAINTENANCE` 중 하나 (선택)
  - `connectionStatus`: `CONNECTED`/`DISCONNECTED` (선택, `robot_status.connection_status` BOOLEAN 매핑)
  - `groupId`: 특정 그룹으로 필터 (선택, admin만 의미)
  - `keyword`: `name` 또는 `serial_number` 부분 일치 (선택)
  - `includeDeleted`: bool, admin 전용, default `false`
  - `page`, `size`: §1 공통 페이지 규약
- 응답 필드 (SQL `robot` + `robot_status` + `robot_model` JOIN):
  - `robotId` (BIGINT)
  - `groupId`
  - `robotModelId`
  - `model`: `{ "manufacturer", "modelName" }` (JOIN, 표시용)
  - `name`
  - `serialNumber`
  - `mqttTopic`
  - `firmwareVersion`
  - `installedAt`
  - `lastMaintenanceAt`
  - `connectionStatus`: `CONNECTED`/`DISCONNECTED` (`robot_status.connection_status` 변환)
  - `operationStatus`: `IDLE`/`RUNNING`/`PAUSED`/`STOPPED`/`ERROR`/`MAINTENANCE`
  - `statusUpdatedAt` (`robot_status.updated_at`)
  - `deletedAt` (`includeDeleted=true` 시에만 의미)

```json
// Response
{
  "success": true,
  "data": {
    "items": [
      {
        "robotId": 12,
        "groupId": 3,
        "robotModelId": 1,
        "model": { "manufacturer": "Universal Robots", "modelName": "UR5e" },
        "name": "포장 로봇 1호기",
        "serialNumber": "UR-001",
        "mqttTopic": "factory01/robots/12",
        "firmwareVersion": "5.12.3",
        "installedAt": "2026-03-01T00:00:00Z",
        "lastMaintenanceAt": "2026-05-01T10:00:00Z",
        "connectionStatus": "CONNECTED",
        "operationStatus": "IDLE",
        "statusUpdatedAt": "2026-05-11T09:10:00Z",
        "deletedAt": null
      }
    ],
    "page": 0,
    "size": 20,
    "totalElements": 1,
    "totalPages": 1
  },
  "error": null
}
```

### ROBOT-002 GET `/robots/{robotId}`
- 설명: 단일 로봇의 상세 정보 + 현재 상태 + 모델 사양을 조회한다.
- 권한 규칙: ROBOT-001과 동일 스코프.
- 응답 필드 (ROBOT-001 응답 + 추가):
  - ROBOT-001의 모든 필드
  - `createdAt`, `updatedAt` (`robot.created_at`, `robot.updated_at`)
  - `modelDetail`: `robot_model` 전체 사양 (`payloadKg`, `maxTcpSpeedMmS`, `maxTcpAccelerationMmS2`, `model3dPath` 등) — 명령 검증·표시용
  - `attachedGripper` (nullable): 현재 부착된 그리퍼 요약 (`robot_status.robot_gripper_assignment_id` → assignment → gripper JOIN, `work_type=true`일 때만)
    - `gripperId`, `serialNumber`, `model: { manufacturer, modelName }`
- 에러:
  - `ROBOT_001` 대상 없음 (soft-delete 포함 / 스코프 외)

### ROBOT-003 GET `/robots/{robotId}/status`
- 설명: 로봇의 현재 상태와 부착된 그리퍼 상태를 가볍게 조회한다. 대시보드·실시간 카드용 폴링 엔드포인트.
- 권한 규칙: ROBOT-001과 동일 스코프.
- 처리:
  - `robot_status` 1:1 조회
  - 부착된 그리퍼가 있으면(`robot_gripper_assignment_id` → `work_type=true`) `gripper` + `gripper_status` JOIN
- 응답 필드 (SQL `robot_status` 컬럼 1:1):
  - `robotId`
  - `connectionStatus`: `CONNECTED`/`DISCONNECTED` (`robot_status.connection_status` BOOLEAN 변환)
  - `operationStatus`: `IDLE`/`RUNNING`/`PAUSED`/`STOPPED`/`ERROR`/`MAINTENANCE`
  - `updatedAt` (`robot_status.updated_at`)
  - `updatedBy`: `{ "userId", "name" }` (`robot_status.user_id` JOIN, nullable — 시스템 갱신 시 null)
  - `attachedGripper` (nullable): 현재 부착된 그리퍼가 있을 때만
    - `gripperId`
    - `serialNumber`
    - `connectionStatus`: `CONNECTED`/`DISCONNECTED` (`gripper_status.connection_status` 변환)
    - `assignmentId`: `robot_status.robot_gripper_assignment_id` (이력 추적용)

```json
// Response
{
  "success": true,
  "data": {
    "robotId": 12,
    "connectionStatus": "CONNECTED",
    "operationStatus": "IDLE",
    "updatedAt": "2026-05-11T09:32:00Z",
    "updatedBy": { "userId": "0196...", "name": "FACTORY01-1001" },
    "attachedGripper": {
      "gripperId": 101,
      "serialNumber": "RBQ-2F85-0001",
      "connectionStatus": "CONNECTED",
      "assignmentId": 5001
    }
  },
  "error": null
}
```

- 비고:
  - 1차 MVP 기준 `robot_status` 컬럼이 매우 단순(`connection_status`, `operation_status`, `robot_gripper_assignment_id`, `updated_at`, `user_id`). 좌표/조인트각/CPU·메모리·실행중 작업 ID 등 풍부 상태는 1차 MVP 제외. 후속 도입 시 별도 컬럼 신설 + 본 응답 확장.
  - Free Drive 활성 정보는 1차 MVP `robot_status`에 컬럼이 없어 본 응답에서 제외. ROBOT-017 (`GET /robots/{robotId}/free-drive`)이 별도 도메인 책임 (현재 명세상 SQL 정합화 보류 항목).
- 에러:
  - `AUTH_001`, `ROBOT_001` (대상 없음 / 스코프 외)

### ROBOT-004 POST `/robots/{robotId}/commands`

```json
// Request
{
  "commandType": "MOVE_HOME",
  "parameters": {
    "speed": 0.5
  }
}
```

- 허용 명령 예: `START`, `STOP`, `MOVE_HOME`, `PAUSE`, `RESUME`, `EMERGENCY_STOP`
- 요청자는 인증 정보에서 서버가 식별한다.
- 서버는 실행 전 해당 로봇의 `robotModelId`로 사용 가능 기능을 조회하고, 모델이 지원하지 않는 명령이면 `ROBOT_002`로 거부한다.
- 안전 한계 검증: 1차 MVP는 SAFETY 도메인 미존재로 모델 spec(`robot_model.max_tcp_speed_mm_s`, `max_tcp_acceleration_mm_s2`, `payload_kg`) 기반 기본 검증만 수행. 위반 시 `ROBOT_002`로 거부. (2차 MVP에서 `robot_safety_limit` 테이블 + 평가 흐름 도입 검토)
- Free Drive 활성 중에는 일반 제어 명령을 모두 `ROBOT_010`으로 거부한다.
- `Idempotency-Key` 헤더를 필수로 요구하며 (`idempotencyKeys.scope=ROBOT_COMMAND`), 같은 키와 같은 요청 본문은 저장된 최초 응답을 반환한다.
- 사용자/로봇/IP 기준 rate limit을 적용하고, 차단 또는 중복 요청은 `user_log`에 기록한다.

### ROBOT-005 POST `/robots/{robotId}/gripper/commands`

```json
// Request — 그리퍼 하드웨어는 파라미터값만으로 동작. 명령 라벨(OPEN/CLOSE/HOLD/STOP)은 사용하지 않는다.
{
  "width": 20,
  "force": 40,
  "speed": 50
}
```

- 요청자는 인증 정보에서 서버가 식별한다.
- 해당 로봇 모델에 `GRIPPER_CONTROL` 기능이 활성화되어 있지 않으면 `ROBOT_002`로 거부한다.
- **명령 대상 그리퍼는 `robot_status.robot_gripper_assignment_id`로 식별한다.** NULL(그리퍼 미부착) 또는 해당 assignment의 `work_type=false`(탈착 상태)면 `ROBOT_013 GRIPPER_NOT_ATTACHED`로 거부한다.
- 파라미터 범위는 부착된 그리퍼의 `gripper_model` 활성 한계(`stroke_mm`, `grip_force_min_n`/`grip_force_max_n`, `grip_speed_min_mm_s`/`grip_speed_max_mm_s`)로 검증한다. 범위 초과 시 `ROBOT_002`로 거부한다.
- 안전 한계 검증: 1차 MVP는 SAFETY 도메인 미존재로 부착된 `gripper_model` 한계만 검증. (TCP force 등 추가 안전 평가는 2차 MVP에서 `robot_safety_limit` 테이블 도입 시 적용)
- Free Drive 활성 중에는 `ROBOT_010`으로 거부한다.
- `Idempotency-Key` 헤더를 필수로 요구하며 (`idempotencyKeys.scope=GRIPPER_COMMAND`), 같은 키와 다른 요청 본문이 들어오면 중복 오류로 거부한다.
- 사용자/로봇/IP 기준 rate limit을 적용한다.

### ROBOT-006 POST `/robots/{robotId}/stop`
- 설명: 특정 로봇이 현재 수행 중인 작업을 중단
- 권한 규칙 (2026-04-30 개편):
  - `admin`: 사이트 범위 모든 로봇 정지 가능.
  - `manager`: 본인 그룹 범위 정지 가능.
  - `operator`: **본인이 진행 중인 작업이 실행되는 로봇만** 정지 가능. 다른 operator의 작업·다른 로봇은 거부 (`AUTH_009`).
  - 그룹/사이트 단위 즉시 정지가 필요한 경우에는 `ROBOT-013`의 `EMERGENCY_STOP` 성격 요청을 사용한다 (operator도 본인 진행 작업의 로봇 한정으로 비상정지 가능 — 안전 정책).
- `Idempotency-Key` 헤더를 필수로 요구한다 (`scope=ROBOT_STOP`).
- `confirmText: "STOP_ROBOT"` 필수 (단일/배치 stop 모두 2차 확인을 요구하도록 통일).
- 비상정지/중단 명령은 감사 로그에 반드시 기록한다.
- Stop은 안전 보장 명령이므로 모든 사전 검증을 우회한다 (즉시 정지 우선).
- Free Drive 활성 중에도 stop은 허용된다(Free Drive 자동 해제 + 정지).

```json
// Request
{ "confirmText": "STOP_ROBOT", "reason": "현장 안전 점검" }
```

- 응답 필드:
  - `robotRecipeId` (= `robot_recipe.robot_recipe_id`, 실행 중이던 할당 ID. 실행 없으면 null)
  - `robotId`
  - `robotName`
  - `recipeId` (= `recipe.recipe_id`)
  - `recipeName`
  - `status` (마지막 `recipe_log.status` — STOPPED)
  - `stoppedAt`

- 비고:
  - `robotId`는 Path Variable로 전달한다.
  - 요청자는 인증 정보에서 서버가 식별한다.
  - 현재 로봇에 실행 중 작업이 없으면 `409 CONFLICT`(`ROBOT_003`)로 응답한다(`404`는 사용하지 않음).

### ROBOT-012 POST `/robots/batch/commands`
- 설명: 선택한 여러 로봇에 안전한 범위의 공통 명령을 일괄 전달한다.
- 허용 명령 예: `MOVE_HOME`, `START_JOB`, `STOP`, `EMERGENCY_STOP`
- 제외 명령: X/Y/Z 방향 이동, 조그, 수동 자세 미세 조정처럼 충돌 위험이 큰 명령은 단일 로봇 API만 사용한다.
- `Idempotency-Key` 헤더를 필수로 요구한다 (`idempotencyKeys.scope=ROBOT_COMMAND`).
- 서버는 로봇별 소유권, 연결 상태, E-Stop 상태, 모델 기능 지원 여부, 현재 실행 가능 여부를 개별 검증한다.
- 일부 로봇이 실패해도 전체 요청을 숨기지 않고 로봇별 결과를 반환한다.

```json
// Request
{
  "robotIds": [12, 13],
  "commandType": "MOVE_HOME",
  "parameters": { "speed": 0.5 },
  "confirmText": "BATCH_COMMAND"
}
```

```json
// Response
{
  "success": true,
  "data": {
    "batchRequestId": "0196...batchUuid",
    "results": [
      {
        "robotId": 12,
        "robotName": "포장 로봇 1호기",
        "accepted": true,
        "status": "QUEUED",
        "message": "명령이 접수되었습니다."
      },
      {
        "robotId": 13,
        "robotName": "포장 로봇 2호기",
        "accepted": false,
        "status": "REJECTED",
        "message": "로봇이 연결 해제 상태입니다."
      }
    ]
  },
  "error": null
}
```

### ROBOT-013 POST `/robots/batch/stop`
- 설명: 선택한 여러 로봇의 현재 작업을 일괄 중단한다.
- 권한 규칙:
  - `admin`, `manager`만 수행할 수 있다.
  - `admin`은 사이트 전체 또는 선택 로봇, `manager`는 본인 그룹 로봇에 한해 비상정지를 수행할 수 있다.
  - `operator`는 조회만 가능하며 배치 정지/비상정지를 수행하지 않는다.
  - `operator`는 작업 실행자로서 자기 작업의 일반 정지는 `ROBOT-006` 또는 실행 중지 API를 사용한다.
- `Idempotency-Key` 헤더를 필수로 요구한다 (`idempotencyKeys.scope=ROBOT_STOP`).
- E-Stop 성격의 중단 요청은 감사 로그에 로봇별로 기록한다.

```json
// Request
{
  "robotIds": [12, 13],
  "reason": "작업 라인 변경",
  "confirmText": "STOP_SELECTED_ROBOTS"
}
```

```json
// Response
{
  "success": true,
  "data": {
    "results": [
      { "robotId": 12, "stopped": true, "executionId": "0196...execUuid" }
    ]
  },
  "error": null
}
```

### ~~ROBOT-007 POST `/robots`~~
> **폐기 (1차 MVP, 2026-05-11)**. SQL `robot` 테이블에 `user_id` 또는 user-robot 매핑이 없음 — 로봇은 `group_id`로만 그룹에 귀속되는 풀 모델. "사용자 계정에 로봇 연결" 개념이 1차 MVP 모델과 부적합.
>
> **대체**: 로봇 등록은 `ROBOT-010 POST /admin/robots` (admin이 그룹·시리얼·모델 지정해 등록)로 단일화. 시뮬레이션 등록은 `ROBOT-014 POST /admin/robots/simulated`.

### ROBOT-008 PUT `/robots/{robotId}`
- 설명: 일반 사용자 영역에서 로봇 표시명을 수정한다. 장비 메타(시리얼·모델·firmware 등) 변경은 admin 전용 ROBOT-011에서 처리.
- 권한 규칙:
  - `admin`: 자기 사이트 로봇.
  - `manager`: 본인 그룹 로봇.
  - `operator`: 권한 없음 (`AUTH_009`).
- 수정 가능 필드 (SQL `robot` 컬럼 중 비파괴 수정 가능 항목):
  - `name`
- 불변 필드: `serialNumber`, `robotModelId`, `groupId`, `mqttTopic`, `firmwareVersion` 등 → ROBOT-011에서 처리.

```json
// Request
{ "name": "포장 로봇 1호기" }
```

```json
// Response
{
  "success": true,
  "data": {
    "robotId": 12,
    "groupId": 3,
    "robotModelId": 1,
    "model": { "manufacturer": "Universal Robots", "modelName": "UR5e" },
    "name": "포장 로봇 1호기",
    "serialNumber": "UR-001",
    "updatedAt": "2026-05-11T09:20:00Z"
  },
  "error": null
}
```

- 에러:
  - `AUTH_009`, `ROBOT_001`
  - `uq_robot_group_name` 충돌 (같은 그룹에 같은 name 있음) — `ROBOT_005` 재사용 또는 `409 CONFLICT`

### ROBOT-009 DELETE `/robots/{robotId}`
- 권한 규칙: `admin` 전용.
- `confirmText: "DELETE_ROBOT"` 필수.
- 실행 이력 보존을 위해 물리 삭제하지 않고 `deletedAt` 기반 soft delete를 적용한다.

```json
// Request
{ "confirmText": "DELETE_ROBOT", "reason": "장비 폐기" }
```

- 제약:
  - 실행 중 작업이 연결된 로봇은 삭제할 수 없다.
  - 실행 이력이 있는 로봇은 물리 삭제하지 않고 `deletedAt` 기반 soft delete로 비활성화한다.

### ROBOT-010 POST `/admin/robots`
- 설명: admin이 신규 로봇을 그룹 풀에 등록한다.
- 권한 규칙:
  - `admin`만 수행할 수 있다.
- 처리:
  - `serialNumber`는 활성 로봇 내 글로벌 UNIQUE (`uq_robot_serial_active`, 부분 인덱스).
  - 이미 활성 상태의 같은 시리얼이 있으면 `ROBOT_005`로 거부.
  - 존재하지 않는 `robotModelId`이면 `ROBOT_006`.
  - 같은 그룹에 같은 `name`이 있으면 `uq_robot_group_name`으로 거부.
  - 등록 시 `robot_status`를 `connection_status=false`, `operation_status='IDLE'`로 1:1 행 동시 생성.
- 요청 필드 (SQL `robot` 컬럼 1:1):
  - `groupId` (필수)
  - `robotModelId` (필수)
  - `serialNumber` (필수, 활성 글로벌 UNIQUE)
  - `name` (필수, 그룹 내 UNIQUE)
  - `mqttTopic` (선택)
  - `firmwareVersion` (선택)
  - `installedAt` (선택)
  - `lastMaintenanceAt` (선택)

```json
// Request
{
  "groupId": 3,
  "robotModelId": 1,
  "serialNumber": "UR-002",
  "name": "포장 로봇 2호기",
  "mqttTopic": "factory01/robots/UR-002",
  "firmwareVersion": "5.12.3",
  "installedAt": "2026-05-11T00:00:00Z"
}
```

```json
// Response
{
  "success": true,
  "data": {
    "robotId": 13,
    "groupId": 3,
    "robotModelId": 1,
    "model": { "manufacturer": "Universal Robots", "modelName": "UR5e" },
    "serialNumber": "UR-002",
    "name": "포장 로봇 2호기",
    "mqttTopic": "factory01/robots/UR-002",
    "firmwareVersion": "5.12.3",
    "installedAt": "2026-05-11T00:00:00Z",
    "lastMaintenanceAt": null,
    "connectionStatus": "DISCONNECTED",
    "operationStatus": "IDLE",
    "isSimulated": false,
    "createdAt": "2026-05-11T09:00:00Z"
  },
  "error": null
}
```

### ROBOT-011 PUT `/admin/robots/{robotId}`
- 설명: admin이 로봇 마스터 정보를 수정한다 (PATCH-like — 보낸 필드만 갱신).
- 권한 규칙:
  - `admin`만 수행할 수 있다.
- 수정 가능 필드: ROBOT-010 요청 필드 전체 (`groupId`, `robotModelId`, `serialNumber`, `name`, `mqttTopic`, `firmwareVersion`, `installedAt`, `lastMaintenanceAt`).
- 처리:
  - `serialNumber` 변경 시 활성 글로벌 UNIQUE 재검증.
  - `groupId` 변경 시 새 그룹의 `name` 충돌 재검증.
  - 존재하지 않는 `robotModelId`면 `ROBOT_006`.
  - **운영 안내**: `operation_status='RUNNING'`인 로봇의 `robotModelId`/`groupId` 변경은 장비 상태 불일치를 막기 위해 `ROBOT_002`로 거부. MAINTENANCE 상태에서만 허용 권장.
  - 실제 장비(`SIM-` prefix 아님) ↔ 시뮬레이션(`SIM-` prefix) 시리얼 전환은 운영 혼선 방지로 거부.

```json
// Request
{ "name": "포장 로봇 2호기", "firmwareVersion": "5.12.4" }
```

- 응답: ROBOT-010 응답 구조 (`updatedAt` 갱신됨).
- 에러:
  - `AUTH_009`, `ROBOT_001`, `ROBOT_005` (시리얼 중복), `ROBOT_006`, `ROBOT_002` (운영 가드)

### ROBOT-014 POST `/admin/robots/simulated`
- 설명: 실제 장비가 없는 상태에서 화면·작업 편집·작업 실행 흐름을 검증하기 위한 가상 로봇을 등록한다. GRIPPER-006 대칭 패턴.
- 권한 규칙:
  - `admin`만 수행할 수 있다.
- 처리:
  - `serialNumber`는 `SIM-` 접두사를 권장 (실제 장비 시리얼과 충돌 방지).
  - 초기 `robot_status`를 `connection_status=true` (CONNECTED), `operation_status='IDLE'`로 1:1 행 생성하여 즉시 명령·시뮬레이션이 가능하도록 한다.
  - 가상 로봇의 명령 응답은 실제 MQTT 발행 대신 SIMULATED 어댑터가 처리한다 (정책 P-ROB-01).
  - 화면에서는 시리얼 prefix(`SIM-`)로 가상 로봇 배지를 표시.
  - **SQL 메모**: `robot` 테이블에 시뮬레이션 구분 컬럼이 없으므로 1차 MVP는 `serialNumber` prefix로만 구분한다. 후속 단계에서 명시적 `is_simulated` 컬럼 도입 여부 검토 가능.

```json
// Request
{
  "groupId": 3,
  "robotModelId": 1,
  "name": "시뮬레이션 로봇 1호기",
  "serialNumber": "SIM-UR5E-001",
  "firmwareVersion": "SIM-1.0.0"
}
```

```json
// Response
{
  "success": true,
  "data": {
    "robotId": 999,
    "groupId": 3,
    "robotModelId": 1,
    "name": "시뮬레이션 로봇 1호기",
    "serialNumber": "SIM-UR5E-001",
    "firmwareVersion": "SIM-1.0.0",
    "mqttTopic": null,
    "installedAt": null,
    "lastMaintenanceAt": null,
    "connectionStatus": "CONNECTED",
    "operationStatus": "IDLE",
    "statusUpdatedAt": "2026-05-11T00:00:00Z",
    "isSimulated": true
  },
  "error": null
}
```

### ROBOT-015 POST `/robots/{robotId}/free-drive/enable`
- 설명: 로봇을 Free Drive(수동 가이드) 모드로 전환한다. 사용자가 손으로 직접 로봇팔을 움직여 위치를 조정할 수 있도록 모터를 컴플라이언스 상태로 둔다.
- 권한: `manager`, `admin`. `operator`는 본인 그룹 로봇 + 본인 작업 진행 중인 경우에만 사용 가능 (그 외 `AUTH_009`).
- `Idempotency-Key` 헤더를 필수로 요구한다. (`idempotencyKeys.scope=FREE_DRIVE_TOGGLE`)
- 위험 명령이므로 `confirmText: "ENABLE_FREE_DRIVE"`를 필수로 요구한다.
- 사전 조건 (모두 만족해야 함):
  - 로봇 모델이 `FREE_DRIVE` 기능을 지원 (1차 MVP는 SQL `robot_feature` 테이블이 없어 어플리케이션 화이트리스트로 관리. 후속에서 SQL 컬럼화)
  - `robot_status.connection_status = true` (CONNECTED). 아니면 `ROBOT_010`
  - 활성 E-Stop 없음
  - 해당 로봇에 진행 중인 `recipe_log` 없음 (`status='RUNNING'`)
  - 안전 한계 검증: 1차 MVP는 SAFETY 도메인 미존재로 별도 자세 위반 가드 없음 (2차 MVP에서 `robot_safety_limit` 도입 시 적용)
  - 장치 상태가 `device.status='APPROVED'` (정책 D8 4단계 검증)
- 처리:
  - 백엔드가 MQTT(또는 SIMULATED 어댑터)로 free drive enable 명령을 발행한다.
  - `robot_status.free_drive_active=true`, `free_drive_started_at=now()`, `free_drive_started_by=JWT.sub`, `free_drive_expires_at=now() + timeoutSeconds` 갱신.
  - 감사 로그 `user_log INSERT (log_type='AUDIT', title='FREE_DRIVE_ENABLE', severity='WARN')` 기록.
  - WebSocket `robot.status.updated` 이벤트로 즉시 브로드캐스트.
- 자동 해제 조건 (별도 워커/이벤트):
  - `free_drive_expires_at` 경과 시 (`ix_robot_status_free_drive_expiry` 부분 인덱스로 5초 폴링)
  - E-Stop 트리거 시
  - `robot_status.connection_status`가 false로 변경될 때
  - WebSocket 장기 단절 시 (grace 후)
  - 자동 해제는 도메인 에러 코드 `RB-007` 알림을 함께 생성한다 (`user_log` content에 `errorCode='RB-007'`, `alert`는 `log_id`+`log_type='USER_LOG'`로 참조, 정책 AL-2).

- **자동 해제 워커 구현 명세**:
  - **방식**: Spring Boot `@Scheduled` 워커가 5초 주기로 `robot_status WHERE free_drive_active = true AND free_drive_expires_at < now()`를 폴링한다 (부분 인덱스 `ix_robot_status_free_drive_expiry` 활용).
  - **트리거**: 만료 발견 시 `cmd/freedrive {enabled: false}` MQTT 발행 + `robot_status` 4컬럼 정합성 NULL로 갱신 + `user_log INSERT (log_type='AUDIT', title='FREE_DRIVE_DISABLE', severity='WARN', content={"reason":"TIMEOUT"})` + `alerts.errorCode=RB-007` 생성 + WS-001 브로드캐스트.
  - **이벤트 기반 보조 트리거**: E-Stop(`evt/event.eventType=EMERGENCY_STOP_TRIGGERED`) 또는 연결 끊김(`robot_status.connection_status=false`) 수신 시 즉시 워커 호출 없이 동일 절차 실행.
  - **idempotency**: 동시에 ROBOT-016 disable이 호출되면 워커는 `free_drive_active=false`를 보고 no-op 처리. row-level lock으로 보호.
- Request:

```json
{
  "confirmText": "ENABLE_FREE_DRIVE",
  "reason": "포지션 티칭",
  "timeoutSeconds": 300
}
```

- Response:

```json
{
  "success": true,
  "data": {
    "robotId": "01963f6b-0f0b-7f2c-9b2d-1b5f3e9b2001",
    "freeDriveActive": true,
    "startedAt": "2026-04-27T10:00:00+09:00",
    "startedBy": "01963f6b-0f0b-7f2c-9b2d-1b5f3e9b1001",
    "expiresAt": "2026-04-27T10:05:00+09:00",
    "timeoutSeconds": 300
  },
  "error": null
}
```

- 에러 응답:
  - `ROBOT_009` 모델이 Free Drive 미지원
  - `ROBOT_010` 사전 조건 미충족 (E-Stop 활성, 실행 중, 연결 해제, 안전 한계 위반 등)
  - `ROBOT_011` 이미 활성 상태
  - `SEC_001` `confirmText` 누락
  - `SEC_002` `Idempotency-Key` 누락

### ROBOT-016 POST `/robots/{robotId}/free-drive/disable`
- 설명: Free Drive 모드를 종료하고 모터 락을 재결합해 로봇팔을 현재 자세에서 고정한다.
- 권한: 활성화한 사용자 본인 또는 `manager`, `admin`.
- `Idempotency-Key` 헤더를 필수로 요구한다. (`idempotencyKeys.scope=FREE_DRIVE_TOGGLE`)
- `confirmText`는 요구하지 않는다. Disable은 항상 안전한 방향(모터 락)이라 즉시성과 접근성을 우선해 2차 확인을 면제한다. 보안_강화_계획.md의 "Free Drive에 confirmText 필수"는 위험 방향인 enable에만 적용한다.
- 처리:
  - MQTT로 free drive disable 명령 발행.
  - `robot_status.free_drive_active=false`, `free_drive_started_at=null`, `free_drive_started_by=null`, `free_drive_expires_at=null` 갱신.
  - 감사 로그 `user_log INSERT (log_type='AUDIT', title='FREE_DRIVE_DISABLE', severity='INFO')` 기록.
  - WebSocket `robot.status.updated` 이벤트 발행.
- Request:

```json
{
  "reason": "티칭 완료"
}
```

- Response:

```json
{
  "success": true,
  "data": {
    "robotId": "01963f6b-0f0b-7f2c-9b2d-1b5f3e9b2001",
    "freeDriveActive": false,
    "endedAt": "2026-04-27T10:03:00+09:00",
    "durationSeconds": 180,
    "endReason": "USER_REQUEST"
  },
  "error": null
}
```

- `endReason` enum: `USER_REQUEST`, `TIMEOUT`, `EMERGENCY_STOP`, `DISCONNECTED`, `SESSION_TIMEOUT`, `SYSTEM`
- 에러 응답:
  - `ROBOT_012` Free Drive 비활성 상태에서 호출

### ROBOT-017 GET `/robots/{robotId}/free-drive`
- 설명: 현재 Free Drive 상태와 활성화 메타데이터를 조회한다.
- 권한: 로봇 소유자 또는 `manager`, `admin`.
- 응답 필드:
  - `robotId`
  - `freeDriveActive`
  - `startedAt`
  - `startedBy`
  - `startedByName`
  - `expiresAt`
  - `remainingSeconds`
  - `supported` (모델이 `FREE_DRIVE` 기능을 지원하는지)

```json
// Response (활성 상태)
{
  "success": true,
  "data": {
    "robotId": "01963f6b-0f0b-7f2c-9b2d-1b5f3e9b2001",
    "supported": true,
    "freeDriveActive": true,
    "startedAt": "2026-04-27T10:00:00+09:00",
    "startedBy": "01963f6b-0f0b-7f2c-9b2d-1b5f3e9b1001",
    "startedByName": "홍길동",
    "expiresAt": "2026-04-27T10:05:00+09:00",
    "remainingSeconds": 247
  },
  "error": null
}
```

- 비고:
  - Free Drive 활성 중에는 `JOB-006 POST /jobs/{jobId}/execute`, `ROBOT-004 POST /robots/{robotId}/commands`, `ROBOT-005 gripper/commands`가 모두 `ROBOT_010` 으로 거부된다.
  - Free Drive 종료(disable 또는 자동 해제) 후 즉시 일반 제어 명령 가능.
  - ROBOT-015/016은 위험 명령이므로 백엔드 `user_log`에 결과(SUCCESS/FAILURE/BLOCKED)와 사유를 기록한다. ROBOT-017은 GET 조회로 위험 명령에서 제외한다.
  - 동일 로봇에 대한 `enable` 후 `enable` 재호출은 같은 `Idempotency-Key`이면 최초 응답을 재사용하고, 다른 키이면 `ROBOT_011`로 거부한다.

### ROBOT-018 POST `/robots/{robotId}/maintenance/enter`
- 설명: 로봇을 `MAINTENANCE` 상태로 전환한다. 그리퍼 부착/탈착(GRIPPER-007/008), DRAFT recipe 시범 실행(운영 정책 1-a), 펌웨어 업데이트 등 정비 작업의 사전 조건.
- 권한 규칙:
  - `admin`: 사이트 범위 모든 로봇.
  - `manager`: 본인 그룹 로봇.
  - `operator`: 본인 그룹 로봇 (퀵체인저 시나리오 — GRIPPER-007/008과 동일 권한 모델).
  - 스코프 위반 시 `AUTH_009`.
- `Idempotency-Key` 헤더 필수 (`idempotencyKeys.scope=ROBOT_MAINTENANCE_ENTER`).
- 요청:

```json
{
  "confirmText": "ENTER_MAINTENANCE",
  "reason": "그리퍼 교체"
}
```

- 처리 순서:
  1. 사이트·그룹 스코프 검증.
  2. 현재 `robot_status.operation_status` 검증:
     - `IDLE`/`STOPPED`/`ERROR`: 정상 진입 가능.
     - `RUNNING`/`PAUSED`: `ROBOT_002`로 거부 (먼저 ROBOT-006 stop 호출 필요).
     - `MAINTENANCE`: 이미 진입 상태 → 같은 `Idempotency-Key`면 최초 응답 재사용, 다른 키면 `ROBOT_002`.
  3. `UPDATE robot_status SET operation_status='MAINTENANCE', updated_at=now(), user_id=JWT.sub`.
  4. WebSocket `robot.status.updated` 이벤트 브로드캐스트 (운영 정책 갱신 알림).
- 응답: 갱신된 `robot_status` 요약.

```json
// Response
{
  "success": true,
  "data": {
    "robotId": 12,
    "operationStatus": "MAINTENANCE",
    "updatedAt": "2026-05-11T09:32:00Z",
    "updatedBy": { "userId": "0196...", "name": "FACTORY01-1001" },
    "reason": "그리퍼 교체"
  },
  "error": null
}
```

- 에러:
  - `AUTH_009` 권한·스코프 위반
  - `ROBOT_001` 로봇 없음
  - `ROBOT_002` RUNNING/PAUSED 상태 또는 다른 키로 재진입 시도
  - `SEC_001` `confirmText` 누락
  - `SEC_002` `Idempotency-Key` 누락
- 감사 로그: `user_log INSERT (log_type='ROBOT', title='MAINTENANCE_ENTER', severity='INFO', content={robotId, reason, previousStatus})`.

### ROBOT-019 POST `/robots/{robotId}/maintenance/exit`
- 설명: 로봇을 `MAINTENANCE`에서 `IDLE`로 복귀시킨다. 정비 완료 후 일반 운영 재개.
- 권한 규칙: ROBOT-018과 동일.
- `Idempotency-Key` 헤더 필수 (`idempotencyKeys.scope=ROBOT_MAINTENANCE_EXIT`).
- 요청:

```json
{
  "confirmText": "EXIT_MAINTENANCE"
}
```

- 처리 순서:
  1. 사이트·그룹 스코프 검증.
  2. 현재 `robot_status.operation_status == 'MAINTENANCE'` 검증. 아니면 `ROBOT_014 ROBOT_NOT_IN_MAINTENANCE_MODE`.
  3. 그리퍼 부착 상태에 대한 가드는 없음 — 부착된 채로 IDLE 복귀 허용 (운영자가 의도적으로 부착 상태 유지하고 운영 재개 가능).
  4. `UPDATE robot_status SET operation_status='IDLE', updated_at=now(), user_id=JWT.sub`.
  5. WebSocket `robot.status.updated` 이벤트 브로드캐스트.
- 응답: ROBOT-018 응답 구조 (`operationStatus: "IDLE"`).
- 에러:
  - `AUTH_009`
  - `ROBOT_001`
  - `ROBOT_014` MAINTENANCE 아님
  - `SEC_001`, `SEC_002`
- 감사 로그: `user_log INSERT (log_type='ROBOT', title='MAINTENANCE_EXIT', severity='INFO', content={robotId, durationSeconds})`.

### MODEL-001 GET `/robot-models`
- 설명: 로봇 등록, 로봇 상세, 작업 편집 화면에서 사용할 로봇 모델 목록을 조회한다.
- 권한 규칙:
  - `admin`, `manager`, `operator` 모두 조회할 수 있다.
  - 수정은 `admin` 전용 API에서만 수행한다.
- 쿼리 파라미터:
  - `keyword`: `manufacturer` 또는 `model_name` 부분 일치 (선택)
  - `includeDeleted`: bool, `admin`만 사용 가능, default `false`
  - `page`, `size`: §1 공통 페이지 규약
- 응답 필드 (SQL `robot_model` 컬럼 1:1):
  - `robotModelId` (BIGINT)
  - `manufacturer`
  - `modelName`
  - `payloadKg` (`payload_kg`)
  - `weightKg`
  - `maxTcpSpeedMmS` (`max_tcp_speed_mm_s`)
  - `maxTcpAccelerationMmS2` (`max_tcp_acceleration_mm_s2`)
  - `model3dPath` (`model_3d_path`)
  - `deletedAt` (`includeDeleted=true` 시에만 의미)

```json
// Response
{
  "success": true,
  "data": {
    "items": [
      {
        "robotModelId": 1,
        "manufacturer": "Universal Robots",
        "modelName": "UR5e",
        "payloadKg": 5.00,
        "weightKg": 20.60,
        "maxTcpSpeedMmS": 1000.000,
        "maxTcpAccelerationMmS2": 2500.000,
        "model3dPath": "/assets/models/ur5e.glb",
        "deletedAt": null
      }
    ],
    "page": 0,
    "size": 20,
    "totalElements": 1,
    "totalPages": 1
  },
  "error": null
}
```

### MODEL-002 GET `/robot-models/{robotModelId}`
- 설명: 단일 로봇 모델의 사양을 조회한다.
- 권한 규칙:
  - `admin`, `manager`, `operator` 모두 조회할 수 있다.
- 응답 필드 (MODEL-001 + 타임스탬프):
  - MODEL-001의 모든 필드
  - `createdAt`
  - `updatedAt`
- 에러:
  - `AUTH_001` 인증 실패
  - `ROBOT_006 Robot model not found` (soft-delete 포함)

### MODEL-003 POST `/admin/robot-models`
- 설명: 로봇 모델을 카탈로그에 등록한다.
- 권한 규칙:
  - `admin`만 수행할 수 있다.
- 요청 필드 (전부 필수 — SQL `robot_model` 컬럼 모두 `NOT NULL`):
  - `manufacturer`: 제조사
  - `modelName`: 모델명. 활성 모델 내 `(manufacturer, modelName)` 중복 불가
  - `payloadKg`: 가반하중(kg)
  - `weightKg`: 본체 중량(kg)
  - `maxTcpSpeedMmS`: 최대 TCP 이동 속도(mm/s)
  - `maxTcpAccelerationMmS2`: 최대 TCP 가속도(mm/s²)
  - `model3dPath`: 3D 모델 파일 경로/URL

```json
// Request
{
  "manufacturer": "Universal Robots",
  "modelName": "UR5e",
  "payloadKg": 5.00,
  "weightKg": 20.60,
  "maxTcpSpeedMmS": 1000.000,
  "maxTcpAccelerationMmS2": 2500.000,
  "model3dPath": "/assets/models/ur5e.glb"
}
```

- 응답: 등록된 모델 전체 (MODEL-002 응답 구조).
- 에러:
  - `AUTH_009` admin 아님
  - `ROBOT_006` 활성 `(manufacturer, modelName)` 중복 — 부분 유니크 인덱스 `uq_robot_model_name_active`

### MODEL-004 PUT `/admin/robot-models/{robotModelId}`
- 설명: 로봇 모델 사양을 수정한다 (PATCH-like — 보낸 필드만 갱신).
- 권한 규칙:
  - `admin`만 수행할 수 있다.
- 수정 가능 필드: MODEL-003 요청 필드 전체.
- 비고:
  - soft-deleted 모델은 본 API로 수정 불가 (복구는 별도 정책 필요 시 후속 단계).
- 에러:
  - `AUTH_009`
  - `ROBOT_006` 대상 없음 (soft-delete 포함) 또는 활성 `(manufacturer, modelName)` 중복

### MODEL-005 DELETE `/admin/robot-models/{robotModelId}`
- 설명: 로봇 모델을 삭제 또는 비활성화한다.
- 권한 규칙:
  - `admin`만 수행할 수 있다.
- `confirmText: "DELETE_ROBOT_MODEL"` 필수.
- 제약:
  - 해당 모델을 사용하는 로봇이 있으면 물리 삭제하지 않고 `deletedAt` 기반 soft delete로 비활성화한다.
  - 비활성화된 모델은 신규 로봇 마스터 등록 시 선택할 수 없다.

### GRIPPER-MODEL-001 GET `/gripper-models`
- 설명: 등록된 그리퍼 모델 카탈로그를 조회한다. 그리퍼 인스턴스 등록 화면의 모델 선택 드롭다운 등에서 사용.
- 권한 규칙:
  - `admin`, `manager`, `operator` 모두 조회할 수 있다.
  - `includeDeleted=true`는 `admin`만 사용할 수 있다 (그 외 호출 시 `AUTH_009`).
- 쿼리 파라미터:
  - `keyword`: `manufacturer` 또는 `model_name` 부분 일치 (선택)
  - `includeDeleted`: bool, `admin` 전용, default `false`
  - `page`, `size`: §1 공통 페이지 규약
- 응답 필드:
  - `gripperModelId`
  - `manufacturer`, `modelName`
  - `payloadForceFitKg`
  - `strokeMm`
  - `gripForceMinN`, `gripForceMaxN`
  - `gripSpeedMinMmS`, `gripSpeedMaxMmS`
  - `gripWidthRangesJson`
  - `weightKg`, `mountType`
  - `deletedAt` (`includeDeleted=true` 시에만 유효한 값, 그 외엔 항상 `null`)

```json
// Response
{
  "success": true,
  "data": {
    "items": [
      {
        "gripperModelId": 1,
        "manufacturer": "Robotiq",
        "modelName": "2F-85",
        "payloadForceFitKg": 5.00,
        "strokeMm": 85,
        "gripForceMinN": 20.00,
        "gripForceMaxN": 235.00,
        "gripSpeedMinMmS": 20,
        "gripSpeedMaxMmS": 150,
        "gripWidthRangesJson": {"ranges": [{"min": 0, "max": 85}]},
        "weightKg": 0.90,
        "mountType": "ISO-9409-1-50",
        "deletedAt": null
      }
    ],
    "page": 0,
    "size": 20,
    "totalElements": 1,
    "totalPages": 1
  },
  "error": null
}
```

### GRIPPER-MODEL-002 GET `/gripper-models/{gripperModelId}`
- 설명: 단일 그리퍼 모델의 사양을 조회한다.
- 권한 규칙:
  - `admin`, `manager`, `operator` 모두 조회할 수 있다.
- 응답 필드:
  - GRIPPER-MODEL-001의 모든 필드
  - `createdAt`
  - `updatedAt`
- 에러:
  - `GRIPPER_MODEL_001` 모델 없음 (soft-delete 포함)

### GRIPPER-MODEL-003 POST `/admin/gripper-models`
- 설명: 그리퍼 모델을 카탈로그에 등록한다.
- 권한 규칙:
  - `admin`만 수행할 수 있다.
- 요청 필드 (전부 필수 — `gripper_model` SQL 컬럼이 모두 `NOT NULL`):
  - `manufacturer`: 제조사
  - `modelName`: 모델명. 활성 모델 내 `(manufacturer, modelName)` 중복 불가
  - `payloadForceFitKg`: 압입력 환산 가반하중(kg)
  - `strokeMm`: 스트로크(mm)
  - `gripForceMinN`, `gripForceMaxN`: 그립력 최소·최대(N). `min ≤ max` 백엔드 검증
  - `gripSpeedMinMmS`, `gripSpeedMaxMmS`: 그립 속도 최소·최대(mm/s). `min ≤ max` 백엔드 검증
  - `gripWidthRangesJson`: 그립 폭 범위 정의(JSON)
  - `weightKg`: 본체 중량(kg)
  - `mountType`: 마운트 방식 (예: `ISO-9409-1-50`)

```json
// Request
{
  "manufacturer": "Robotiq",
  "modelName": "2F-85",
  "payloadForceFitKg": 5.00,
  "strokeMm": 85,
  "gripForceMinN": 20.00,
  "gripForceMaxN": 235.00,
  "gripSpeedMinMmS": 20,
  "gripSpeedMaxMmS": 150,
  "gripWidthRangesJson": {"ranges": [{"min": 0, "max": 85}]},
  "weightKg": 0.90,
  "mountType": "ISO-9409-1-50"
}
```

- 응답: 등록된 모델 전체 (GRIPPER-MODEL-002 응답 구조).
- 에러:
  - `AUTH_009` admin 아님
  - `GRIPPER_MODEL_002` 활성 `(manufacturer, modelName)` 중복
  - `GRIPPER_MODEL_003` 필수 누락 또는 `min > max`, 음수 등 입력값 오류

### GRIPPER-MODEL-004 PUT `/admin/gripper-models/{gripperModelId}`
- 설명: 그리퍼 모델 사양을 수정한다 (PATCH-like — 보낸 필드만 갱신).
- 권한 규칙:
  - `admin`만 수행할 수 있다.
- 수정 가능 필드: GRIPPER-MODEL-003 요청 필드 전체
- 비고:
  - 가동범위 컬럼(`gripForceMaxN`, `gripSpeedMaxMmS` 등)을 좁히면 기존 등록된 `gripper` 인스턴스 중 해당 한계를 초과하는 항목이 있을 수 있다. 1차 MVP는 백엔드 가드 없이 단순 UPDATE 진행 — 후속 단계에서 검증 정책 결정.
  - soft-deleted 모델은 본 API로 수정 불가 (복구 정책은 후속 단계).
- 에러:
  - `AUTH_009`
  - `GRIPPER_MODEL_001` 대상 없음 (soft-delete 포함)
  - `GRIPPER_MODEL_002` 활성 `(manufacturer, modelName)` 중복
  - `GRIPPER_MODEL_003` 입력값 오류

### GRIPPER-MODEL-005 DELETE `/admin/gripper-models/{gripperModelId}`
- 설명: 그리퍼 모델을 삭제 또는 비활성화한다.
- 권한 규칙:
  - `admin`만 수행할 수 있다.
- `confirmText: "DELETE_GRIPPER_MODEL"` 필수.
- 제약:
  - 해당 모델을 사용하는 그리퍼가 있어도 **물리 삭제하지 않고 `deletedAt` 기반 soft delete로 비활성화**한다 (이력 보존, MODEL-005 대칭).
  - 비활성화된 모델은 신규 그리퍼 등록 시 선택할 수 없다.
  - 기존에 사용 중인 그리퍼 인스턴스는 비활성화된 모델을 계속 참조한다.
- 응답: 갱신된 모델 객체 (`deletedAt` 채워진 상태).
- 에러:
  - `AUTH_009`
  - `SEC_001` `confirmText` 누락
  - `GRIPPER_MODEL_001` 이미 삭제됐거나 없음

### GRIPPER-001 GET `/grippers`
- 설명: 현재 로그인 사용자가 속한 사이트(JWT `siteId`)의 그리퍼 풀을 조회한다. 그리퍼는 그룹 소유가 아닌 **사이트 공용 자원**이므로 사이트 멤버는 모두 동일 풀을 본다.
- 권한 규칙:
  - 사이트 ACTIVE 멤버(`admin`/`manager`/`operator`) 모두 조회 가능.
  - 다른 사이트 그리퍼는 응답에 포함되지 않는다.
  - `includeDeleted=true`는 `admin`만 사용 가능 (그 외 `AUTH_009`).
- 쿼리 파라미터:
  - `connectionStatus`: `CONNECTED` 또는 `DISCONNECTED` (선택). `gripper_status.connection_status`(BOOLEAN)에 매핑됨 — true→CONNECTED, false→DISCONNECTED
  - `gripperModelId`: 특정 모델로 필터 (선택)
  - `keyword`: `serial_number` 부분 일치 (선택)
  - `includeDeleted`: bool, `admin` 전용, default `false`
  - `page`, `size`: §1 공통 페이지 규약
- 응답 필드:
  - `gripperId`
  - `gripperModelId`
  - `model`: `{ "manufacturer", "modelName" }` (JOIN, 표시용)
  - `siteId`
  - `serialNumber`
  - `firmwareVersion`
  - `isExternalGrip` *(값 enum은 후속 단계에서 확정 — 1차 MVP는 SQL VARCHAR 그대로 전달)*
  - `isFingerInward` *(동일 — 후속 변경 가능)*
  - `connectionStatus`: `CONNECTED` / `DISCONNECTED` (`gripper_status.connection_status` BOOLEAN을 가독 문자열로 변환)
  - `statusUpdatedAt`: `gripper_status.updated_at` (마지막 상태 갱신 시각)
  - `registeredAt`
  - `deletedAt` (`includeDeleted=true` 시에만 의미)

```json
// Response
{
  "success": true,
  "data": {
    "items": [
      {
        "gripperId": 101,
        "gripperModelId": 1,
        "model": { "manufacturer": "Robotiq", "modelName": "2F-85" },
        "siteId": 7,
        "serialNumber": "RBQ-2F85-0001",
        "firmwareVersion": "3.6.1",
        "isExternalGrip": "INTERNAL",
        "isFingerInward": "INWARD",
        "connectionStatus": "CONNECTED",
        "statusUpdatedAt": "2026-05-11T09:32:00Z",
        "registeredAt": "2026-04-12T08:21:00Z",
        "deletedAt": null
      }
    ],
    "page": 0, "size": 20, "totalElements": 1, "totalPages": 1
  },
  "error": null
}
```

### GRIPPER-002 GET `/grippers/{gripperId}`
- 설명: 단일 그리퍼의 상세 정보 + 부착된 그리퍼 모델 사양을 조회한다.
- 권한 규칙:
  - 사이트 ACTIVE 멤버(`admin`/`manager`/`operator`) 모두 조회 가능.
  - 본인 사이트가 아닌 그리퍼 ID로 호출 시 `GRIPPER_001`로 거부 (존재 자체를 노출하지 않음).
- 응답 필드:
  - GRIPPER-001의 모든 필드
  - `createdAt`, `updatedAt`
  - `model`: `gripper_model` 전체 사양 (`payloadForceFitKg`, `strokeMm`, `gripForceMinN/MaxN`, `gripSpeedMinMmS/MaxMmS`, `gripWidthRangesJson`, `weightKg`, `mountType`) — 명령 검증·표시용
- 에러:
  - `GRIPPER_001` 대상 없음 (soft-delete 포함 / 다른 사이트 포함)

### GRIPPER-003 POST `/admin/grippers`
- 설명: 사이트 풀에 신규 그리퍼를 등록한다. `site_id`는 호출자 JWT `siteId`로 자동 결정 (요청 본문에서 받지 않음).
- 권한 규칙:
  - `admin`만 수행할 수 있다.
- 요청 필드:
  - `gripperModelId` (필수, 활성 `gripper_model` PK)
  - `serialNumber` (필수, 활성 그리퍼 시리얼 글로벌 UNIQUE — `uq_gripper_serial_active`)
  - `firmwareVersion` (선택)
  - `isExternalGrip` (필수, 1차 MVP는 SQL VARCHAR 그대로. enum 확정은 후속)
  - `isFingerInward` (필수, 동일)
  - `registeredAt` (선택, default `now()`)
  - **`connectionStatus`는 요청에서 받지 않는다** — `gripper_status` 1:1 행이 `connection_status=false`(DISCONNECTED)로 자동 생성되고 시스템(MQTT/SIMULATED 어댑터)이 갱신한다.

```json
// Request
{
  "gripperModelId": 1,
  "serialNumber": "RBQ-2F85-0001",
  "firmwareVersion": "3.6.1",
  "isExternalGrip": "INTERNAL",
  "isFingerInward": "INWARD"
}
```

- 처리:
  - `INSERT INTO gripper (...)` + 동시에 `gripper_status (gripper_id, connection_status=false)` 1:1 행 생성 (운영 일관성).
- 응답: 등록된 그리퍼 전체 (GRIPPER-002 응답 구조).
- 에러:
  - `AUTH_009` admin 아님
  - `GRIPPER_002` 활성 시리얼 중복
  - `GRIPPER_003` 필수 누락 또는 잘못된 enum
  - `GRIPPER_MODEL_001` `gripperModelId`가 없거나 soft-deleted

### GRIPPER-004 PUT `/admin/grippers/{gripperId}`
- 설명: 그리퍼 정보를 수정한다 (PATCH-like — 보낸 필드만 갱신).
- 권한 규칙:
  - `admin`만 수행할 수 있다.
- 수정 가능 필드:
  - `firmwareVersion`
  - `isExternalGrip`, `isFingerInward`
  - `serialNumber` (활성 시리얼 UNIQUE 유지)
- 불변 필드:
  - `gripperModelId`, `siteId` (변경 필요 시 신규 등록 후 기존 soft-delete 권장)
  - `connectionStatus`: 본 API에서 변경 불가. `gripper_status`는 시스템(MQTT/SIMULATED) 자동 갱신.
- 에러:
  - `AUTH_009`
  - `GRIPPER_001` 대상 없음 (soft-deleted 포함)
  - `GRIPPER_002` 시리얼 충돌
  - `GRIPPER_003` 입력값 오류

### GRIPPER-005 DELETE `/admin/grippers/{gripperId}`
- 설명: 그리퍼를 비활성화한다 (soft-delete).
- 권한 규칙:
  - `admin`만 수행할 수 있다.
- `confirmText: "DELETE_GRIPPER"` 필수.
- 제약:
  - 물리 삭제하지 않고 `deletedAt = NOW()`로 비활성화 (이력 보존).
  - 활성 `robot_gripper_assignment`(`work_type=true` 최신 상태)가 존재하면 후속 단계 정책 — 1차 MVP는 정책 미확정이라 본 API에서 차단하지 않고 삭제 진행. 부착 상태 처리는 부착/탈착 API 도입 후 보강.
  - 비활성화된 그리퍼는 신규 부착(후속 단계 API) 대상이 될 수 없다.
- 응답: 갱신된 그리퍼 객체 (`deletedAt` 채워진 상태).
- 에러:
  - `AUTH_009`
  - `SEC_001` `confirmText` 누락
  - `GRIPPER_001` 이미 삭제됐거나 없음

### GRIPPER-006 POST `/admin/grippers/simulated`
- 설명: 실제 장비가 없는 상태에서 부착/명령/상태 흐름을 검증하기 위한 가상 그리퍼를 등록한다 (ROBOT-014 대칭).
- 권한 규칙:
  - `admin`만 수행할 수 있다.
- 처리:
  - `serialNumber`는 `SIM-` 접두사를 권장 (실제 장비 시리얼과 충돌 방지).
  - 초기 `gripper_status.connection_status=true` (CONNECTED)로 1:1 행 생성하여 즉시 부착·명령 시뮬레이션이 가능하도록 한다.
  - 가상 그리퍼의 명령 응답은 실제 하드웨어 신호 대신 시뮬레이터 서비스가 처리한다.
  - 화면에서는 시리얼 prefix(`SIM-`)로 가상 그리퍼 배지를 표시.
  - **SQL 메모**: `gripper` 테이블에 시뮬레이션 구분 컬럼이 없으므로 1차 MVP는 `serialNumber` prefix로만 구분한다. 후속 단계에서 명시적 `is_simulated` 컬럼 도입 여부 검토 가능.

```json
// Request
{
  "gripperModelId": 1,
  "serialNumber": "SIM-2F85-001",
  "firmwareVersion": "SIM-1.0.0",
  "isExternalGrip": "INTERNAL",
  "isFingerInward": "INWARD"
}
```

```json
// Response
{
  "success": true,
  "data": {
    "gripperId": 999,
    "gripperModelId": 1,
    "siteId": 7,
    "serialNumber": "SIM-2F85-001",
    "firmwareVersion": "SIM-1.0.0",
    "isExternalGrip": "INTERNAL",
    "isFingerInward": "INWARD",
    "connectionStatus": "CONNECTED",
    "statusUpdatedAt": "2026-05-11T00:00:00Z",
    "registeredAt": "2026-05-11T00:00:00Z",
    "isSimulated": true
  },
  "error": null
}
```

- `isSimulated`는 응답 전용 계산 필드 (serial이 `SIM-`로 시작).
- 에러:
  - `AUTH_009`
  - `GRIPPER_002` 시리얼 중복
  - `GRIPPER_003` 입력값 오류
  - `GRIPPER_MODEL_001` `gripperModelId` 없음

### GRIPPER-007 POST `/robots/{robotId}/gripper-attach`
- 설명: 로봇에 그리퍼를 부착한다. `robot_gripper_assignment` 이벤트 행을 INSERT(`work_type=true`)하고 `robot_status.robot_gripper_assignment_id`를 해당 이벤트로 갱신한다.
- 권한 규칙:
  - `admin`: 사이트 범위 모든 로봇·그리퍼.
  - `manager`: 본인 그룹 로봇 + 같은 사이트 그리퍼.
  - `operator`: 본인 그룹 로봇 + 같은 사이트 그리퍼 (퀵체인저로 현장 교체하는 운영 시나리오 지원).
  - 스코프 위반 시 `AUTH_009`.
- 운영 안내:
  - 퀵체인저 메커니즘으로 그리퍼를 자주 교체하는 환경에서도, 부착 전 로봇은 반드시 `operation_status='MAINTENANCE'`로 전환되어야 한다 (안전 가드). UI는 부착 흐름 진입 시 MAINTENANCE 전환을 안내한다.
- `Idempotency-Key` 헤더 필수 (`idempotencyKeys.scope=GRIPPER_ATTACH`).
- 요청:

```json
{
  "gripperId": 101,
  "confirmText": "ATTACH_GRIPPER"
}
```

- 처리 순서 (모두 통과해야 INSERT 진행):
  1. 사이트·그룹 스코프 검증.
  2. `robot.operation_status == 'MAINTENANCE'` 검증. 아니면 `ROBOT_002`로 거부.
  3. 현재 부착 상태 검증: `robot_status.robot_gripper_assignment_id`가 NULL이거나, 가리키는 assignment의 `work_type=false`(탈착 상태)여야 함. 이미 부착(`work_type=true`)이면 `GRIPPER_004`로 거부.
  4. 그리퍼 검증: `gripperId` 존재 + `deletedAt IS NULL` + 같은 `site_id`. 위반 시 `GRIPPER_001`.
  5. 그리퍼 점유 검증: 다른 로봇의 `robot_status`가 이 그리퍼의 attach 이벤트를 가리키지 않아야 함 (전 사이트 통틀어 그리퍼는 한 로봇에만 부착 가능). 위반 시 `GRIPPER_005`.
  6. `INSERT INTO robot_gripper_assignment (robot_id, gripper_id, user_id=JWT.sub, work_type=true)`.
  7. `UPDATE robot_status SET robot_gripper_assignment_id = 새 ID`.
- 응답: 갱신된 부착 이벤트 + 부착된 그리퍼 요약.

```json
// Response
{
  "success": true,
  "data": {
    "assignmentId": 5001,
    "robotId": 12,
    "gripperId": 101,
    "workType": "ATTACH",
    "performedBy": "0196...userId",
    "createdAt": "2026-05-11T09:32:00Z",
    "gripper": {
      "gripperId": 101,
      "serialNumber": "RBQ-2F85-0001",
      "model": { "manufacturer": "Robotiq", "modelName": "2F-85" }
    }
  },
  "error": null
}
```

- 에러:
  - `AUTH_009` 권한 또는 스코프 위반
  - `ROBOT_001` 로봇 없음
  - `ROBOT_002` MAINTENANCE 아님
  - `GRIPPER_001` 그리퍼 없음 / 다른 사이트
  - `GRIPPER_004` 이미 부착됨 (먼저 GRIPPER-008로 탈착 필요)
  - `GRIPPER_005` 다른 로봇이 점유 중
  - `SEC_001` `confirmText` 누락
  - `SEC_002` `Idempotency-Key` 누락
- 감사 로그: `user_log INSERT (log_type='ROBOT', title='GRIPPER_ATTACH', severity='INFO', content={robotId, gripperId, assignmentId})`.

### GRIPPER-008 POST `/robots/{robotId}/gripper-detach`
- 설명: 로봇에서 그리퍼를 탈착한다. `robot_gripper_assignment` 이벤트 행을 INSERT(`work_type=false`)하고 `robot_status.robot_gripper_assignment_id`를 해당 이벤트로 갱신한다.
- 권한 규칙: GRIPPER-007과 동일.
- 운영 안내: 탈착도 MAINTENANCE 상태에서만 허용 (그리퍼 분리 중 안전 확보).
- `Idempotency-Key` 헤더 필수 (`idempotencyKeys.scope=GRIPPER_DETACH`).
- 요청:

```json
{
  "confirmText": "DETACH_GRIPPER"
}
```

- 처리 순서:
  1. 사이트·그룹 스코프 검증.
  2. `robot.operation_status == 'MAINTENANCE'` 검증. 아니면 `ROBOT_002`.
  3. 현재 부착 상태 검증: `robot_status.robot_gripper_assignment_id`가 NULL이거나 `work_type=false`(이미 탈착)면 `ROBOT_013 GRIPPER_NOT_ATTACHED`.
  4. `INSERT INTO robot_gripper_assignment (robot_id, gripper_id=현재부착그리퍼, user_id=JWT.sub, work_type=false)`.
  5. `UPDATE robot_status SET robot_gripper_assignment_id = 새 ID`.
- 응답: 갱신된 탈착 이벤트 (GRIPPER-007 Response의 `workType: "DETACH"`).
- 에러:
  - `AUTH_009`
  - `ROBOT_001`
  - `ROBOT_002` MAINTENANCE 아님
  - `ROBOT_013` 이미 탈착 상태
  - `SEC_001`, `SEC_002`
- 감사 로그: `user_log INSERT (log_type='ROBOT', title='GRIPPER_DETACH', severity='INFO', content={robotId, gripperId, assignmentId})`.

### GRIPPER-009 GET `/grippers/{gripperId}/status`
- 설명: 그리퍼의 현재 연결 상태를 단독 조회한다. ROBOT-003 (`/robots/{robotId}/status`) 대칭 패턴. 그리퍼 카드·타임라인 등 부분 갱신 폴링 화면에서 GRIPPER-002 전체 페이로드 없이 가볍게 호출.
- 권한 규칙:
  - 사이트 ACTIVE 멤버(`admin`/`manager`/`operator`) 모두 조회 가능.
  - 다른 사이트 그리퍼 ID로 호출 시 `GRIPPER_001`로 거부 (존재 자체를 노출하지 않음).
- 처리:
  - `SELECT FROM gripper_status WHERE gripper_id = :gripperId` (1:1).
  - 응답에서 `connection_status` BOOLEAN을 가독 문자열로 변환 — true→`CONNECTED`, false→`DISCONNECTED`.
- 응답 필드:
  - `gripperId`
  - `connectionStatus`: `CONNECTED` / `DISCONNECTED`
  - `updatedAt`: `gripper_status.updated_at`
  - `updatedBy`: `{ "userId", "name" }` (`gripper_status.updated_by` JOIN, nullable — 시스템 갱신은 null)

```json
// Response
{
  "success": true,
  "data": {
    "gripperId": 101,
    "connectionStatus": "CONNECTED",
    "updatedAt": "2026-05-11T09:32:00Z",
    "updatedBy": {
      "userId": "0196...",
      "name": "FACTORY01-1001"
    }
  },
  "error": null
}
```

- 에러:
  - `AUTH_001` 인증 실패
  - `GRIPPER_001` 대상 없음 (soft-deleted 포함 / 다른 사이트)
- 비고:
  - `gripper_status.connection_status`는 시스템(MQTT/SIMULATED 어댑터)이 자동 갱신. 수동 PATCH 엔드포인트는 1차 MVP 미제공.
  - ERROR 상태가 필요해지면 후속 단계에서 `gripper_status`에 별도 컬럼(`error_code` 등) 도입 검토.

## 5. Client Devices / WebAuthn 장치 화이트리스트 (`/client-devices`)

| API ID | Method | URI | 설명 | 인증 |
| --- | --- | --- | --- | --- |
| CLIENT-003 | GET | `/client-devices/me` | 현재 장치 등록 상태 조회 | O |
| CLIENT-004 | GET | `/admin/client-devices` | 등록 장치 목록 조회 (PENDING/APPROVED/BLOCKED 필터) | O |
| CLIENT-005 | POST | `/admin/client-devices/{clientDeviceId}/block` | 장치 차단(BAN). **admin only** (정책 D1-a) | O |
| CLIENT-006 | POST | `/admin/client-devices/{clientDeviceId}/unblock` | 장치 차단 해제(UNBAN). **admin only** (정책 D1-a) | O |
| **CLIENT-011** | PATCH | `/admin/client-devices/{clientDeviceId}/approve` | **화이트리스트 승인 (PENDING/REVOKED → APPROVED). admin only** | O |
| **CLIENT-012** | PATCH | `/admin/client-devices/{clientDeviceId}/unlock` | **WebAuthn 임시 잠금 해제 (24h 30회 실패 등). admin only** | O |
| **CLIENT-013** | PATCH | `/admin/client-devices/{clientDeviceId}/revoke` | **admin 권한 해제 (APPROVED → REVOKED, 재승인 필요). admin only** (정책 D6-b) | O |

### CLIENT-011 PATCH `/api/v1/admin/client-devices/{clientDeviceId}/approve`
- 권한 규칙: 해당 사이트의 `admin`만 (manager X).
- 적용 가능 진입 상태: `PENDING` (첫 승인) 또는 `REVOKED` (재승인, 정책 D6-b)
- 처리: `device.status='APPROVED'`로 전환 + `approved_by`/`approved_at` 갱신. 사이트 내 모든 ACTIVE 사용자가 다음 로그인부터 그 device로 위험 API 호출 가능 (정책 D8 kiosk 모델).
- 진입 상태별 처리:
  - `PENDING → APPROVED`: 첫 승인 (장치 화이트리스트 신규 추가)
  - `REVOKED → APPROVED`: 재승인 (admin이 권한 해제했던 장치 복귀)
  - `BLOCKED → APPROVED`: 거부 (`CLIENT_009`). BLOCKED는 CLIENT-006 (unblock)으로만 해제
- 요청:
```json
{
  "confirmText": "APPROVE_DEVICE",
  "memo": "현장 작업대 1번"
}
```
- 응답: 갱신된 장치 정보.
- 에러: `CLIENT_001` 장치 없음, `AUTH_009` admin 아님, `SEC_001` confirmText 누락, `CLIENT_009` BLOCKED 상태에서 직접 APPROVE 시도.
- 감사 로그: `user_log INSERT (log_type='DEVICE', title='APPROVE', severity='INFO')`, actor·targetClientDeviceId·이전 상태는 content JSON.

### CLIENT-012 PATCH `/api/v1/admin/client-devices/{clientDeviceId}/unlock`
- 권한 규칙: 해당 사이트의 `admin`만 (manager X).
- 적용 단계: 1차 MVP (WebAuthn 도입과 함께)
- 설명: WebAuthn 본인 확인 실패로 임시/장기 잠금된 장치를 admin 권한으로 즉시 해제한다. 사용자는 다시 인증 시도 가능.
- 처리:
  - `device.failedAttemptCount = 0` 초기화
  - `device.firstFailedAttemptAt = NULL` 초기화
  - 
  - admin이 사용자에게 직접 본인 확인을 했다는 가정 — `confirmText="UNLOCK_DEVICE"`로 의도 확인
  - 감사 로그 `user_log INSERT (log_type='DEVICE', title='UNLOCK', severity='WARN')` 기록 (actor admin·target clientDeviceId·이전 카운터 값·해제 시점은 content JSON).
  - 사용자에게 알림: 다음 로그인 안내 (인앱 알림 또는 이메일)
- 요청:
```json
{
  "confirmText": "UNLOCK_DEVICE",
  "memo": "사용자 본인 확인 후 잠금 해제"
}
```
- 응답: 갱신된 장치 정보 (failedAttemptCount=0).
- 에러: `CLIENT_001` 장치 없음, `AUTH_009` admin 아님, `SEC_001` confirmText 누락, `CLIENT_007` 잠금 상태 아님(이미 해제됨).
- 권장 운영:
  - admin이 잠금 해제 전 사용자와 직접 본인 확인 (전화·대면). 자동 잠금이 진짜 도용 시도를 막은 것일 수 있으므로 무조건 해제하지 말 것.
  - 24h 윈도우 30회 도달은 사실상 공격 신호이므로 신규 등록(장치 reset)을 권장하고 `BLOCKED` 처리 후 사용자가 신규 WebAuthn 등록(WS-022)하도록 안내하는 것도 옵션.

```json
// Request
{
  "installId": "browser-01963f6b",
  "webauthnCredentialId": "cred_01963f6b...",
  "deviceName": "packing-station-01",
  "osName": "Windows 11",
  "browserName": "Chrome",
  "appVersion": "0.1.0",
  "deviceType": "PC"
}
```

```json
// Response
{
  "success": true,
  "data": {
    "clientDeviceId": "01963f6b-0f0b-7f2c-9b2d-1b5f3e9c0101",
    "status": "APPROVED",
    "controlAllowed": true,
    "deviceType": "PC",
    "installIdShort": "browser-",
    "credentialIdShort": "cred_019",
    "deviceName": "packing-station-01",
    "osName": "Windows 11",
    "browserName": "Chrome",
    "appVersion": "0.1.0",
    "registeredAt": "2026-04-29T09:00:00+09:00"
  },
  "error": null
}
```

### 위험 API 호출 시 장치 식별 (정책 D8 site-bound device 모델)

위험 API의 장치 식별은 **JWT 클레임에 박힌 `webauthnCredentialId`**로 수행한다. 별도 헤더 입력 불필요 — AUTH-022 인증 통과 시 발급된 Access Token에 자동 포함된다.

| 식별 위치 | 설명 |
| --- | --- |
| `Authorization: Bearer <JWT>` | JWT payload의 `claims.webauthnCredentialId`로 `device` 행 조회. 백엔드는 4단계 검증(credential 존재·**device.site_id == JWT.siteId**·`status=APPROVED`·`device_type` 허용)을 수행하고 실패 시 `CLIENT_005` 또는 `CLIENT_006`을 반환한다. |

**4단계 검증 흐름** (인터셉터 표준, 정책 D8 갱신):
1. JWT 클레임에서 `webauthnCredentialId` 추출 (없으면 `CLIENT_005`)
2. **`device.site_id == JWT.siteId` 확인** (같은 사이트 귀속 device인지) — device는 사이트 귀속 모델이므로 소유자(user_id) 확인 X. 사이트가 일치하면 누구나 그 device로 인증 가능 (kiosk 모델, 정책 D8)
3. `device.status='APPROVED'` 확인 (PENDING/REVOKED/BLOCKED는 `CLIENT_005`)
4. 요청 path별 `device_type` 허용 여부 (예: MOBILE은 작업 편집·STT·Free Drive 거부, 작업 시작은 whitelist 범위만 허용 → `CLIENT_006`)

**legacy `X-Client-Device-Id` 헤더** (Tauri 시절 호환용):
- 신규 등록은 모두 WebAuthn 기반이므로 헤더가 비어있어도 JWT 클레임으로 충분하다.
- Tauri 시절 등록된 행을 사용하는 사용자가 있으면 인터셉터가 헤더 fallback을 잠시 허용 (마이그레이션 종료 시점에 헤더 처리 코드 제거).

### MOBILE 장치 허용 API whitelist
`device.device_type='MOBILE'`인 세션은 아래 API만 호출할 수 있다. 이 목록에 없는 API는 화면 진입점 유무와 관계없이 직접 호출을 보안 위반으로 처리한다.

| 범주 | 허용 API |
| --- | --- |
| 인증/계정 | 로그인, 로그아웃, 토큰 갱신, 내 정보 조회, MFA challenge |
| 권한/하드웨어 인증 대기 | `AUTH-019/020` WebAuthn 등록 (장치 INSERT 단일 책임), `CLIENT-003` 현재 세션 device 조회 |
| 모바일 로봇 조회/정지 | `ROBOT-001` 로봇 목록, `ROBOT-003` 로봇 상태, `ROBOT-006` 단일 정지, `ROBOT-013` 선택 로봇 일괄 정지 |
| 모바일 작업 선택/시작 | `JOB-001` 작업 목록, `JOB-003` 작업 상세, `JOB-006` 작업 실행 |
| 모바일 알림 (모두) | `ALERT-001` 알림 조회 (operator는 본인 수신만), `ALERT-002` 확인 처리 (operator는 본인 알림만) |
| 모바일 공지 발송 (admin/manager만) | `ALERT-003` 공지 발송 — **operator는 호출 시 `ANNOUNCEMENT_001`로 거부** |

- MOBILE 장치가 whitelist 밖 API를 호출하면 서버는 요청 본문을 처리하지 않고 `MOBILE_002` 또는 `CLIENT_006`을 반환한다.
- 동시에 `MOBILE_FORBIDDEN_ACCESS` 감사 로그, admin 보안 알림, 현재 세션 강제 만료, Access Token `jti` denylist 등록을 수행한다.
- `operator`가 MOBILE에서 작업 API를 호출하면 본인 그룹 로봇(`robot.group_id ∈ user.user_group`)과 본인 할당 작업(`robot_recipe.user_id = JWT.sub`)만 허용한다. 작업 편집, 일괄 실행, 다른 그룹·다른 operator 작업·로봇 접근은 `AUTH_009` 또는 `CLIENT_006`으로 거부한다.
- `manager`가 허용 API를 호출하더라도 로봇/작업/알림/공지 대상은 본인 그룹으로 다시 제한한다. 다른 그룹 또는 사이트 전체 대상 시도는 기존 권한 오류(`AUTH_009`, `ANNOUNCEMENT_005`)로 거부한다.

### CLIENT-003 GET `/client-devices/me`
- 설명: 현재 로그인 세션의 device 상태를 조회한다 (정책 D8 — device는 사이트 귀속, 현재 세션이 사용 중인 device 단일 정보).
- 응답: `clientDeviceId`, `status` (APPROVED/PENDING/REVOKED/BLOCKED), `deviceType`, `deviceName`, `osName`, `browserName`, `installIdShort`, `lastSeenAt`(`MAX(login_session.last_seen_at)`).
- 비고: device 소유자 컬럼이 없으므로 "내 device"는 "현재 세션의 device" 의미. 사이트 내 다른 device는 CLIENT-004 (admin 전용) 사용.

### CLIENT-004 GET `/admin/client-devices`
- 권한 규칙 (정책 D5-b):
  - **admin only** (manager·operator 차단). 사이트 보안 강화.
- 설명: 사이트에 등록된 모든 device 목록 조회 (정책 D8 — site 귀속).
- 응답 필드:
  - `items[]` 각 항목: `clientDeviceId`, `status`, `deviceType`, `deviceName`, `osName`, `browserName`, `appVersion`, `installIdShort`, `credentialIdShort`, `registeredBy`(`{userId, employeeNumber, name}`), `approvedBy`/`approvedAt`(nullable), `blockedBy`/`blockedAt`(nullable), `lastSeenAt`(`MAX(login_session.last_seen_at) WHERE device_id = ?`, 정책 ②), `registeredAt`
- 쿼리 파라미터: `status` (PENDING/APPROVED/REVOKED/BLOCKED), `deviceType`, `page`, `size`
- 에러: `AUTH_009` admin 아님.

### CLIENT-005 POST `/admin/client-devices/{clientDeviceId}/block`
- 권한 규칙 (정책 D1-a):
  - **admin only** (manager X).
  - 관리자 작업 2차 확인을 요구한다.
  - **사이트 lock-out 보호 (정책 D8 kiosk 모델)**: 사이트의 마지막 APPROVED device를 차단하면 admin 자신도 사이트 device로 로그인 불가 → 거부 (`CLIENT_008`). 차단 전 다른 device를 먼저 추가하거나 같은 사이트에 다른 APPROVED device가 1개 이상 존재해야 함.
- 설명: 특정 device를 차단한다. `device.status='BLOCKED'`로 전환 + `blocked_by`/`blocked_at` 기록. 차단된 device로는 누구도 로그인 불가.
- 요청:
```json
{
  "confirmText": "BLOCK_DEVICE",
  "reason": "분실 장치"
}
```
- 응답: 갱신된 장치 정보.
- 에러: `CLIENT_001` 장치 없음, `AUTH_009` admin 아님, `SEC_001` confirmText 누락, `CLIENT_008` 마지막 APPROVED device 차단 시도.
- 감사 로그: `user_log INSERT (log_type='DEVICE', title='BLOCK', severity='WARN', content={...reason, ...})`.

### CLIENT-006 POST `/admin/client-devices/{clientDeviceId}/unblock`
- 권한 규칙 (정책 D1-a):
  - **admin only** (manager X).
  - 관리자 작업 2차 확인을 요구한다.
- 설명: 차단된 장치를 다시 허용한다 (`device.status='APPROVED'` 복귀 + `blocked_by`/`blocked_at` NULL 처리).
- 요청:
```json
{
  "confirmText": "UNBLOCK_DEVICE"
}
```
- 응답: 갱신된 장치 정보.
- 에러: `CLIENT_001` 장치 없음, `AUTH_009` admin 아님, `SEC_001` confirmText 누락.
- 감사 로그: `user_log INSERT (log_type='DEVICE', title='UNBLOCK', severity='INFO')`.

### CLIENT-013 PATCH `/api/v1/admin/client-devices/{clientDeviceId}/revoke` (NEW)
- 적용 단계: 1차 MVP (정책 D6-b)
- 권한 규칙: 해당 사이트의 `admin`만 (manager X).
- 설명: admin이 device 권한을 일시적으로 해제한다. `device.status='REVOKED'`로 전환. 재승인 필요 (CLIENT-011 호출 시 REVOKED → APPROVED 복귀 가능).
- BLOCKED와 차이:
  - **BLOCKED** (CLIENT-005): 차단. CLIENT-006 (unblock)으로만 해제. 분실·해킹 의심 등 영구적·악의적 사유
  - **REVOKED** (CLIENT-013): 권한 해제. CLIENT-011 (approve) 재호출로 복귀. 일시적·운영적 사유 (예: 임시 점검, 재인증 요구)
- 사이트 lock-out 보호 (CLIENT-005와 동일): 사이트 마지막 APPROVED device REVOKE 시도 시 `CLIENT_008` 거부.
- 요청:
```json
{
  "confirmText": "REVOKE_DEVICE",
  "reason": "임시 점검을 위한 권한 회수"
}
```
- 응답: 갱신된 장치 정보 (status='REVOKED').
- 에러: `CLIENT_001` 장치 없음, `AUTH_009` admin 아님, `SEC_001` confirmText 누락, `CLIENT_008` 마지막 APPROVED device REVOKE 시도, `CLIENT_010` 이미 REVOKED 상태.
- 감사 로그: `user_log INSERT (log_type='DEVICE', title='REVOKE', severity='WARN', content={...reason, ...})`.

## 8. Jobs (`/jobs`)

| API ID | Method | URI | 설명 | 인증 |
| --- | --- | --- | --- | --- |
| JOB-001 | GET | `/jobs` | 저장 작업 목록 조회 | O |
| JOB-002 | POST | `/jobs` | 작업 저장 | O |
| JOB-003 | GET | `/jobs/{jobId}` | 작업 상세 조회 | O |
| JOB-004 | PUT | `/jobs/{jobId}` | 작업 수정 | O |
| JOB-005 | DELETE | `/jobs/{jobId}` | 작업 삭제 | O |
| JOB-006 | POST | `/jobs/{jobId}/execute` | 작업 실행 | O |
| JOB-007 | POST | `/jobs/{jobId}/validate` | 작업 실행 전 검증 | O |
| JOB-008 | POST | `/jobs/{jobId}/execute/batch` | 선택 로봇 대상 작업 일괄 실행 | O |
| JOB-009 | POST | `/jobs/{jobId}/preview` | 실행 단계 미리보기 | O |
| JOB-010 | POST | `/jobs/{jobId}/smart-skill` | 빠른실행 카드 등록 (`recipe.smartskill=true`) | O |
| JOB-011 | DELETE | `/jobs/{jobId}/smart-skill` | 빠른실행 카드 해제 (`recipe.smartskill=false`) | O |
| JOB-012 | GET | `/smart-skills` | 빠른실행 카드 목록 조회 | O |

> **UI 드래그앤드롭 편집**: 블록 에디터에서 step 순서를 변경하고 저장하면 JOB-004 PUT이 정책 3-c에 따라 `copy_from = 원본 recipe_id`로 새 recipe + 새 recipe_step을 생성한다. 별도 FLOW API 없이 JOB-004로 일원화.

> **2차 MVP 후보 — Grid 패턴 도구**: 행/열/층 offset 기반 박스 배열 자동화(포장 시나리오 핵심)는 2차 MVP에서 도입 검토. SQL 신규 테이블(`job_grid`) + GRID-001~004 API 4종 함께 설계 예정. 1차 MVP는 step별 명시 좌표로 구현.

### JOB-001 GET `/jobs`
- 권한 규칙:
  - `admin`, `manager`, `operator`가 자기 사업장 범위에서 조회할 수 있다.
  - `operator`는 본인 작업과 실행 가능한 공유 작업만 조회한다.
- 쿼리 파라미터:
  - `keyword`
  - `page`
  - `size`
- 응답 필드:
  - `jobId`
  - `ownerUserId`
  - `name`
  - `description`
  - `editorMode`
  - `status`: `recipe.status` ∈ `DRAFT` / `PUBLISHED` / `ARCHIVED` (라이프사이클)
  - `copyFromJobId`: `recipe.copy_from` (자기 참조 BIGINT, nullable — 원본 recipe에서 복제된 경우만)
  - `createdAt`
  - `updatedAt`

```json
// Response
{
  "success": true,
  "data": {
    "items": [
      {
        "jobId": 401,
        "ownerUserId": "0196...userUuid",
        "name": "포장 시나리오 A",
        "description": "기본 포장 작업",
        "editorMode": "SEQUENTIAL",
        "status": "PUBLISHED",
        "copyFromJobId": null,
        "createdAt": "2026-04-15T14:00:00+09:00",
        "updatedAt": "2026-04-16T08:30:00+09:00"
      }
    ],
    "page": 0,
    "size": 20,
    "totalElements": 1,
    "totalPages": 1
  },
  "error": null
}
```

### JOB-002 POST `/jobs`
- 권한 규칙:
  - `admin`, `manager`, `operator`가 수행할 수 있다.
  - 각 역할은 자기 권한 범위의 작업만 생성/수정/삭제할 수 있다.
- 라이프사이클(`recipe.status`):
  - 신규 생성 시 기본값 `DRAFT`. 명시적 발행(별도 PATCH 또는 본 API의 `status` 필드)으로 `PUBLISHED`, 폐기 시 `ARCHIVED`로 전이.
  - `smartskill` 필드(기본 `false`)는 PUBLISHED 레시피를 실시간 제어 패널의 "빠른실행" 카드에 노출할지 여부.
- `editorMode` 정책:
  - **1차 MVP**: `editorMode="SEQUENTIAL"`만 사용한다. 사용자는 순차 steps 배열로 작업을 정의한다.
  - **UI 드래그앤드롭 순서 변경**: 클라이언트가 step 순서를 자유롭게 재배치하고 **저장(JOB-004 PUT)** 호출 시 서버가 정책 3-c에 따라 `copy_from = 원본 recipe_id`로 새 recipe + 새 recipe_step 생성. 원본은 불변. 별도 FLOW API 없음.
- 좌표·조인트각 동시 저장 정책: 사용자가 TCP 좌표(`posX/Y/Z + rotX/Y/Z`) 또는 `jointAngles` 중 한쪽만 입력하면 서버가 정기/역기구학으로 누락된 표현을 계산하여 두 표현을 모두 NOT NULL로 저장한다(아래 example은 둘 다 채워진 결과).

```json
// Request
{
  "name": "포장 시나리오 A",
  "description": "기본 포장 작업",
  "editorMode": "SEQUENTIAL",
  "steps": [
    {
      "stepOrder": 1,
      "actionType": "PICK",
      "posX": 0.0,
      "posY": 0.0,
      "posZ": 0.0,
      "rotX": 0.0,
      "rotY": 0.0,
      "rotZ": 0.0,
      "motionType": "MOVE_L",
      "speed": 0.25,
      "acceleration": 0.5,
      "blendRadius": 0.0,
      "jointAngles": {
        "j1": 0.0,
        "j2": 0.0,
        "j3": 0.0,
        "j4": 0.0,
        "j5": 0.0,
        "j6": 0.0
      },
      "gripAction": "CLOSE",
      "waitMs": 300
    },
    {
      "stepOrder": 2,
      "actionType": "PLACE",
      "posX": 20.0,
      "posY": 10.0,
      "posZ": 5.0,
      "rotX": 0.0,
      "rotY": 0.0,
      "rotZ": 0.0,
      "motionType": "MOVE_L",
      "speed": 0.25,
      "acceleration": 0.5,
      "blendRadius": 0.0,
      "jointAngles": {
        "j1": 10.0,
        "j2": 20.0,
        "j3": 5.0,
        "j4": 0.0,
        "j5": 0.0,
        "j6": 0.0
      },
      "gripAction": "OPEN",
      "waitMs": 300
    }
  ]
}
```

### JOB-003 GET `/jobs/{jobId}`
- 응답 필드:
  - `jobId`
  - `ownerUserId`
  - `name`
  - `description`
  - `editorMode`
  - `status`: `recipe.status` ∈ `DRAFT` / `PUBLISHED` / `ARCHIVED`
  - `copyFromJobId`: `recipe.copy_from` (nullable BIGINT, 원본 recipe 추적용)
  - `steps`: 각 step에는 `stepOrder`, `actionType`, `posX/Y/Z`, `rotX/Y/Z`(NOT NULL), `motionType`, `speed`, `acceleration`, `blendRadius`, `jointAngles`(NOT NULL), `gripAction`, `waitMs` 필드가 포함된다.
  - `createdAt`
  - `updatedAt`

### JOB-004 PUT `/jobs/{jobId}`
- `POST /jobs`와 동일한 payload 구조를 사용한다.
- **편집 시맨틱(운영 정책 3-c)**: 본 API는 원본 recipe를 in-place 수정하지 않는다. 서버는 `copy_from = 원본_recipe_id`를 가진 새 `recipe` + 새 `recipe_step`을 생성하고, **변경된 step만** 새 `step` 레코드를 만들며 미변경 step은 기존 `step_id`를 재사용한다. 응답 `jobId`는 새로 생성된 recipe의 ID이다(클라이언트는 후속 호출에서 새 ID 사용). 원본 recipe는 불변.
- **수정 잠금(운영 정책 5-a)**: 대상 recipe에 대해 `EXISTS recipe_log WHERE recipe_id=:jobId AND status='RUNNING'`이면 `ROBOT_002`(또는 `RESOURCE_001`)로 거부한다. 실행 중 정의 변경 차단.

### JOB-005 DELETE `/jobs/{jobId}`
- 설명: 저장된 작업 정의를 폐기(`status='ARCHIVED'`)한다. 물리 삭제 X.
- 제약:
  - **수정 잠금(운영 정책 5-a)**: 실행 중(`recipe_log.status='RUNNING'`) recipe는 폐기할 수 없다.
  - **이력 보존(운영 정책 2-b)**: 폐기 후에도 `robot_recipe` 행은 유지된다(`ON DELETE RESTRICT`). 실행 시도 시 JOB-006이 사전 차단.
  - 실행 이력 보존을 위해 물리 삭제는 수행하지 않는다.
- 응답:

```json
{
  "success": true,
  "data": null,
  "error": null
}
```

설계 메모:
- 1차 MVP 저장 payload는 순차형 `steps` 배열을 기준으로 한다.
- API DTO와 SQL `step` 테이블 매핑:
  - `actionType` ↔ `step.action_type`, `motionType` ↔ `step.motion_type`
  - `jointAngles.j1~j6` ↔ `step.motor1~motor6` (정형 컬럼)
  - 그 외 가변 필드(`posX/Y/Z`, `rotX/Y/Z`, `speed`, `acceleration`, `blendRadius`, `gripAction`, `waitMs`)는 모두 `step.params_json` JSONB 컬럼에 동일 키 이름으로 저장. action_type/motion_type별로 필수 키 집합이 다르므로 정형 컬럼 대신 유연 스키마 채택.
- `motionType`, `speed`, `acceleration`, `blendRadius`는 실제 로봇 이동 품질과 안전 검증에 필요한 필드이며, 미입력 시 서버 기본값을 적용하더라도 `JOB-007`에서 최종 검증한다(어플리케이션이 JSON 파싱 후 `robot_model` 활성 기능·허용 범위와 비교).
- 2차 MVP 후보: `gridId` 키는 GRID 도구 도입 시 `step.params_json`에 옵션 추가 예정 (포장 시나리오 박스 배열).

신규 확장 API 공통 응답 규칙:
- 생성 API는 생성된 리소스의 식별자와 핵심 표시 필드, `createdAt`을 반환한다.
- 수정 API는 수정된 리소스의 식별자와 `updatedAt`을 반환한다.
- 삭제 API는 공통 응답 형식의 `data: null`을 반환한다.
- 목록 API는 공통 페이지 응답 형식을 사용한다. 단, 작업 내부 하위 리소스처럼 개수가 제한적인 경우 `items` 배열만 반환할 수 있다.
- 삭제 시 다른 리소스가 참조 중이면 `RESOURCE_001`로 실패 처리한다.

### JOB-006 POST `/jobs/{jobId}/execute`
- 권한 규칙 (2026-04-30 개편):
  - `admin`, `manager`, `operator` 모두 호출 가능. 작업 실행은 operator의 핵심 기능 (어떤 작업을 시작할지 선택)이며, 대상 로봇·작업 접근 가능 범위는 역할별로 다르다.
  - **로봇 스코프 검증** (정책 RG-1 group-bound):
    - `admin`: 사이트 전체 로봇 실행 가능.
    - `manager`: `robot.group_id ∈ user.user_group` 인 로봇만.
    - `operator`: `robot.group_id ∈ user.user_group` + `robot_recipe.user_id = JWT.sub` (본인 할당 작업)만 실행 가능.
    - 위반 시 `AUTH_009`.
  - **작업(`recipe`) 접근 범위**:
    - `operator`: **본인에게 할당된 작업만** 실행 가능 (`robot_recipe.user_id = JWT.sub` 매핑). 작업 자체를 만들 권한은 없음.
    - `manager`: 본인 그룹 operator 작업 또는 본인이 만든 작업.
    - `admin`: 사이트 범위 모든 작업.
  - 요청 장치는 화이트리스트 검증 통과해야 한다 (JWT 클레임 `webauthnCredentialId` + `device_type` ∈ {PC, TABLET}).
- **사전 할당 가드**: `robot_recipe (robot_id, recipe_id)` 매핑이 존재해야 한다. 없으면 `RESOURCE_001`로 거부.
- **recipe.status × robot.operation_status 매트릭스 (운영 정책 1-a / 2-b)**:

| recipe.status | 허용되는 robot operation_status | 거부 코드 |
|---|---|---|
| `DRAFT` | `MAINTENANCE`만 (정비 모드 시범 실행) | 그 외 → `ROBOT_002` |
| `PUBLISHED` | `IDLE` | 그 외 → `ROBOT_002` |
| `ARCHIVED` | (모두 거부) | 항상 `ROBOT_002` |

- **단일 실행 가드(운영 정책 4)**: `robot_status.operation_status IN ('RUNNING','PAUSED')`면 `ROBOT_002`로 거부한다. 동일 로봇 동시 다중 실행 차단(advisory lock과 별도, 어플리케이션 사전 체크).
- 성공 시 서버는 `recipe_log` INSERT (`status='RUNNING'`, `title='EXECUTION_START'`) + `robot_status.operation_status='RUNNING'` UPDATE를 트랜잭션 내 수행.
- `Idempotency-Key` 헤더를 필수로 요구한다 (`idempotencyKeys.scope=JOB_EXECUTE`).
- 같은 사용자가 같은 작업을 반복 실행 요청하는 경우 중복 실행을 막기 위해 `idempotencyKeys`와 실행 중 상태를 함께 확인한다.
- 사용자/작업/로봇/IP 기준 rate limit을 적용한다.
- PRESET-006 recall이 진행 중인 로봇에는 `ROBOT_002`(`Robot command rejected`)로 거부한다(같은 로봇 동시 모션 명령 방지).

```json
// Request
{
  "robotId": "01963f6b-0f0b-7f2c-9b2d-1b5f3e9b2001",
  "repeatCount": 3
}
```

- 응답 필드:
  - `robotRecipeId` (= `robot_recipe.robot_recipe_id`, BIGINT 직렬화 string)
  - `robotId`
  - `robotName`
  - `recipeId`
  - `recipeName`
  - `status` (마지막 `recipe_log.status` — RUNNING)
  - `repeatCount`
  - `startedAt`
- 실행 요청자는 인증 정보에서 서버가 식별하고 `recipe_log.user_id`(실행자)로 저장한다 (할당자 `robot_recipe.user_id`와 다를 수 있음).
- 서버는 실행 전 `JOB-007`과 동일한 기준으로 작업 단계의 `actionType`, `gripAction`, `motionType`, `speed`, `acceleration`, `blendRadius`, 음성/그리퍼 등 기능 요구사항이 대상 로봇 모델의 활성 기능 목록과 허용 범위에 포함되는지 검증한다.
- 대상 로봇 모델이 지원하지 않는 기능이 포함된 작업이면 실행을 시작하지 않고 `ROBOT_002`로 실패 처리한다.

```json
// Response
{
  "success": true,
  "data": {
    "executionId": "01963f6b-0f0b-7f2c-9b2d-1b5f3e9b3001",
    "robotId": "01963f6b-0f0b-7f2c-9b2d-1b5f3e9b2001",
    "robotName": "포장 로봇 1호기",
    "jobId": "01963f6b-0f0b-7f2c-9b2d-1b5f3e9b4001",
    "jobName": "포장 시나리오 A",
    "status": "RUNNING",
    "repeatCount": 3,
    "startedAt": "2026-04-16T09:08:00+09:00"
  },
  "error": null
}
```

### JOB-007 POST `/jobs/{jobId}/validate`
- 설명: 저장된 작업을 특정 로봇 기준으로 실행 가능한지 사전 검증한다.
- 실행 버튼을 누르기 전 프론트에서 검증 결과를 표시하기 위한 API이다.
- 실제 실행 요청인 `JOB-006`도 동일한 검증을 다시 수행해야 한다.

```json
// Request
{
  "robotId": "01963f6b-0f0b-7f2c-9b2d-1b5f3e9b2001"
}
```

- 검증 항목:
  - 작업 단계 존재 여부
  - `actionType`, `gripAction`, `motionType` 허용값 여부
  - 대상 로봇 모델의 기능 지원 여부
  - 좌표, 회전값, 관절각 데이터 형식 및 범위
  - `speed`, `acceleration`, `blendRadius` 허용 범위
  - 대상 로봇의 현재 상태가 실행 가능한 상태인지 여부
  - 목표 좌표 도달 가능 여부

```json
// Response
{
  "success": true,
  "data": {
    "valid": false,
    "errors": [
      {
        "code": "JOB_004",
        "target": "steps[1].speed",
        "message": "이동 속도가 허용 범위를 초과했습니다."
      }
    ],
    "warnings": [
      {
        "code": "JOB_004",
        "target": "steps[2].blendRadius",
        "message": "blendRadius가 0이므로 waypoint에서 정지 후 이동합니다."
      }
    ]
  },
  "error": null
}
```

### JOB-008 POST `/jobs/{jobId}/execute/batch`
- 설명: 같은 작업을 선택한 여러 로봇에 일괄 실행 요청한다.
- 권한 규칙:
  - `admin`, `manager`, `operator` 모두 호출 가능하나, 로봇 스코프 검증 (정책 RG-1):
    - `admin`: 사이트 전체 로봇.
    - `manager`: `robot.group_id ∈ user.user_group` 인 로봇만.
    - `operator`: `robot.group_id ∈ user.user_group` + `robot_recipe.user_id = JWT.sub` 인 본인 할당 작업·로봇만.
  - 위반 시 `AUTH_009`.
  - 스코프 밖 `robotId`는 해당 로봇별 결과에서 `AUTH_009`로 실패 처리하고 실행 이력을 생성하지 않는다.
  - 요청 장치는 화이트리스트 검증 통과해야 한다 (JWT 클레임 `webauthnCredentialId` + `device_type` ∈ {PC, TABLET}, 정책 D8).
- `Idempotency-Key` 헤더를 필수로 요구한다 (`idempotencyKeys.scope=JOB_EXECUTE`).
- 서버는 각 로봇별로 `JOB-007`과 동일한 검증을 수행하고, 실행 가능한 로봇만 실행 이력을 생성한다.
- 대상 로봇 중 일부가 실패해도 성공한 로봇의 실행은 유지하며, 실패 사유를 로봇별로 반환한다.
- 다중 로봇 작업 실행은 같은 작업 정의를 여러 로봇에 배정하는 기능이며, 로봇 간 동기화/협업 동작은 별도 확장 범위로 둔다.

```json
// Request
{
  "robotIds": [
    "01963f6b-0f0b-7f2c-9b2d-1b5f3e9b2001",
    "01963f6b-0f0b-7f2c-9b2d-1b5f3e9b2002"
  ],
  "repeatCount": 3,
  "confirmText": "EXECUTE_SELECTED_ROBOTS"
}
```

```json
// Response
{
  "success": true,
  "data": {
    "jobId": "01963f6b-0f0b-7f2c-9b2d-1b5f3e9b4001",
    "jobName": "포장 시나리오 A",
    "results": [
      {
        "robotId": "01963f6b-0f0b-7f2c-9b2d-1b5f3e9b2001",
        "robotName": "포장 로봇 1호기",
        "accepted": true,
        "executionId": "01963f6b-0f0b-7f2c-9b2d-1b5f3e9b3001",
        "status": "RUNNING"
      },
      {
        "robotId": "01963f6b-0f0b-7f2c-9b2d-1b5f3e9b2002",
        "robotName": "포장 로봇 2호기",
        "accepted": false,
        "executionId": null,
        "status": "REJECTED",
        "message": "대상 로봇 모델이 작업에 필요한 그리퍼 기능을 지원하지 않습니다."
      }
    ]
  },
  "error": null
}
```

### JOB-009 POST `/jobs/{jobId}/preview`
- 설명: 작업 단계의 좌표를 미리 계산하여 시각화·검증한다.
- 실제 로봇을 움직이지 않으며, `JOB-007` 검증 전에 화면 확인용으로 사용한다.
- 응답은 좌표·조인트각 두 표현을 모두 포함하며, 입력에 한쪽만 있을 경우 정기/역기구학으로 보충된 값을 반환한다.

```json
// Request
{
  "robotId": "01963f6b-0f0b-7f2c-9b2d-1b5f3e9b2001"
}
```

```json
// Response
{
  "success": true,
  "data": {
    "steps": [
      {
        "stepOrder": 1,
        "actionType": "MOVE",
        "posX": 0.0,
        "posY": 0.0,
        "posZ": 0.0,
        "rotX": 0.0,
        "rotY": 180.0,
        "rotZ": 0.0,
        "jointAngles": {"j1":0,"j2":-90,"j3":90,"j4":-90,"j5":-90,"j6":0},
        "motionType": "MOVE_J",
        "speed": 0.5,
        "acceleration": 0.5,
        "blendRadius": 0.0
      }
    ]
  },
  "error": null
}
```

### JOB-010 POST `/jobs/{jobId}/smart-skill`
- 설명: 작업을 실시간 제어 패널의 빠른실행(SmartSkill) 카드 영역에 등록한다. `recipe.smartskill=true`로 토글.
- 권한 규칙:
  - `admin`: 사이트 범위 모든 작업.
  - `manager`: 본인 그룹 작업 또는 본인이 작성한 작업.
  - `operator`: 본인 작성·할당 작업만.
  - 스코프 위반 시 `AUTH_009`.
- 처리:
  - 대상 recipe가 존재하고 `recipe.status='PUBLISHED'`이어야 함. DRAFT/ARCHIVED는 `ROBOT_002`로 거부 (빠른실행은 운영 중인 작업에만).
  - `UPDATE recipe SET smartskill = true WHERE recipe_id = :jobId`.
  - 이미 `smartskill=true`이면 idempotent — 200 응답 반환.
- 응답: 갱신된 작업 요약 (JOB-001 응답 구조 + `smartskill: true`).
- 에러:
  - `AUTH_009`, `JOB_001` (작업 없음), `ROBOT_002` (DRAFT/ARCHIVED 상태)

### JOB-011 DELETE `/jobs/{jobId}/smart-skill`
- 설명: 빠른실행 카드 등록을 해제한다. `recipe.smartskill=false`로 토글.
- 권한 규칙: JOB-010과 동일.
- 처리:
  - `UPDATE recipe SET smartskill = false WHERE recipe_id = :jobId`.
  - 이미 `smartskill=false`이면 idempotent.
- 응답: 공통 응답 형식 `data: null`.
- 에러:
  - `AUTH_009`, `JOB_001`

### JOB-012 GET `/smart-skills`
- 설명: 사용자가 접근 가능한 빠른실행 카드 목록을 조회한다. 실시간 제어 패널의 빠른실행 영역에서 호출.
- 권한 규칙:
  - `admin`: 사이트 범위 모든 SmartSkill 카드.
  - `manager`: 본인 그룹 작업·본인이 작성한 작업 중 `smartskill=true`인 카드.
  - `operator`: 본인 작성·할당 작업 중 `smartskill=true`인 카드.
- 쿼리 파라미터:
  - `keyword` (선택, 작업명 부분 일치)
- 응답: 카드 표시용 minimum payload (목록은 작아 페이지 없이 `items[]`만).
  - `jobId`
  - `name`
  - `description`
  - `editorMode`
  - `updatedAt`
- 실행은 기존 `JOB-006 POST /jobs/{jobId}/execute`로 수행 (별도 SmartSkill 실행 API 없음).

```json
// Response
{
  "success": true,
  "data": {
    "items": [
      {
        "jobId": 401,
        "name": "포장 시나리오 A",
        "description": "기본 포장 작업",
        "editorMode": "SEQUENTIAL",
        "updatedAt": "2026-04-16T08:30:00+09:00"
      }
    ]
  },
  "error": null
}
```

## 9. Executions (`/executions`)

| API ID | Method | URI | 설명 | 인증 |
| --- | --- | --- | --- | --- |
| EXEC-001 | GET | `/executions` | 실행 이력 및 단순 로그 조회 | O |
| EXEC-002 | GET | `/executions/{executionId}` | 실행 이력 상세 조회 | O |

### EXEC-001 GET `/executions`
- 설명: 1차 MVP에서 작업 실행 이력과 화면 확인용 단순 로그를 조회한다.
- 데이터 출처: `recipe_log` 시계열을 `robot_recipe_id`로 그룹핑하여 실행 단위 요약. `status` 응답값은 같은 그룹 내 마지막 `recipe_log.status`를 직접 반환(추론 로직 X).
- 권한 규칙:
  - `admin`, `manager`만 자기 사업장 범위에서 조회할 수 있다.
  - `manager`는 본인 그룹 장비 이상 여부 판단을 위해 장치/작업 상세 참조를 포함해 조회한다.
  - `operator`는 작업 이력/상세 로그 API에 접근할 수 없다.
  - `operator`에게는 작업 이력/상세 로그 API를 노출하지 않는다.
- 쿼리 파라미터:
  - `robotId`
  - `jobId`
  - `status` ∈ `RUNNING` / `SUCCESS` / `FAILED` / `STOPPED` / `PAUSED`
  - `from`
  - `to`
  - `jobName`
  - `page`
  - `size`
- 응답 필드:
  - `executionId` (= `robot_recipe.robot_recipe_id`)
  - `robotId`
  - `robotName`
  - `jobId`
  - `jobName`
  - `status` ∈ `RUNNING` / `SUCCESS` / `FAILED` / `STOPPED` / `PAUSED` (마지막 `recipe_log.status` 직접 매핑)
  - `repeatCount`
  - `startedAt`
  - `endedAt`
- 목록 응답은 공통 페이지 응답 형식을 사용한다.
- 비고:
  - 이 API는 1차 MVP의 단순 로그 확인 용도이며, 오류/경고/유지보수 이벤트의 알림 전달과 확인 처리는 `ALERT-001`, `ALERT-002`에서 담당한다.

### EXEC-002 GET `/executions/{executionId}`
- 권한 규칙:
  - `admin`, `manager`만 자기 사업장 범위에서 조회할 수 있다.
  - `manager`는 본인 그룹 장치 로그와 작업 로그를 함께 확인할 수 있다.
  - `operator`는 상세 실행 로그에 접근할 수 없다.
  - `operator`에게는 상세 실행 로그를 노출하지 않는다.
- 응답 필드:
  - `executionId` (= `robot_recipe.robot_recipe_id`)
  - `robotId`
  - `robotName`
  - `jobId`
  - `jobName`
  - `status` ∈ `RUNNING` / `SUCCESS` / `FAILED` / `STOPPED` / `PAUSED` (마지막 `recipe_log.status` 직접 매핑)
  - `repeatCount`
  - `startedAt`
  - `endedAt`
  - `triggeredBy` (= `recipe_log.user_id`, 실행자. `robot_recipe.user_id`=할당자와 다름에 주의)
  - `resultMessage`
  - `stepLogs`

`stepLogs` 응답 필드:
  - `stepLogId`
  - `stepOrder`
  - `actionType`
  - `status`
  - `startedAt`
  - `endedAt`
  - `durationMs`
  - `message`
  - `errorCode`

---

## 10. Alerts (`/alerts`)

| API ID | Method | URI | 설명 | 인증 |
| --- | --- | --- | --- | --- |
| ALERT-001 | GET | `/alerts` | 알림 목록 조회 (시스템 알림 + 사업장 공지) | O |
| ALERT-002 | PATCH | `/alerts/{alertId}/ack` | 알림 확인 처리 | O |
| ALERT-003 | POST | `/sites/{siteId}/announcements` | 사업장 관리자 공지 발송 (모바일·웹) | O |
| ALERT-004 | GET | `/sites/{siteId}/announcements/sent` | 본인이 발송한 공지 (관리자 발신함) | O |

> **1차 MVP 알림 채널 정책 (정책 AL-1, 2026-05-11)**: 외부 채널(이메일/SMS) 알림은 1차 MVP 범위에 포함하지 않는다. 인앱 알림(`alert_receiver` 행 생성) + WebSocket push(WS-003)만 사용. 외부 채널·배송 이력 API(NOTIF-001~007, DELIVERY-001~003)는 폐기 — 외부 알림이 필요한 시나리오는 2차 MVP 확장 후보.

> **알림 메타 조인 규칙 (정책 AL-2, 2026-05-11)**: `alert` 테이블에는 발신자(`sender_id`)와 근거 데이터 polymorphic 참조(`log_id`+`log_type`)만 저장한다. 시스템 알림 메타(`siteId`/`robotId`/`executionId`/`jobId`/`stepOrder`/`errorCode`)는 백엔드가 `log_id`+`log_type`으로 `user_log`/`recipe_log` 조인 후 응답에 펼친다. ANNOUNCEMENT 대상(`targetUserId`/`targetGroupId`)은 alert에 저장하지 않고 발송 시점에 `alert_receiver` 행 펼침으로 처리.

### ALERT-001 GET `/alerts`
- 설명: 알림 목록을 조회한다. **1차 구현은 공지(`alertType=ANNOUNCEMENT`) 중심으로 본인 수신자 행(`alert_receiver.user_id=:me`)만 반환**하며, 시스템 오류/경고/유지보수 이벤트의 범위 조회는 2차에서 확장한다.
- 권한 규칙:
  - `admin`, `manager`, `operator` 모두 본인 수신 알림을 조회한다.
  - `operator`는 본인 수신 알림만 조회한다.
  - `manager`의 그룹 범위 시스템 알림 조회는 2차 확장 항목이다.
- 쿼리 파라미터:
  - `robotId` — `log_id+log_type` 조인 후 필터
  - `siteId`
  - `alertType`: `ERROR` / `WARNING` / `MAINTENANCE` / `ANNOUNCEMENT` (1차 구현은 단일 값)
  - `severity`
  - `errorCode`: 도메인 에러 코드(예: `RB-007`로 Free Drive 자동 해제 알림만 추출) — `log_id` 조인
  - `executionId`: 특정 실행과 연결된 알림만 조회(`admin`, `manager`) — `log_id`(RECIPE_LOG) 조인
  - `senderId`: 특정 발신자가 보낸 알림만 조회 (`"SYSTEM"` 또는 user.user_id 문자열)
  - `isRead`: 본인 `alert_receiver.is_read` 기준 미확인/확인 필터
  - `from` (2차)
  - `to` (2차)
  - `page` (2차)
  - `size` (2차)
  - `limit` (1차, 기본 50, 최대 100)
- 응답 필드 (`alert` 테이블 컬럼 + `log_id` 조인 펼침 + `alert_receiver` 본인 행):
  - `alertId` (= `alert.alert_id`, BIGINT 직렬화 string)
  - `senderId` (= `alert.sender_id`, `"SYSTEM"` 또는 user.user_id UUID 문자열)
  - `senderName` (`senderId='SYSTEM'`이면 `null`, 아니면 user 조인으로 표시명)
  - `alertType` (= `alert.alert_type`)
  - `severity`
  - `title`
  - `content`
  - `logId` (= `alert.log_id`, 근거 데이터 ID. BIGINT 직렬화 string. nullable)
  - `logType` (= `alert.log_type`, `USER_LOG` | `RECIPE_LOG` | null)
  - `siteId` / `robotId` / `executionId` / `jobId` / `stepOrder` / `errorCode` — `log_id`+`log_type` 조인으로 펼친 필드 (admin/manager 전용, 시스템 알림에서만 의미)
  - `isRead` (= `alert_receiver.is_read`, 본인 수신자 행 기준)
  - `readAt` (= `alert_receiver.read_at`, `is_read=true`일 때만 not null)
  - `createdAt` (= `alert.created_at`)

목록 응답은 `{ items: [...] }` 형식을 사용한다.
- 비고:
  - 1차 MVP에서는 `siteId`를 필수로 받아 승인 WebAuthn 장치 세션과 사이트 ACTIVE 멤버십을 함께 검증한다.
  - 2차 MVP 이후 오류/경고/유지보수 이벤트의 로봇·실행·작업 참조 필터와 페이지네이션을 확장한다.
  - 외부 채널(이메일/SMS) 배송 이력은 1차 MVP 미지원 (정책 AL-1).

### ALERT-002 PATCH `/alerts/{alertId}/ack`
- 특정 알림의 **내 수신자 행** 확인 여부를 갱신한다 (`alert_receiver.is_read=true`, `read_at=now()`).
- 권한 규칙:
  - `admin`, `manager`, `operator`가 수행할 수 있다.
  - 사용자는 자신에게 생성된 `alert_receiver.user_id=:me` 행만 확인 처리할 수 있다.
  - `manager`는 본인 그룹 범위 알림만 조회/확인할 수 있고, 다른 사용자의 확인 상태를 대신 변경할 수 없다.
- 확인 처리 사용자는 인증 정보에서 서버가 식별하고 `alert_receiver.is_read=true`, `read_at=now()`로 저장한다. `alert`에는 전역 확인 상태를 두지 않는다.

### ALERT-003 POST `/sites/{siteId}/announcements`
- 설명: 사업장 관리자(또는 그룹 매니저)가 직원에게 즉시 공지(`alertType=ANNOUNCEMENT`)를 발송한다. 모바일 viewport `/mobile` 라우트에서 외부망 사용을 주 시나리오로 한다 (별도 앱 X — 같은 React 앱).
- 권한 규칙 (1차 MVP 3-역할):
  - **admin**: 사이트 전체 broadcast / 특정 그룹 / 단일 사용자 발송 가능.
  - **manager**: **본인 그룹 operator 한정** broadcast 또는 그룹 내 단일 사용자 발송. 다른 그룹·사이트 전체·다른 그룹 사용자 발송 시도 시 `ANNOUNCEMENT_005` (403).
  - **operator**: 발송 불가 (`ANNOUNCEMENT_001` 403).
  - 모든 발송자는 자기 사이트의 `user.status='ACTIVE'`이고 `user.site_id`가 해당 사이트인 멤버여야 한다.
- 요청 변경 (3-역할 그룹 정책 반영):

```json
{
  "title": "...",
  "content": "...",
  "severity": "LOW",
  "targetUserId": null,
  "targetGroupId": null
}
```

- 발송 범위 결정 (둘 다 null이면 발송자 권한 기본값):
  - admin + 둘 다 null → 사이트 전체
  - admin + targetGroupId 명시 → 해당 그룹 멤버
  - admin + targetUserId 명시 → 단일 사용자
  - manager + 둘 다 null → 본인 그룹 operator (자동)
  - manager + targetGroupId 명시 → 본인 그룹만 허용 (다른 그룹 → `ANNOUNCEMENT_005`)
  - manager + targetUserId 명시 → 본인 그룹 operator만 허용 (다른 그룹 → `ANNOUNCEMENT_005`)
- 요청 바디:
```json
{
  "title": "오늘 17:00 회식 안내",
  "content": "퇴근 후 1층 로비에서 모입니다. 가능한 분만 참여 부탁드려요.",
  "severity": "LOW",
  "targetUserId": null,
  "targetGroupId": null
}
```
  - `title` (필수, 1~200자)
  - `content` (필수, 1~2000자)
  - `severity` (옵션, 기본 `LOW`. `LOW`/`MEDIUM`/`HIGH`)
  - `targetUserId` (옵션, 단일 사용자 공지. 값 지정 시 그 사용자가 같은 사이트의 ACTIVE 멤버인지 검증. **alert 테이블에 저장하지 않고 `alert_receiver` 행 1개 펼침**)
  - `targetGroupId` (옵션, 그룹 공지. `targetUserId`와 동시에 지정 불가. **alert 테이블에 저장하지 않고 `alert_receiver` 행 N개 펼침**)
- 응답: 생성된 alert + 수신자 카운트
```json
{
  "success": true,
  "data": {
    "alertId": "1001",
    "senderId": "01963f6b-0f0b-7f2c-9b2d-1b5f3e9bs001",
    "senderName": "김사장",
    "alertType": "ANNOUNCEMENT",
    "severity": "LOW",
    "title": "오늘 17:00 회식 안내",
    "content": "퇴근 후 1층 로비에서 모입니다.",
    "recipientCount": 14,
    "createdAt": "2026-04-28T09:00:00+09:00"
  }
}
```
- 처리 흐름:
  1. **권한 검증**: 발송자가 `user.status='ACTIVE'`이고 `user.site_id=:siteId`이며 `user.authority IN ('admin','manager')`인지 확인한다. `operator`는 `ANNOUNCEMENT_001` (403).
  2. **Rate limit 검증**: 같은 발송자의 분당 발송 수 ≥ 10이면 `ANNOUNCEMENT_003` (429). Redis sliding window 권장.
  3. **입력 검증 + sanitization**:
     - 제목 1~200자, 본문 1~2000자 (서버 강제, 위반 시 `ANNOUNCEMENT_004` 400)
     - 본문에서 `<script>`/`<iframe>`/`javascript:`/`on*=` 등 위험 패턴 차단 또는 escape
     - severity enum (`LOW`/`MEDIUM`/`HIGH`) 외 거부
     - `targetUserId` 지정 시 같은 사이트의 ACTIVE 멤버인지 확인. 아니면 `ANNOUNCEMENT_002` (422).
     - `targetGroupId` 지정 시 같은 사이트의 그룹인지 확인. manager는 본인 그룹만 허용한다.
  4. **Idempotency 처리**: Redis sliding window 또는 메모리 idempotency 캐시(`Idempotency-Key` 헤더 기준, scope=`ANNOUNCEMENT_SEND`)로 같은 키 재요청 시 첫 응답 그대로 반환. (정책 AL-6 — Robot RG-7 결정 후 인프라 구체화)
  5. **`alert` insert** (`alert_type='ANNOUNCEMENT'`, `sender_id=:me_user_id`, `log_id=NULL`, `log_type=NULL`, `severity`, `title`, `content`). 공지는 근거 데이터가 없으므로 log_id/log_type은 NULL.
  6. **`alert_receiver` expand**: 사이트 전체/그룹/단일 대상에 맞춰 최종 수신자 row를 생성한다 (`is_read=false`, `read_at=NULL`). targetUserId/targetGroupId는 이 단계에서 펼침으로만 사용되고 별도 컬럼에 저장하지 않는다(정책 AL-2). 이후 확인 처리는 수신자 row 단위로만 수행.
  7. **WebSocket push (WS-003 `alert.created`)**: 각 수신자에게 1차 MVP부터 즉시 통지 (`/ws/alerts` 구독).
  8. **`user_log` 기록 (정책 9-a)**: `log_type='AUDIT'`, `title='ANNOUNCEMENT_SEND'`, `severity=<요청의 severity 매핑>`, `content` JSON `{"alertId":<id>, "targetUserId":<id|null>, "targetGroupId":<id|null>, "recipientCount":<n>, "ip":"...", "ua":"..."}`. 모바일 외부망 발송 가능성으로 IP·UA 기록이 특히 중요.
- 비고:
  - 자기 자신은 `targetUserId`가 본인이거나 broadcast인 경우 알림함에 포함 (발신함 분리는 ALERT-004).
  - 클라이언트(웹/모바일)는 공지 본문을 **반드시 텍스트 노드로 렌더링**하여 XSS를 차단한다. `innerHTML`/`v-html` 등 사용 금지.
  - 외부 채널 배송(이메일/SMS)은 1차 MVP 미지원 (정책 AL-1).

### ALERT-004 GET `/sites/{siteId}/announcements/sent`
- 설명: 본인이 발송한 공지 이력 (관리자 발신함).
- 권한: 해당 사이트의 `admin` 또는 `manager`. `manager`는 본인 발송 이력만 조회하며 대상 필터도 본인 그룹 operator로 제한한다.
- 쿼리: `limit`, `targetUserId`(특정 직원 대상), `targetGroupId`(특정 그룹 대상)
- 응답: ALERT-001 응답과 동일 형식 + `recipientCount` (해당 alert의 `alert_receiver` 행 카운트)
- 내부 구현: `alert WHERE alert_type='ANNOUNCEMENT' AND sender_id=:me_user_id ORDER BY created_at DESC`. `targetUserId`/`targetGroupId` 필터는 `alert_receiver` join으로 처리(공지 시점에 펼쳐진 수신자 집합으로 역추론).

## 11. Monitoring (`/monitoring`)

| API ID | Method | URI | 설명 | 인증 |
| --- | --- | --- | --- | --- |
| MON-001 | GET | `/monitoring/status` | 운영 상태 조회 | O |

### MON-001 GET `/monitoring/status`
- 권한 규칙:
  - `manager`, `admin`만 조회 가능. `operator`는 접근할 수 없다.
- 응답 필드:
  - `springBootStatus`
  - `fastApiStatus`
  - `postgresStatus`
  - `redisStatus`
  - `mqttStatus`
  - `robots`
  - `cpuUsage`
  - `memoryUsage`

---

## 12. WebSocket (`/ws`)

Base URL: `/ws`

### 연결
- 프로토콜: `WSS`
- 인증: 쿠키 기반 upgrade 검증 또는 1회용 WebSocket ticket 기반
- 권장 연결 경로:
  - `/ws/robots/{robotId}/status`: 특정 로봇 상태 구독
  - `/ws/robots/status?robotIds={robotId},{robotId}`: 다중 선택 로봇 상태 구독
  - `/ws/executions/{executionId}`: 특정 실행 진행 상태 구독
  - `/ws/executions?executionIds={executionId},{executionId}`: 다중 로봇 작업 실행 상태 구독
  - `/ws/alerts`: 알림 이벤트 구독
- 비고:
  - WebSocket은 실시간 상태 반영 전용이다.
  - 작업 실행, 중단, 저장, 수정, 삭제 요청은 REST API로 수행한다.
  - REST 요청 결과로 변경된 상태는 WebSocket 이벤트로 화면에 반영한다.
  - Access Token, Refresh Token, WebSocket ticket은 URL query string에 포함하지 않는다.
  - WebSocket ticket을 사용하는 경우 짧은 만료 시간, 1회 사용, 사용자/세션/scope 바인딩을 적용한다.

### 공통 이벤트 형식

```json
{
  "eventType": "robot.status.updated",
  "data": {},
  "sentAt": "2026-04-16T09:10:00+09:00"
}
```

### WS-001 `robot.status.updated`
- 설명: 로봇 현재 자세, 그리퍼 상태, MQTT 상태, 3D 표시용 joint angle 갱신
- 데이터 흐름: SIMULATED 어댑터(1차 MVP) / MQTT 이벤트 → Redis `robot:status:{robotId}` 갱신 → WebSocket 브로드캐스트
- PostgreSQL 동기화: 매 틱이 아닌 **이벤트 트리거** 시에만 Redis → PG 동기화 (CONNECTED/DISCONNECTED/ERROR, 작업 시작·종료, E-Stop, Free Drive, 서버 종료)
- 사용 화면:
  - 메인 대시보드
  - 실시간 제어 화면
  - 작업 저장/편집 화면의 3D 시뮬레이션 뷰어
  - 작업 실행 화면의 3D 실행 모니터
- **수신 권한 필터링**:
  - `admin`: 사이트 범위 모든 로봇 이벤트 수신
  - `manager`: 본인 그룹 로봇 이벤트만 수신
  - `operator`: **수신하지 않음** (상태 이벤트는 운영자 대상 외)

```json
{
  "eventType": "robot.status.updated",
  "data": {
    "robotId": "01963f6b-0f0b-7f2c-9b2d-1b5f3e9b2001",
    "robotStatus": "CONNECTED",
    "gripperStatus": "OPEN",
    "gripperAngle": 12.5,
    "mqttStatus": "CONNECTED",
    "currentJobId": "01963f6b-0f0b-7f2c-9b2d-1b5f3e9b4001",
    "currentPosX": 120.0,
    "currentPosY": 45.0,
    "currentPosZ": 30.0,
    "currentRotX": 0.0,
    "currentRotY": 90.0,
    "currentRotZ": 0.0,
    "currentJointAngles": {
      "j1": 12.0,
      "j2": 24.5,
      "j3": -8.0,
      "j4": 30.0,
      "j5": 18.0,
      "j6": 5.0
    },
    "freeDriveActive": false,
    "freeDriveStartedAt": null,
    "freeDriveStartedBy": null,
    "freeDriveExpiresAt": null,
    "updatedAt": "2026-04-16T09:10:00+09:00"
  },
  "sentAt": "2026-04-16T09:10:00+09:00"
}
```

- `freeDriveActive` 변화 시 즉시 이벤트가 발행되어 클라이언트 UI가 Free Drive 배지/타이머를 갱신한다.
- 자동 해제(timeout/E-Stop/disconnect) 발생 시에도 같은 이벤트로 `freeDriveActive=false`로 통지하고, 동시에 `alert.created` 이벤트로 `errorCode=RB-007` 알림을 별도 전달한다.

### WS-002 `execution.progress.updated`
- 설명: 실행 중인 작업의 현재 단계, 진행률, 상태 갱신
- 사용 화면:
  - 작업 실행 화면
- **수신 권한 필터링**:
  - `admin`: 사이트 범위 모든 실행 이벤트 수신
  - `manager`: **수신하지 않음** (1차 MVP 현 서비스에서 진행률 확인 화면 없음)
  - `operator`: **본인이 실행한 작업만** 수신 (`recipe_log.user_id == JWT.sub`)

```json
{
  "eventType": "execution.progress.updated",
  "data": {
    "executionId": "01963f6b-0f0b-7f2c-9b2d-1b5f3e9b3001",
    "robotId": "01963f6b-0f0b-7f2c-9b2d-1b5f3e9b2001",
    "jobId": "01963f6b-0f0b-7f2c-9b2d-1b5f3e9b4001",
    "status": "RUNNING",
    "currentStepOrder": 3,
    "totalSteps": 8,
    "progressPercent": 37.5,
    "message": "MOVE manager running",
    "updatedAt": "2026-04-16T09:10:00+09:00"
  },
  "sentAt": "2026-04-16T09:10:00+09:00"
}
```

### WS-003 `alert.created`
- 설명: 오류, 경고, 유지보수 알림 또는 사업장 관리자 공지(`ANNOUNCEMENT`) 발생
- 사용 화면:
  - 메인 대시보드 최근 알림
  - 알림/이벤트 화면
  - 데스크톱/태블릿: 새 알림 도착 팝업 (특히 `ANNOUNCEMENT`나 `severity=HIGH`는 강제 팝업)
- **수신 권한 필터링**:
  - `alert_receiver` 테이블에 매칭된 사용자에게만 전달 (수신자 명시 모델).
  - SYSTEM 알림은 alert 생성 시 `alert_receiver` INSERT 정책에 따라 대상자 결정 (정책 AL-2).
  - ANNOUNCEMENT는 발신자가 명시한 대상자(`alert_receiver`)에게만 전달.

```json
{
  "eventType": "alert.created",
  "data": {
    "alertId": "5001",
    "senderId": "SYSTEM",
    "senderName": null,
    "alertType": "ERROR",
    "severity": "HIGH",
    "title": "파지 감지 실패",
    "content": "1번 로봇이 대상 물체를 정상적으로 파지하지 못했습니다.",
    "logId": "3201",
    "logType": "RECIPE_LOG",
    "siteId": "01961fa0-0000-7000-9000-000000000001",
    "robotId": "01963f6b-0f0b-7f2c-9b2d-1b5f3e9b2001",
    "executionId": "01963f6b-0f0b-7f2c-9b2d-1b5f3e9b3001",
    "jobId": "01963f6b-0f0b-7f2c-9b2d-1b5f3e9b4001",
    "stepOrder": 2,
    "errorCode": "GR-003",
    "createdAt": "2026-04-16T09:15:00+09:00"
  },
  "sentAt": "2026-04-16T09:15:00+09:00"
}
```

> 시스템 알림(`senderId="SYSTEM"`)의 `siteId`/`robotId`/`executionId`/`jobId`/`stepOrder`/`errorCode`는 `logId`+`logType`으로 `recipe_log`/`user_log` 조인하여 펼친 결과다(정책 AL-2).

`ANNOUNCEMENT` 예시 (사업장 관리자 공지 broadcast):
```json
{
  "eventType": "alert.created",
  "data": {
    "alertId": "1001",
    "senderId": "01963f6b-0f0b-7f2c-9b2d-1b5f3e9bs001",
    "senderName": "김사장",
    "alertType": "ANNOUNCEMENT",
    "severity": "LOW",
    "title": "오늘 17:00 회식 안내",
    "content": "퇴근 후 1층 로비에서 모입니다. 가능한 분만 참여 부탁드려요.",
    "logId": null,
    "logType": null,
    "createdAt": "2026-04-28T09:00:00+09:00"
  },
  "sentAt": "2026-04-28T09:00:00+09:00"
}
```

> 공지(`alertType="ANNOUNCEMENT"`)는 근거 로그 데이터가 없으므로 `logId`/`logType`은 null. 수신자 펼침은 `alert_receiver` 행으로 처리되며 WS-003 이벤트는 각 수신자 세션에 개별 통지(정책 AL-2).

---

## 13. MQTT 통신 규격 (백엔드 ↔ 로봇/그리퍼)

> 1차 MVP 기본안. 실제 장비 연동 시 로봇팀과 협의 후 조정 가능. MQTT broker는 외부 인터넷에 노출하지 않으며, 운영 환경에서는 TLS 8883 + 사용자명/비밀번호 또는 클라이언트 인증서를 사용한다.

### 13.1 토픽 구조

표준 패턴: `omnikit/{robotId}/{direction}/{category}`

| direction | 발행 주체 | 의미 |
| --- | --- | --- |
| `cmd` | 백엔드(Spring Boot) | 서버 → 로봇/그리퍼 제어 명령 |
| `evt` | 로봇/그리퍼 어댑터 | 로봇/그리퍼 → 서버 이벤트/상태 |

| 토픽 | 방향 | 용도 | QoS |
| --- | --- | --- | --- |
| `omnikit/{robotId}/cmd/move` | server → robot | 모션 명령(MOVE/HOME/PICK/PLACE 단일 step) | 1 |
| `omnikit/{robotId}/cmd/gripper` | server → robot | 그리퍼 OPEN/CLOSE/HOLD/STOP | 1 |
| `omnikit/{robotId}/cmd/stop` | server → robot | 즉시 정지(우선순위 최상) | 1 |
| `omnikit/{robotId}/cmd/freedrive` | server → robot | Free Drive enable/disable | 1 |
| `omnikit/{robotId}/cmd/io` | server → robot | I/O 출력 신호 제어 | 1 |
| `omnikit/{robotId}/evt/status` | robot → server | 주기적 상태 스트림(관절각/TCP/그리퍼) | 0 |
| `omnikit/{robotId}/evt/event` | robot → server | 단계 완료/실패, E-Stop 트리거 등 이벤트 | 1 |
| `omnikit/{robotId}/evt/safety` | robot → server | 안전 한계 위반 감지 | 1 |
| `omnikit/{robotId}/evt/freedrive` | robot → server | Free Drive 상태 변화(자동 해제 포함) | 1 |
| `omnikit/system/heartbeat` | robot → server | 로봇 어댑터 heartbeat | 0 |

- `evt/status` 주기: 50~100ms 권장(3D 모델 동기화에 충분).
- 동일 토픽에 동시 publisher 금지(특히 `cmd/*`는 백엔드 단일 활성 인스턴스만 발행 — Blue/Green 배포 시 한 색상만 활성).

### 13.2 메시지 공통 봉투

모든 메시지는 JSON. 공통 envelope:

```json
{
  "messageId": "01963f6b-0f0b-7f2c-9b2d-1b5f3e9bm001",
  "timestamp": "2026-04-27T10:00:00.123+09:00",
  "correlationId": "01963f6b-0f0b-7f2c-9b2d-1b5f3e9bk001",
  "payload": {}
}
```

| 필드 | 설명 |
| --- | --- |
| `messageId` | UUID v7. 어댑터·서버 양측에서 중복 처리 방지에 사용 |
| `timestamp` | ISO 8601 with timezone |
| `correlationId` | 명령 요청 시 서버가 발급한 추적 ID. 일반적으로 `executionId` 또는 `idempotencyKey`와 동일 |
| `payload` | 토픽별 본문 |

### 13.3 토픽별 payload 예시

`cmd/move`:

```json
{
  "messageId": "...",
  "timestamp": "...",
  "correlationId": "{executionId}",
  "payload": {
    "stepOrder": 2,
    "actionType": "PICK",
    "posX": 120.5, "posY": 45.0, "posZ": 30.0,
    "rotX": 0.0, "rotY": 90.0, "rotZ": 0.0,
    "jointAngles": {"j1":10,"j2":20,"j3":-15,"j4":30,"j5":45,"j6":0},
    "motionType": "MOVE_L",
    "speed": 0.25,
    "acceleration": 0.5,
    "blendRadius": 0.0
  }
}
```

`cmd/gripper`:

```json
{ "payload": { "commandType": "CLOSE", "width": 20, "force": 40 } }
```

`cmd/stop`:

```json
{ "payload": { "reason": "USER_REQUEST" } }
```

`cmd/freedrive`:

```json
{ "payload": { "enabled": true, "timeoutSeconds": 300 } }
```

`evt/status` (50~100ms 주기):

```json
{
  "payload": {
    "robotStatus": "CONNECTED",
    "gripperStatus": "OPEN",
    "gripperAngle": 12.5,
    "currentPosX": 120.0, "currentPosY": 45.0, "currentPosZ": 30.0,
    "currentRotX": 0.0, "currentRotY": 90.0, "currentRotZ": 0.0,
    "currentJointAngles": {"j1":12,"j2":24.5,"j3":-8,"j4":30,"j5":18,"j6":5},
    "freeDriveActive": false
  }
}
```

`evt/event`:

```json
{
  "payload": {
    "eventType": "STEP_COMPLETED",
    "stepOrder": 2,
    "result": "SUCCESS",
    "errorCode": null
  }
}
```

`eventType` enum: `STEP_STARTED`, `STEP_COMPLETED`, `STEP_FAILED`, `EXECUTION_COMPLETED`, `EXECUTION_FAILED`, `EMERGENCY_STOP_TRIGGERED`, `RECONNECTED`, `DISCONNECTED`.

`evt/safety`:

```json
{
  "payload": {
    "limitId": "01963f6b-0f0b-7f2c-9b2d-1b5f3e9bs001",
    "limitType": "WORKSPACE_BOX",
    "enforcement": "TRIGGER",
    "violation": {"posX": 600, "limit": 500},
    "errorCode": "SA-002"
  }
}
```

### 13.4 명령 처리 보장

- 백엔드는 `cmd/*` 발행 시 `messageId`를 생성해 `correlationId`(executionId 또는 idempotencyKey)와 함께 publish 한다.
- 로봇 어댑터는 동일 `messageId`를 본 경우 재처리하지 않는다(idempotent).
- 명령 결과는 `evt/event`로 회신되며, 서버는 `correlationId`로 매칭하여 `executions`/`executionStepLogs`에 반영한다.
- `cmd/stop`은 다른 cmd 처리 중에도 즉시 우선 처리. 어댑터는 stop 수신 즉시 모터 락.

### 13.5 가상 로봇(SIMULATED) 정책

- SIMULATED 어댑터로 등록된 로봇(ROBOT-014로 생성, `SIM-` 시리얼 접두사 + `mqtt_topic=NULL`로 식별)은 실제 MQTT 토픽으로 명령을 발행하지 않는다.
- 서버 내부 시뮬레이터가 `cmd/*` 발행 대신 직접 `robot_status`를 갱신하고 WS-001 이벤트만 브로드캐스트한다.
- 시뮬레이터는 동일한 `evt/event` 형식의 결과를 내부적으로 생성해 실행 이력에 기록한다(실제 로봇 코드 경로 재사용).

### 13.6 인증·보안

- 운영: TLS 포트 8883 + (사용자명/비밀번호 또는 X.509 client cert).
- 1차 MVP 개발/시연: 내부망 1883 평문 허용 가능, 단 외부 노출은 절대 금지.
- 백엔드는 `cmd/*` 토픽 publish 권한, 로봇 어댑터는 본인 `robotId` 토픽의 `evt/*` publish + `cmd/*` subscribe 권한만 부여(ACL 분리).
- Blue/Green 배포 중에는 cmd 발행 모듈을 한 색상만 활성화하여 중복 명령 방지.

---

