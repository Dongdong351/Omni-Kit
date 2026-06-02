# 화면-API 매핑 + 백엔드/프론트엔드 분배 가이드

> 이 문서는 `API명세서.md`와 `화면명세서.md`를 잇는 **분배 작업표**다. 화면별 사용 API를 한 줄에 보고, 백엔드 도메인이 어떤 화면을 막고 있는지 역방향으로도 추적할 수 있다.
>
> **2026-05-11 갱신**: 정합 spec(API 87 EP + SQL 22 테이블) 기준으로 재작성. `작업분배_업무자별.md`와 동일 모델 (손지유 / 이지언 / 정지용 3명 풀스택). G1-B 폐기 도메인(SEC/SAFETY/PRESET/TOOL/IO/DEVICE/FEATURE/MODEL-FEATURE/WAYPOINT/FRAME/TRANSFORM/FLOW/OPERATOR/VERSION/MODULE/FUNCTION/TEMPLATE) 모두 반영. ROBOT-007·CLIENT-001/002·NOTIF/DELIVERY·WT·SITE-002/003·WS-015 폐기 반영. ROBOT-018/019(MAINTENANCE) + GRIPPER-001~009 + GRIPPER-MODEL-001~005 + SITE-025 + CLIENT-013 신규 반영.

---

## 1. 화면 → 사용 API 매핑 (1차 MVP 우선)

