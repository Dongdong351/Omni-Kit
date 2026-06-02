# Clients 도메인

데스크톱/태블릿/모바일 앱 장치 등록 · heartbeat · 화이트리스트(승인/차단) · WebAuthn 기반 하드웨어 락.

> 본 INDEX는 **포인터**다. 본문은 `docs/spec/`의 원본 명세서에만 있다.

---

## 백엔드 작업 시 읽을 곳

### API 명세 — `spec/API명세서.md`
| 섹션 | 라인 | 헤더 |
| --- | --- | --- |
| Client Devices / WebAuthn 장치 화이트리스트 전체 | 2720 | `## 5. Client Devices` |
| CLIENT-001~006 (등록·heartbeat·조회·BAN/UNBAN) | 2720~ | (해당 섹션 안) |
| CLIENT-011 화이트리스트 승인 (admin 전용) | 2720~ | `### CLIENT-011` |

### ERD — `spec/ERD명세서.md`
| 엔티티 | 라인 | 헤더 |
| --- | --- | --- |
| clientDevices | 919 | `### 4.2.3 clientDevices` |
| clientDeviceAccessPolicies | 973 | `### 4.2.4 clientDeviceAccessPolicies` |
| clientDeviceAccessEvents | 995 | `### 4.2.5 clientDeviceAccessEvents` |

### DDL — `spec/schema_postgres.sql`
- `client_devices` (107), `client_device_access_policies` (162), `client_device_access_events` (179)

---

## 프론트엔드 작업 시 읽을 곳

### 화면 명세 — `spec/화면명세서.md`
| 화면 | 라인 | 비고 |
| --- | --- | --- |
| WS-013 데스크톱 장치 관리 (시나리오 B WebAuthn) | 271 | admin: 화이트리스트 추가 + BAN/UNBAN / manager: BAN/UNBAN만 |
| WS-022 권한 부여 대기 (WebAuthn 등록 흐름) | 877 | 사이트 멤버십 없는 사용자, 3 BP 지원 |
| WS-012 회원정보 — 내 장치 패널 | 383 | `CLIENT-003 GET /client-devices/me` |

---

## 기능 정의 — `spec/기능명세서.md`
- CLIENT-001 (line 389): 브라우저 장치 등록 및 상태 보고
- CLIENT-007 (line 410): WebAuthn 기반 하드웨어 락/화이트리스트 (2차 MVP)

---

## 도메인 메모

### 진행 상황
- ✅ 백엔드: CLIENT-001~006 완료 + `device_type` 검증 인터셉터
- ⏸ 백엔드 잔여: CLIENT-011(admin 화이트리스트 승인)
- ⏸ 2차 MVP: CLIENT-007~010 (정책)
- ⏸ 프론트엔드: WS-013/022 와이어프레임만

### 결정 사항
- **위험 API 4단계 검증**: 헤더 존재 → `client_devices.user_id == 인증 사용자` → `status='ACTIVE'` → 경로별 허용 `device_type` (DESKTOP/TABLET/PHONE)
- **`(siteId, installId)` UNIQUE**: 전역 유일성 X. 다른 사업장에서 동일 install_id 재사용 가능
- **`status` 라이프사이클**: `PENDING_APPROVAL` (등록 직후 default) → admin 승인 → `ACTIVE` / 또는 `BLOCKED` / `REVOKED`
- **fingerprint**: 원본 저장 X, 해시만. 보조 신호로만 사용 (인증/권한 대체 X)
- **권한 부여 대기 사용자(WS-022) ↔ 관리자(WS-013) 크로스체크**: 동일 하드웨어 정보(installId/fingerprintHash 앞 N자, deviceName, OS, 앱 버전)를 양쪽이 보고 일치 확인 후 admin이 화이트리스트 추가

### PHONE 장치 whitelist API
- 인증/계정: AUTH-001~011, AUTH-015~018
- 권한 대기: CLIENT-001/002/003
- 모바일 관리자 기능: ROBOT-001/003/006/013, ALERT-001/002/003
- whitelist 밖 API 또는 PC/태블릿 전용 route 접근 시:
  1. `MOBILE_002` 또는 `CLIENT_006` 거부
  2. `auditLogs.action='MOBILE_FORBIDDEN_ACCESS'` 기록
  3. admin에게 보안 알림 생성
  4. `userSessions.revokedAt` + `accessTokenDenylist` 등록 (자동, 관리자 승인 X)

### 에러 코드
- `CLIENT_001~004`: not found / membership / policy not found / target required
- `CLIENT_005`: 헤더 누락·다른 사용자 장치·`PENDING_APPROVAL`/`BLOCKED`/`REVOKED`
- `CLIENT_006`: PHONE에서 비허용 작업 (작업 편집/실행/STT/Free Drive 등)
- `MOBILE_002`: PHONE이 whitelist 밖 route/API 접근 (admin 보안 알림 + 세션 강제 만료)

### 관련 도메인
- `auth`: 인증 다음 단계가 장치 화이트리스트 검증
- `sites`: 장치는 `(siteId, userId)` 멤버십 검증
