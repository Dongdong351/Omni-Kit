# Sites 도메인

사업장(site) · 그룹(workerGroup) · 멤버십(siteMembers) · admin 위임 · manager 임명.

> 본 INDEX는 **포인터**다. 본문은 `docs/spec/`의 원본 명세서에만 있다.

---

## 백엔드 작업 시 읽을 곳

### API 명세 — `spec/API명세서.md`
| 섹션 | 라인 | 헤더 |
| --- | --- | --- |
| Site admin 전체 (사이트·멤버·그룹·위임) | 1104 | `## 2.2 Site admin` |
| SITE-002/003/011/012/018/019 (사이트·멤버) | 1104~ | (해당 섹션 안) |
| SITE-020 admin 위임 | 1104~ | `### SITE-020` |
| SITE-021~024 그룹 CRUD | 1104~ | `### SITE-021`~`### SITE-024` |

### ERD — `spec/ERD명세서.md`
| 엔티티 | 라인 | 헤더 |
| --- | --- | --- |
| sites | 799 | `### 4.1.1 sites` |
| siteMembers | 816 | `### 4.1.2 siteMembers` |
| workerGroups | 844 | `### 4.1.9 workerGroups` |

### DDL — `spec/schema_postgres.sql`
- `sites` (25), `worker_groups` (37), `site_members` (49)

---

## 프론트엔드 작업 시 읽을 곳

### 화면 명세 — `spec/화면명세서.md`
| 화면 | 라인 | 비고 |
| --- | --- | --- |
| WS-016 사업장 관리 (그룹·멤버·위임) | 414 | admin 전체 / manager 본인 그룹 worker만 |

---

## 기능 정의 — `spec/기능명세서.md`
- 별도 SITE-xxx 기능 ID 없음. 권한 모델은 §3 사용자 역할 + 권한 매트릭스(common) 참조.

---

## 도메인 메모

### 진행 상황
- ✅ 백엔드: SITE-002/003/011/012/018/019 완료
- ⏸ 백엔드 잔여: SITE-020(위임), SITE-021~024(그룹 CRUD)
- ⏸ 프론트엔드: WS-016 와이어프레임만

### 결정 사항
- **3-역할 모델**: `admin` (사이트당 1명) / `manager` (그룹당 1명) / `worker`
- **admin은 임명 불가, 위임만**: `POST /sites/{siteId}/admin-transfer` (`confirmText="TRANSFER_ADMIN"`). 본인은 자동 manager 강등
- **manager 임명**: admin이 멤버 추가 시 `siteRole=manager` + `groupId` 명시. 위임 흐름 없음 (퇴사 시 admin이 다시 임명)
- **그룹 CRUD**: admin 전용. 그룹당 manager 1명은 partial unique index로 강제: `site_members(group_id) WHERE site_role='manager' AND status='ACTIVE'`
- **사이트 자체 생성**: 부트스트랩 위해 인증된 사용자 누구나 `POST /api/v1/sites` 호출 가능. 생성자 자동 admin
- **멤버 직접 추가만**: `permissionRequests`(가입 신청) 폐기. admin이 `POST /sites/{siteId}/members`로 직접 추가

### 에러 코드
- `SITE_001~003`: not found / code conflict / member not found
- `SITE_004`: 중복 멤버
- `SITE_005`: 마지막 admin 제거 거부 (위임 흐름 안내)
- `SITE_006`: admin 임명 시도 (`addMember`/`updateRole`로는 불가, 위임만)
- `SITE_007`: 그룹당 manager 1명 위반
- `SITE_008`: 그룹 없음

### 관련 도메인
- `auth`: 로그인 응답 `siteRoles[]` 구조에 사이트 역할 매핑
- `clients`: 장치는 `(siteId, installId)` UNIQUE
- `robots`/`jobs`/`alerts`: `siteId` composite FK로 경계 강제