| 화면 ID | 화면명 | MVP | 1차 사용 API | 의존 도메인 | 2차+ 후보 | 비고 |
|---|---|---|---|---|---|---|
| WS-001 | 로그인 | 1차 | AUTH-002, **AUTH-018**(MFA challenge, 2차 활성 admin), **AUTH-021/022** (WebAuthn 인증) | Auth, MFA, **WebAuthn (손지유)** | — | 비밀번호 → MFA(2차 활성 시) → WebAuthn 단계. `device.status != APPROVED` 또는 미등록 시 WS-022 라우팅 |
| WS-002 | 메인 대시보드 | 1차 | DASH-001, ROBOT-001/003, WS-001(robot.status.updated) | Dashboard, Robots, WebSocket | — | |
| WS-003 | 실시간 제어 | 1차 | ROBOT-001~006/008/015~017, **ROBOT-018/019**(MAINTENANCE), **GRIPPER-007~009**(부착/탈착/상태), STT-001, WS-001 (1차 MVP는 SIMULATED 어댑터로 동작) | Robots, Grippers, STT, WebSocket | MQTT `cmd/*`/`evt/*` (2차 도입) | ⭐ 가장 무거운 화면. 안전 한계/프리셋 패널은 폐기 (G1-B). 그리퍼 부착/탈착은 MAINTENANCE 사전 진입 필수 |
| WS-004 | 작업 저장/편집 | 1차 | JOB-001~005 | Jobs | GRID (2차 후보 — 포장 시나리오 패턴 도구) | ⭐ 큰 화면. WAYPOINT/FRAME/TRANSFORM/FLOW/OPERATOR/VERSION/MODULE/FUNCTION/TEMPLATE는 G1-B 폐기. `editorMode="SEQUENTIAL"`만 사용 |
| WS-005 | 작업 실행 | 1차 | JOB-006/007/008, EXEC-001, WS-002(execution.progress.updated) | Jobs, Executions, WebSocket | JOB-009(preview) | 실행 매트릭스: `recipe.status × robot.operation_status` (정책 1-a/4) |
| WS-006 | 작업 이력 | 1차 | EXEC-001/002 | Executions | | operator 노출 X (admin/manager만) |
| WS-007 | 알림/이벤트 | 1차 | ALERT-001/002, WS-003(alert.created) | Alerts | — (NOTIF/DELIVERY 폐기, 정책 AL-1) | 알림 필터·확인 처리. 외부 채널 배송 이력은 2차 확장 후보 |
| WS-008 | 운영 모니터링 | 1차 | MON-001 | Monitoring | — | 알림 배송 이력 패널은 폐기 (정책 AL-1) |
| WS-009 | 세션 관리 | 1차 | AUTH-005/006 | Auth | | |
| ~~WS-010~~ | ~~이메일 인증~~ | ⏸ 2차 | ~~AUTH-007/008~~ | Auth | SES 통합 | 1차 MVP SES 보류 (정책 H — DB seed 부트스트랩) |
| ~~WS-011~~ | ~~비밀번호 찾기~~ | ⏸ 2차 | ~~AUTH-009/010~~ | Auth | SES + `PATCH /auth/me/password` | 1차 MVP 미구현 |
| WS-012 | 회원정보 | 1차 | AUTH-011/012, CLIENT-003 | Auth, Client | — | 회원정보(name만 수정) + 내 등록 장치 패널. 알림 채널 패널·주소 필드 폐기 (정책 user-5-b + AL-1) |
| WS-013 | 장치 관리 | 1차 | CLIENT-004/005/006, **CLIENT-011**(approve), **CLIENT-012**(잠금 해제), **CLIENT-013**(revoke, NEW) | Client, **WebAuthn (손지유)** | — | admin만 화이트리스트 추가·잠금 해제·revoke. CLIENT-001/002 폐기 |
| WS-014 | 관리자 MFA | 2차 | AUTH-013~017 | Auth/MFA (손지유) | — | admin TOTP 단일 (SMS 폐기). 로그인 challenge는 WS-001에서 AUTH-018 |
| ~~WS-015~~ | ~~앱 다운로드~~ | ❌ 폐기 | — | — | — | 시나리오 B(2026-04-30) 확장으로 Tauri·네이티브 앱 모두 폐기. 단일 React 앱(`omnikit.example.com`)이 viewport 분기 |
| WS-016 | 사업장 관리 | 1차 | SITE-010/011/012/018/019/020/021/022/023/024, **SITE-025** (NEW 사이트 메타 수정) | Site admin | — | 그룹·위임 + manager 임명. 운영 액션 공통 `ActionDialog` 모달. SITE-002/003 폐기 (DB seed) |
| ~~WS-019~~ | ~~Tool · I/O 설정~~ | ❌ 폐기 | — | — | — | G1-B 폐기 — TOOL/TOOL-CONFIG/IO/IO-MAP/DEVICE 도메인 모두 폐기 |
| WS-020 | AI Agent | 3차 | — | — | AGENT-001~009, EMBED-001/002 | 정지용 영역 |
| WS-022 | 권한 부여 대기 | 1차 | AUTH-002, **AUTH-019/020 (WebAuthn 등록)**, CLIENT-003 | Auth, **WebAuthn (손지유)**, Client | | 진입 조건: device 미등록 또는 `device.status != APPROVED` |
| 모바일 (`/mobile`) | 로봇 선택+정지+작업 시작+알림 | 1차 | AUTH-002, AUTH-021/022, ROBOT-001/003/006/013, JOB-001/003/006, ALERT-001/002/003, WS-001/002/003 | Auth, Robots, Jobs, Alerts, WebSocket, **WebAuthn (손지유)** | ALERT-004 | **operator도 진입 가능** (본인 그룹 로봇·본인 할당 작업·본인 알림 확인·비상정지). admin/manager는 사이트·그룹 범위 |

---

## 2. API 도메인 → 의존 화면 (역매핑)

