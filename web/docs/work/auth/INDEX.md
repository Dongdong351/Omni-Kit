# Auth 도메인

회원 인증·세션·이메일·MFA·비밀번호 관리.

> 본 INDEX는 **포인터**다. 본문은 `docs/spec/`의 원본 명세서에만 있다. 라인 번호는 명세 수정으로 깨질 수 있으니 라인이 안 맞으면 헤더 텍스트로 grep해서 다시 찾는다.

---

## 백엔드 작업 시 읽을 곳

### API 명세 — `spec/API명세서.md`
| 섹션 | 라인 | 헤더 |
| --- | --- | --- |
| 공통 정책 (인증·CORS·rate limit·CSRF·denylist·BCrypt 등) | 47 | `## 1. 공통` |
| Auth 도메인 전체 | 305 | `## 2. Auth (`/auth`)` |
| AUTH-001~012 (회원가입·로그인·세션·이메일·비밀번호) | 332~661 | `### AUTH-001 POST` ~ `### AUTH-012 PATCH` |
| AUTH-013~018 (MFA TOTP, 2차 MVP) | 663~722 | `### AUTH-013 GET` ~ `### AUTH-018 POST` |
| AUTH-019~022 (WebAuthn 확장) | 724~922 | `### AUTH-019 POST` ~ `### AUTH-022 POST` |

### ERD — `spec/ERD명세서.md`
| 엔티티 | 라인 | 헤더 |
| --- | --- | --- |
| users | 780 | `### 4.1 users` |
| userSessions | 864 | `### 4.2 userSessions` |
| mfaFactors | 886 | `### 4.2.1 mfaFactors` |
| mfaRecoveryCodes | 905 | `### 4.2.2 mfaRecoveryCodes` |
| emailAuthTokens | 1013 | `### 4.3 emailAuthTokens` |
| accessTokenDenylist | 1686 | `### 4.38 accessTokenDenylist` |
| idempotencyKeys | 1701 | `### 4.39 idempotencyKeys` (cross-cutting, common 참조) |

### DDL — `spec/schema_postgres.sql`
- `users`, `user_sessions`, `mfa_factors`, `mfa_recovery_codes` (line 12~101)
- `email_auth_tokens` (line 172~)
- `access_token_denylist`, `idempotency_keys` (line 219~243)

---

## 프론트엔드 작업 시 읽을 곳

### 화면 명세 — `spec/화면명세서.md`
| 화면 | 라인 | 비고 |
| --- | --- | --- |
| WS-001 로그인 | 89 | 비로그인. 3 BP 지원 |
| WS-009 세션 관리 | 327 | admin 전용 |
| WS-010 이메일 인증 | 340 | 비로그인. 3 BP 지원 |
| WS-011 비밀번호 찾기 | 359 | 비로그인. 3 BP 지원 |
| WS-012 회원정보 | 383 | alerts(NOTIF)·clients(내 장치) 도메인과 cross-cutting |
| WS-014 관리자 MFA | 309 | 2차 MVP |
| WS-022 권한 부여 대기 | 877 | clients 도메인과 cross-cutting |

### 개발 가이드 — `spec/프론트엔드_개발가이드.md`
- 인증 클라이언트·라우터 가드·Access Token 메모리 보관·Refresh 자동 갱신 흐름은 §8 API 연동 기준 참조

---

## 기능 정의 — `spec/기능명세서.md`
- AUTH-001 (line 91): 사용자 인증 + 이메일 확인 + 기본 접근 제어
- AUTH-013 (line 111): 관리자 MFA

---

## 도메인 메모

### 진행 상황 (2026-04-29 기준)
- ✅ 백엔드: AUTH-001/002/003/004/007/008 완료 (6/12)
- ⏸ 백엔드 잔여: AUTH-005/006/009/010/011/012 (1차 MVP 마무리 필요)
- ⏸ 2차 MVP: AUTH-013~018 (MFA)
- 📦 확장: AUTH-019~022 (WebAuthn, 우선순위 미정)
- ⏸ 프론트엔드: 와이어프레임만 — 본격 구현 미시작

### 결정 사항
- Access Token: 15분(900s) JWT. 응답 `accessTokenExpiresIn=900`
- Refresh Token: HttpOnly + Secure + SameSite 쿠키, 서버에는 해시만 저장, sliding expiration
- 비밀번호: BCrypt strength 12
- 보호 API 처리 순서: IP 규칙 → JWT 검증 → 계정 상태 → 역할 권한 → 컨트롤러
- jti denylist 사용 시점: 강제 로그아웃·비밀번호 재설정·세션 강제 만료·보안 사고
- Refresh Token Rotation: 재사용 감지 시 해당 사용자 세션 전체 폐기

### 주의점
- **이메일 인증 토글**: `auth.email-verification.enabled=false` (1차 MVP 기본값). 가입 즉시 `email_verified_at` 채움. 운영 배포 시 `true` 전환
- 로그인 응답의 `siteRoles=[]`이거나 등록 장치 `PENDING_APPROVAL`이면 → WS-022(`/pending-approval`)로 라우팅
- 인증 계열 화면(WS-001/010/011/015/022)은 **PC/태블릿/모바일 3 BP 모두 지원**. 운영 화면(인증 후)은 1280+ 전용
- `device_type=PHONE` 장치가 whitelist 밖 API 접근 시 → `MOBILE_002` 거부 + 세션 강제 만료 + admin 보안 알림 (자동, 수동 승인 X)
- WebSocket 인증: URL query string 금지. 쿠키 기반 upgrade 또는 1회용 ticket

### 관련 도메인 (cross-cutting)
- `common`: §1 공통 정책, 에러 코드(AUTH_001~013, SEC_001~003)
- `clients`: 장치 화이트리스트(`X-Client-Device-Id` 검증)는 인증 다음 단계
- `sites`: 로그인 응답의 `siteRoles[]` 구조
