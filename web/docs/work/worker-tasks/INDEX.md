# Worker Tasks 도메인

작업자별 To-do 리스트 (사이트 내 일정 관리, 칸반 UI). `jobs`(로봇 Pick&Place)와 별개 도메인.

> 본 INDEX는 **포인터**다. 본문은 `docs/spec/`의 원본 명세서에만 있다.

---

## 백엔드 작업 시 읽을 곳

### API 명세 — `spec/API명세서.md`
| 섹션 | 라인 | 헤더 |
| --- | --- | --- |
| Worker Tasks 전체 (WT-001~008) | 4556 | `## 14. Worker Tasks` |

### ERD — `spec/ERD명세서.md`
| 섹션 | 라인 | 헤더 |
| --- | --- | --- |
| workerTasks 엔티티 + 관계 | 2559 | `### 9.1 workerTasks` |
| `jobs`와 관계 (별개 도메인 명시) | 2589 | `### 9.4 jobs와 관계` |

### DDL — `spec/schema_postgres.sql`
- `worker_tasks` (776) + `worker_tasks_one_in_progress_per_worker` partial unique index

---

## 프론트엔드 작업 시 읽을 곳

### 화면 명세 — `spec/화면명세서.md`
| 화면 | 라인 | 비고 |
| --- | --- | --- |
| WS-021 작업자 To-do (칸반) | 925 | worker = 본인 / manager = 본인 그룹 worker / admin = 사이트 전체 |

---

## 기능 정의 — `spec/기능명세서.md`
- 별도 기능 ID 없음 (기능명세서에 포함되지 않은 별도 운영 도메인)

---

## 도메인 메모

### 진행 상황
- ✅ **백엔드 완료** (WT-001~008, ~8h)
- ⏸ 프론트엔드 미시작 (WS-021, 칸반 UI ~8~12h)

### 결정 사항
- **별개 도메인**: `jobs`는 로봇 Pick&Place 시퀀스, `workerTasks`는 사람 작업자 To-do. 같은 사이트 안에서 분리 관리
- **status enum**: `PENDING` → `IN_PROGRESS` → `DONE` / `CANCELED`
- **priority**: `HIGH` / `MEDIUM`(기본) / `LOW`
- **한 worker IN_PROGRESS 1개 강제**: partial unique index `worker_tasks(worker_id) WHERE status='IN_PROGRESS'` (race condition 차단)
- **사이트 경계**: `workerTasks(siteId, workerId)` composite FK → `siteMembers`. 다른 사이트 worker 할당 불가
- **자동 시간 기록**: `started_at` (IN_PROGRESS 진입 시), `completed_at` (DONE 진입 시) — 서비스 계층에서 채움
- **권한**: 본인 작업은 본인이 변경, manager는 본인 그룹 worker 작업, admin은 사이트 전체

### 에러 코드
- `WT_001~005`: 400/403/404/409 (검증 / 권한 / not found / 중복 IN_PROGRESS)

### 관련 도메인
- `sites`: `siteMembers` composite FK
- `auth`: 인증된 사용자만 접근