| 도메인 | 1차 EP | 의존 화면 (1차) | 백엔드 우선순위 |
|---|---:|---|:---:|
| §2 Auth (비WebAuthn) | 12 | WS-001/009/012/022 + 전 화면 인증 | ⭐⭐⭐ 최우선 |
| **§2 Auth WebAuthn (손지유)** | **4** | **WS-001(인증)/WS-022(등록) + 전 화면 보호 통과 의존** | **⭐⭐⭐ 최우선** |
| §2.2 Site admin (그룹·위임 + SITE-025) | 11 | WS-016 | ⭐⭐ |
| §3 Dashboard | 1 | WS-002 | ⭐⭐ |
| §4 Robots (ROBOT 18 + MODEL 5) | 23 | WS-002/003/005 + 모바일 | ⭐⭐⭐ 최우선 |
| §4 Grippers (GRIPPER 9 + GRIPPER-MODEL 5) | 14 | WS-003 | ⭐⭐⭐ |
| §5 Client (CLIENT-003~006/011/012/013) | 7 | WS-012/013/022 | ⭐⭐ |
| §6 STT | 1 | WS-003 | ⭐⭐ |
| §8 Jobs (JOB-001~009) | 9 | WS-004/005/006 | ⭐⭐⭐ |
| §9 Executions | 2 | WS-005/006/008 | ⭐⭐ |
| §10 Alerts (ALERT-001~004) | 4 | WS-007 + 모바일 + 모든 화면 push 수신 | ⭐⭐ |
| §11 Monitoring | 1 | WS-008 | ⭐ |
| §12 WebSocket (3 이벤트) | 3 | WS-002/003/005/006/007 | ⭐⭐⭐ |
| ~~§13 MQTT~~ | — | ⏸ **1차 MVP 보류** — SIMULATED 어댑터가 WS broadcast로 대체 | — |
| **1차 MVP 합계** | **94 EP + WS 3** | — | — |

> **폐기 도메인 (정책 G1-B)**: SEC×10 / SAFETY×7 / PRESET×7 / TOOL×7+TOOL-CONFIG×3 / IO×5+IO-MAP×3 / DEVICE×4 / FEATURE×4+MODEL-FEATURE×1 / WAYPOINT×5 / FRAME×4 / TRANSFORM×4 / FLOW×2 / OPERATOR×3 / VERSION/MODULE/FUNCTION/TEMPLATE×17 / NOTIF×7+DELIVERY×3 (AL-1) / WT×8 (G1-A) = 약 104개 폐기 — 본문 미정의.

---

## 3. 3명 풀스택 분배 (1인당 백+프론트 모두 책임)

> 세 명이 도메인을 나눠 각자 백엔드·프론트엔드를 모두 담당. 분배는 `작업분배_업무자별.md`와 동일.

### 🅰️ 손지유: 계정·관리·알림 + WebAuthn 보안 풀스택

