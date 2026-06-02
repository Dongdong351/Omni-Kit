# Common 도메인

전역 정책 — 인증 헤더·CORS·rate limit·CSRF·denylist·BCrypt·에러 코드·역할 매트릭스·idempotency·advisory lock·IK/FK 변환 등 cross-cutting 규칙.

> 본 INDEX는 **포인터**다. 본문은 `docs/spec/`의 원본 명세서에만 있다. 라인이 안 맞으면 헤더 텍스트로 grep해서 다시 찾는다.

---

## 백엔드 작업 시 읽을 곳

### API 명세 — `spec/API명세서.md`
| 섹션 | 라인 | 헤더 |
| --- | --- | --- |
| 공통 정책 (인증·CORS·rate limit·CSRF 등) | 47 | `## 1. 공통` |
| Security admin (IP·감사·denylist 운영, 2차 MVP) | 924 | `## 2.1 Security admin` |
| 권한 매트릭스 | 4668 | `## 권한 매트릭스` |
| 프론트엔드 협업 시 주의사항 | 4656 | `## 프론트엔드 협업 시 주의사항` |
| 오픈 이슈 | 4744 | `## 오픈 이슈` |

### ERD — `spec/ERD명세서.md`
| 엔티티 / 섹션 | 라인 | 헤더 |
| --- | --- | --- |
| ipAccessRules | 1644 | `### 4.36 ipAccessRules` |
| auditLogs | 1665 | `### 4.37 auditLogs` |
| accessTokenDenylist | 1686 | `### 4.38 accessTokenDenylist` |
| idempotencyKeys | 1701 | `### 4.39 idempotencyKeys` |
| 관계 상세 | 1909 | `## 5. 관계 상세` |
| 상태값/코드값 표준 | 1986 | `## 6. 상태값/코드값 표준` |
| 인덱스 권장사항 | 2332 | `## 7. 인덱스 권장사항` |
| 설계 메모 | 2453 | `## 8. 설계 메모` |

### DDL — `spec/schema_postgres.sql`
- `ip_access_rules` (213), `audit_logs` (229), `access_token_denylist` (244), `idempotency_keys` (254)

---

## 프론트엔드 작업 시 읽을 곳

### 화면 명세 — `spec/화면명세서.md`
| 섹션 | 라인 | 비고 |
| --- | --- | --- |
| 공통 UI 요구사항 (반응형 BP·라우팅·route guard 등) | 516 | `## 4. 공통 UI 요구사항` |
| 권한별 접근 기준 매트릭스 | 564 | `## 5. 권한별 접근 기준` |
| 화면별 주요 데이터 매핑 | (이후) | `## 6. 화면별 주요 데이터 매핑` |

### 개발 가이드 — `spec/프론트엔드_개발가이드.md`
- 기술 스택, 라우팅, 상태 관리, API 연동, 반응형 BP, 에러 처리, 테스트 기준 — **모두 cross-cutting**

### 작업 분담 — `spec/작업분배_업무자별.md`, `spec/작업분배_화면-API매핑.md`
- 도메인별 담당자, 페어 분담, 결합 지점, 데모 시나리오

---

## 기능 정의 — `spec/기능명세서.md`
- SAFE-001 (line 450): 비상 정지 및 안전 제어 (cross-cutting, robots와 공통)
- MAINT-001 (line 463): 유지보수 알림 (cross-cutting, alerts)

---

## 도메인 메모

### 핵심 규칙
- **에러 코드 체계 2종**: HTTP API `error.code` (AUTH_xxx/SEC_xxx/...) ↔ 도메인 알림용 `alerts.errorCode` (RB-xxx/GR-xxx/...) — 변환 매핑 없이 독립 운영
- **Idempotency-Key**: 위험 명령에 필수. scope enum: `ROBOT_COMMAND`, `GRIPPER_COMMAND`, `ROBOT_STOP`, `JOB_EXECUTE`, `FREE_DRIVE_TOGGLE`, `AGENT_ACCEPT`, `PRESET_RECALL`, `ANNOUNCEMENT_SEND`. 키 유일성: `(userId, scope, idempotencyKey)`
- **Advisory lock**: 모션 발행 API는 `pg_try_advisory_xact_lock(robotId)` 또는 Redis lock. 미획득 시 `ROBOT_002` 거부. stop은 lock 우회
- **IK/FK 변환**: Spring Boot가 책임. KDL/Pinocchio 권장. TCP↔joint 다중해 시 현재 자세 우선 → SAFETY 만족 해 차순위
- **DB 처리 순서**: IP 규칙 → JWT → 계정 상태 → 역할 → 컨트롤러
- **사이트 경계**: `siteId` composite FK + 서비스 계층 `siteMembers.status='ACTIVE'` 검증

### 보안 강화 우선순위 (P0/P1/P2)
- API 명세 §1 보안 강화 적용 범위 표 참조 (line 79~95 근처)

### 관련 도메인
- 에러 코드는 각 도메인별로 분산 정의되어 있고, common §1에 통합 표가 있음
- 모든 도메인이 common 정책을 따름