| 영역 | 백엔드 산출물 | 프론트 산출물 | 시간 |
|---|---|---|---|
| 인증/세션 (비WebAuthn) | AUTH-001~006/011/012 (12 EP) — JWT 11 claims, BCrypt(12), Refresh Token Rotation, login_session | WS-001(siteCode+employeeNumber+password 폼) / WS-009(세션 관리) / WS-012(회원정보·내 장치) / WS-022(권한 부여 대기) | 12~18h + 18~25h |
| **WebAuthn 보안** ⭐ | AUTH-019/020/021/022 (4 EP) — Yubico `webauthn-server-core` 2.8.1, Redis challenge, lockout(5분/24h 30회), signatureCount 역행 BLOCK, D8 site-bound 모델 | WS-001 WebAuthn 단계 + WS-022 등록 카드 (`@simplewebauthn/browser`) | 28~38h + 14~20h |
| 사이트·그룹·위임 | SITE-010/011/012/018/019/020/021/022/023/024/**025** (11 EP) — SITE-025 신규(사이트 메타 수정), admin 위임 시 MFA 자동 정리 | WS-016 사업장 관리 (그룹·위임 + `ActionDialog`) | 16~22h + 10~14h |
| 장치 화이트리스트 | CLIENT-003~006/011/012/**013** (7 EP) — 4단계 검증(정책 D8), REVOKED 상태 신규(D6-b), 사이트 lock-out 보호(CLIENT_008) | WS-013 장치 관리 (admin only) + WS-012 내 장치 패널 | 14~20h + 8~12h |
| 알림·공지·모바일 | ALERT-001~004 (4 EP) — sender_id polymorphic(AL-2), isRead/readAt API 정합(AL-3), Redis rate limit, Idempotency, sanitization. NOTIF/DELIVERY 폐기 | WS-007 알림함 + `/mobile` (admin/manager 공지 발송·발신함, operator 알림 확인) | 10~14h + 16~22h |
| MFA (2차 MVP) | AUTH-013~018 (6 EP) — TOTP 단일 (SMS 폐기), counter 재사용 방지, 60초 임시 세션, 80-bit base32 복구 코드 | WS-014 관리자 MFA | 14~18h + 6~8h |
| 공통 인프라 분담 | — | 디자인 토큰·라우터 가드(viewport·역할)·인증 클라이언트(axios)·반응형 BP | 10~15h |
| **소계** | **~94~130h (백, MFA 2차 포함)** | **~82~116h (프)** | **🟦 176~246h** |

### 🅱️ 이지언: 로봇·작업·실시간 + 인프라 풀스택

> ⚠️ **MQTT는 1차 MVP에서 보류** (로봇 팀 협의 후). 1차 MVP는 **SIMULATED 어댑터**가 `robot_status`를 직접 갱신 + WebSocket broadcast로 대체.

| 영역 | 백엔드 산출물 | 프론트 산출물 | 시간 |
|---|---|---|---|
| 로봇 코어 제어 | ROBOT-001~006/008~017 (16 EP) — 제어·상태·연결·정지·Free Drive enable/disable/조회. **ROBOT-007 폐기**, `robot.group_id` NULL 허용(RG-1) | WS-003(실시간 제어 — 3D·조그·정지 패널) ⭐ | 28~38h + 22~30h |
| 로봇 MAINTENANCE ⭐ NEW | ROBOT-018/019 (2 EP) — 진입/종료, DRAFT recipe 시범 실행+그리퍼 교체 사전 조건 | WS-003 안에 정비 모드 진입·종료 버튼 + 배지 | 4~6h + 3~4h |
| 그리퍼 ⭐ NEW | GRIPPER-001~006 (6 EP — 마스터 CRUD + simulated) + GRIPPER-007/008/009 (3 EP — 부착/탈착/상태) + GRIPPER-MODEL-001~005 (5 EP) | WS-003 그리퍼 부착 패널 + WS-013 그리퍼 마스터 패널 | 16~22h + 10~14h |
| 로봇/그리퍼 마스터 모델 | MODEL-001~005 (5 EP) — soft-delete, BIGINT PK | WS-013 마스터 패널 통합 | 6~10h + 4~6h |
| **SIMULATED 어댑터** | 백엔드 내부 시뮬레이터 — `SIM-`+`mqtt_topic=NULL` 식별, 명령 발행 대신 `robot_status` 갱신 + WS broadcast | — | 8~12h |
| Free Drive 자동 해제 워커 | `@Scheduled` 5초 폴링, 부분 인덱스 `ix_robot_status_free_drive_expiry` 활용, 만료 시 알림 errorCode=RB-007 | — | 4~6h |
| 작업 정의·실행 | JOB-001~009 (9 EP) — `editorMode="SEQUENTIAL"`만, 정책 3-c(`copy_from` 새 recipe), 5-a(실행 중 차단), 매트릭스(1-a/4) | WS-004(작업 저장/편집) ⭐ + WS-005(작업 실행) | 22~32h + 24~32h |
| 실행 이력 | EXEC-001/002 (2 EP) — `robot_recipe` 그룹핑 + `recipe_log` 시계열 | WS-006(작업 이력) | 5~8h + 6~8h |
| 대시보드 | DASH-001 (1 EP) | WS-002(메인 대시보드) | 4~6h + 8~12h |
| 운영 모니터링 | MON-001 (1 EP) — 배송 이력 패널 폐기(AL-1) | WS-008(운영 모니터링) | 4~6h + 6~8h |
| WebSocket | WS-001/002/003 이벤트 (3종) + auth ticket. URL token 금지 | 실시간 훅 + 3D 모델 동기화 | 12~16h + 8~12h |
| 인프라 (AOP·인터셉터) | `@Idempotent`/`@RateLimit`/`@Auditable` (정책 9-a) AOP, `AdvisoryLockHelper`(robotId 단위), Docker/Nginx/CORS/보안 헤더 | PWA Service Worker 등록 | 14~20h + 4~6h |
| ~~MQTT~~ | ⏸ **1차 MVP 보류** | — | — |
| 공통 인프라 분담 | — | WebSocket 훅 / Three.js R3F 셋업 / SIMULATED 진행률 broadcast | 10~14h |
| **소계** | **~127~176h (백)** | **~105~146h (프)** | **🟦 232~322h** |

### 🅲 정지용: AI

| 영역 | 백엔드 산출물 | 프론트 산출물 | 시간 |
|---|---|---|---|
| STT (1차 MVP) | STT-001 (1 EP) + 음성 처리 모듈 (브라우저 whisper.cpp wasm, 표준 명령 enum 변환) | WS-003 음성 패널 (위 이지언 화면에 통합) | 4~6h + 6~10h |
| STT 상시 대기 (2차) | 웨이크워드 + VAD | WS-003 통합 | ⏸ 2차 |
| AI Agent (3차) | AGENT-001~009 + EMBED-001/002 (11 EP) — FastAPI + Gemini + pgvector | WS-020 | ⏸ 3차 |
| **소계 (1차)** | **~4~6h** | **~6~10h** | **🟨 10~16h** |

### 합계 (1차 MVP)

| 영역 | 백엔드 | 프론트 | 합 |
|---|---|---|---|
| 손지유 | 94~130h | 82~116h | 176~246h |
| 이지언 | 127~176h | 105~146h | 232~322h |
| 정지용 | 4~6h | 6~10h | 10~16h |
| **합** | **225~312h** | **193~272h** | **418~584h** |

> 1차 MVP는 손지유·이지언이 거의 같은 부하 (이지언이 약간 무거움 — 로봇·그리퍼·MAINTENANCE 신규 + SIMULATED + JOB + WebSocket + 인프라 AOP). 정지용은 1차 STT만 가벼우니 손지유·이지언 결합 지점을 도와주는 흐름.

---

## 4. 의존성 그래프

```
[공통 인프라 — 셋이 분담 + Docker/Postgres/Redis/Nginx 인프라]
    ↓
[🅰️ 손지유: Auth 인프라 + AuthSessionGuard]
    ↓ (모든 보호 API/화면 의존)
    ├── 🅰️ 손지유 단독 ──────┐
    │  Auth/WebAuthn/Site/Client/Alert/MFA
    │  WS-001/009/012/013/014/016/022 + /mobile
    │
    ├── 🅱️ 이지언 단독 ──────┐
    │  Robot/Gripper/Model/MAINTENANCE/Job/Exec/Dashboard/Monitoring/WS/SIMULATED/AOP 인프라
    │  WS-002/003/004/005/006/008
    │  ⏸ MQTT는 2차
    │
    ├── 🅲 정지용 ──────────┐
    │  STT-001 (1차) → 이지언 WS-003에 통합
    │  AGENT/EMBED 3차
    │
    └─── 결합 지점 ──┐
                     ├─ 손지유 WebAuthn(AUTH-019~022) + Auth(AUTH-002) → 모든 보호 화면 진입
                     ├─ 손지유 CLIENT-011 승인 → 이지언 위험 API (정책 D8 4단계) 통과
                     ├─ 손지유 SITE-018 멤버 추가 → 이지언 작업 할당(robot_recipe) → operator 실행
                     ├─ 이지언 ROBOT-018 MAINTENANCE → GRIPPER-007/008 부착·탈착 (안전 가드)
                     ├─ 이지언 recipe_log/user_log INSERT → 손지유 alert+receiver+WS-003 push
                     ├─ 정지용 STT 텍스트 → 이지언 WS-003 명령 변환
                     └─ 모바일 공지 → 손지유 ALERT-003 + 이지언 WS-003 broadcast
```

### 병렬화 전략

- **Phase 0 (1주)**: 손지유 P0 인프라 (AuthSessionGuard / JWT / Redis challenge) + 이지언 P0 인프라 (`@Idempotent`/`@RateLimit`/`@Auditable` AOP + `AdvisoryLockHelper`) 동시 시작. 정지용은 whisper.cpp wasm 셋업 + 표준 명령 enum 정의.
- **Phase 1**: 손지유 Auth/WebAuthn 완료 → 이지언 Robot/Gripper 도메인 진입 (JWT 검증 통과). 둘이 본격 병렬.
- **Phase 2**: 결합 지점 통합 테스트 — 데모 시나리오 (§5) 단일 진실 원본.
- **공통 부속** (디자인 토큰, 라우터 가드, 3D 셋업, WebSocket 훅): 셋이 분담
  - 손지유: 인증 클라이언트(axios JWT refresh)·라우터 가드(viewport·역할)·반응형 BP·`@simplewebauthn/browser`
  - 이지언: WebSocket 훅·SIMULATED 진행률 broadcast·Three.js R3F 셋업
  - 정지용: whisper.cpp Web Worker·VAD·음성 패널 UI

---

## 5. 1차 MVP 데모 시나리오

데모를 위한 **최소 동작 경로** — 셋이 어디서 결합하는지 표시:

| 단계 | 동작 | 담당 |
|---:|---|---|
| 0 | 운영팀이 사이트 + 첫 admin 사용자 DB seed로 INSERT (정책 H, `password_hash=BCrypt(site_code)`) | 운영팀 (수동) |
| 1 | admin 비밀번호 로그인(AUTH-002) → WebAuthn 미등록 → WS-022 권한 부여 대기 화면 | 🅰️ 손지유 |
| 2 | admin이 본인 PC에서 **WebAuthn 등록(AUTH-019/020)** → device PENDING | 🅰️ 손지유 |
| 3 | admin이 직접 본인 device 승인 (CLIENT-011) → APPROVED → 위험 API 진입 가능 | 🅰️ 손지유 |
| 4 | admin이 그룹 생성(SITE-021) → operator 가입(AUTH-001) → admin이 operator 추가(SITE-018, groupId 지정) → operator WebAuthn 등록(AUTH-019/020) → admin 승인(CLIENT-011) | 🅰️ 손지유 |
| 5 | admin이 로봇 마스터 등록(ROBOT-010) + 그리퍼 모델 등록(GRIPPER-MODEL-003) + 그리퍼 인스턴스 등록(GRIPPER-003) | 🅱️ 이지언 |
| 6 | admin이 로봇을 MAINTENANCE로 전환(ROBOT-018) → 그리퍼 부착(GRIPPER-007) → MAINTENANCE 종료(ROBOT-019) → IDLE | 🅱️ 이지언 |
| 7 | manager가 WS-004에서 Pick&Place 작업 정의(JOB-002, `step.params_json` 좌표 입력) → operator에게 할당(`robot_recipe` INSERT) | 🅱️ 이지언 |
| 8 | operator 재로그인 → 비밀번호 + **WebAuthn 인증(AUTH-021/022)** → JWT 발급 (webauthnCredentialId 포함) → WS-002 대시보드 진입 | 🅰️ 손지유 → 🅱️ 이지언 |
| 9 | operator가 WS-005에서 본인 할당 작업 실행(JOB-006) → **SIMULATED 어댑터**가 `recipe_log`·`robot_status` 갱신 + WS-002 `execution.progress.updated` broadcast → 진행률 표시 | 🅱️ 이지언 |
| 10 | operator가 STT 버튼 누르고 "정지" 발화 → whisper.cpp wasm 텍스트 변환 → 표준 명령 `STOP` → ROBOT-006 호출 | 🅲 정지용 → 🅱️ 이지언 |
| 11 | 비상시 **모바일에서 비상정지** — viewport <1280px → /mobile 라우트 → ROBOT-013 batch_stop | 🅰️ 손지유 (모바일 화면) + 🅱️ 이지언 (API) |
| 12 | admin이 모바일에서 공지 발송(ALERT-003) → `alert` INSERT + `alert_receiver` 펼침 → WS-003 `alert.created` push → 사이트 전체 알림함 갱신 | 🅰️ 손지유 |
| 13 | (보안 시나리오) operator의 device가 24h 30회 인증 실패 → 자동 잠금 → admin이 WS-013에서 **CLIENT-012 잠금 해제** | 🅰️ 손지유 |
| 14 | (보안 시나리오) admin이 의도적으로 device 권한 회수 → **CLIENT-013 REVOKE** → operator 로그인 시 WS-022 재진입 → admin 재승인(CLIENT-011) | 🅰️ 손지유 |

> **결합 지점**: 1·2·3·4·8·11·12·13·14에서 손지유 단독. 5·6·7·9는 이지언 단독. 8·11은 손지유↔이지언 결합. 10은 정지용↔이지언 결합.

---

## 6. 진행 상태 (2026-05-11 — 백엔드 코드 전체 재작성 단계)

### 공통
| | 상태 |
|---|---|
| spec 정합화 (API+SQL+기능명세서+화면명세서+작업분배) | ✅ 완료 (2026-05-11) |
| SQL 변경 17항목 (`omni-kit.sql`) | ✅ 정합 |
| **백엔드 코드 (`web/backend/src`)** | **❌ 전체 삭제됨 — 처음부터 새로 작성** |
| 프런트 코드 (`web/frontend/src/features/`) | 🟡 20개 페이지 기존 (대부분 정합 검토 필요, 일부 ❌🗑 삭제 필요) |
| Docker Compose / Postgres+pgvector / Redis / NGINX | ✅ |
| 와이어프레임 3종 (웹/태블릿/모바일 + WS-022) | ✅ |
| 명세서 (API/ERD/기능/화면/작업분배) | ✅ |

### 🅰️ 손지유 영역 — 백엔드 ❌ 전체 새로 작성 / 프런트 🟡 정합 검토

| 항목 | 백엔드 | 프런트 |
|---|---|---|
| 인증/세션 (비WebAuthn) | ❌ AUTH-001~006/011/012 새로 작성 | 🟡 `LoginPage`/`SignupPage`/`ProfilePage`/`SessionsPage`/`PendingApprovalPage` 존재 — siteCode+employeeNumber 모델 정합, 주소 필드 제거 |
| WebAuthn 보안 | ❌ AUTH-019~022 새로 작성 | 🟡 `LoginPage`(WebAuthn 단계) + `PendingApprovalPage` 정합 (D8) |
| 사업장·그룹·위임 | ❌ SITE-010~025 새로 작성 (SITE-002/003 폐기) | 🟡 `SiteManagementPage` 정합 (SITE-025 신규, authority 모델) |
| 장치 화이트리스트 | ❌ CLIENT-003~006/011/012/013 새로 작성 (CLIENT-001/002 폐기) | 🟡 `ClientDevicesPage` 정합 (ACTIVE→APPROVED, PHONE→MOBILE, REVOKED, CLIENT-013) |
| 알림·공지·모바일 | ❌ ALERT-001~004 새로 작성 (sender_id polymorphic, isRead/readAt, AL-1 폐기) | 🟡 `AlertsPage`/`MobilePage` 정합 + ❌🗑 `NotificationChannelsPanel` 삭제 |
| MFA (2차) | ❌ AUTH-013~018 (2차 우선순위) | 🟡 `MfaPage` 2차 |

### 🅱️ 이지언 영역 — 백엔드 ❌ 전체 새로 작성 / 프런트 🟡 + ❌ 혼합

| 항목 | 백엔드 | 프런트 |
|---|---|---|
| 로봇 코어 제어 | ❌ ROBOT-001~006/008~017 새로 작성 (ROBOT-007 폐기, group_id NULL 정합) | 🟡 `RobotControlPage`/`RobotDashboardPage`/`AdminRobotPage` 정합 (recipeId 매핑, ROBOT-007 폐기) |
| 로봇 MAINTENANCE ⭐ NEW | ❌ ROBOT-018/019 신규 | ❌ `RobotControlPage`에 MAINTENANCE 패널 추가 |
| 그리퍼 ⭐ NEW | ❌ GRIPPER-001~009 + GRIPPER-MODEL-001~005 신규 | ❌ `features/grippers/` 신규 (부재) |
| 로봇/그리퍼 마스터 모델 | ❌ MODEL-001~005 새로 작성 (BIGINT, deleted_at) | 🟡 `AdminRobotPage` 일부 + GRIPPER-MODEL 신규 |
| SIMULATED 어댑터 | ❌ `RobotService` SIMULATED 분기 + 진행률 mock 신규 | — (백엔드 전용) |
| Free Drive 자동 해제 워커 | ❌ `@Scheduled` 5초 폴링 신규 | — |
| 작업 정의·실행 | ❌ JOB-001~009 새로 작성 (WAYPOINT/FRAME/TRANSFORM/FLOW/OPERATOR 폐기) | 🟡 `JobsPage` 정합 (옛 좌표 도구 UI 제거) |
| 실행 이력 | ❌ EXEC-001/002 새로 작성 | 🟡 `ExecutionsPage` 정합 (recipe_log 매핑) |
| 대시보드 | ❌ DASH-001 새로 작성 | 🟡 `RobotDashboardPage` 정합 |
| 운영 모니터링 | ❌ MON-001 새로 작성 | ❌ `features/monitoring/` 신규 (배송 이력 패널 폐기) |
| WebSocket | ❌ WS-001/002/003 + auth ticket 신규 | 🟡 `features/robots/hooks/` 정합 (AL-2 polymorphic 메타) |
| 인프라 AOP | ❌ `@Idempotent`/`@RateLimit`/`@Auditable` + `AdvisoryLockHelper` 신규 | 🟡 `shared/push/` Service Worker 정합 |
| ~~MQTT~~ | ⏸ 2차 도입 | — |

### 🅲 정지용 영역 — 백엔드 ❌ 새로 작성 / 프런트 ❌ 새로 작성

| 항목 | 백엔드 | 프런트 |
|---|---|---|
| STT (1차) | ❌ STT-001 + 음성 처리 모듈 | ❌ WS-003 음성 패널 (whisper.cpp wasm + Web Worker) |
| STT 상시 대기 (2차) | ⏸ | ⏸ |
| AI Agent (3차) | ⏸ AGENT-001~009 + EMBED-001/002 | ⏸ WS-020 |

### 폐기 처리 (옛 프런트 코드 삭제)

| 페이지·모듈 | 액션 |
|---|---|
| `features/workerTasks/pages/WorkerTasksPage.tsx` | ❌🗑 삭제 (G1-A: Worker Tasks 기획 폐기) |
| `features/account/pages/NotificationChannelsPanel.tsx` | ❌🗑 삭제 (AL-1: 외부 채널 폐기) |
| 라우터/네비게이션의 WorkerTasks/NotificationChannels 진입점 | ❌🗑 제거 |

---

## 7. 사용 시 주의사항

- 본 문서는 **명세서 변경 시 같이 갱신**해야 한다. 명세 변경 → 영향받는 담당 재산정.
- 시간 추정은 **AI 페어 + 사람 1명** 기준. 사람 단독은 1.5~2배 가산.
- ⚠️ ~~모바일은 데스크톱과 별도 빌드/패키징~~ — **시나리오 B 확장(2026-04-30)으로 폐기**. 모바일은 같은 React 앱의 `/mobile` 라우트 + PWA Service Worker로 통합.
- ⚠️ **MQTT는 1차 MVP에서 보류** — SIMULATED 어댑터가 `robot_status` 갱신 + WebSocket broadcast로 대체. 로봇 팀 협의 완료 후 2차 도입.
- **WebAuthn 인프라 사전 합의 필요**: RP id (운영 도메인) 결정·HTTPS 정식 인증서·Redis(challenge·lockout). 손지유 작업 시작 전 인프라 담당과 합의 (Phase 0).
- **SES 이메일 인증 1차 MVP 보류**: AUTH-007~010 (이메일 인증·비번 찾기)·WS-010/011은 2차 MVP. 1차 MVP는 운영팀 DB seed로 admin 부트스트랩 + AUTH-001 자동 가입 + AUTH-002 비밀번호 로그인.
