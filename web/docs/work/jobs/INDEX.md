# Jobs 도메인

작업 정의 · 단계(jobSteps) · waypoint · 좌표계(frame) · transform · grid · 블록 편집 · 작업자 입력 스키마.

> 본 INDEX는 **포인터**다. 본문은 `docs/spec/`의 원본 명세서에만 있다.

---

## 백엔드 작업 시 읽을 곳

### API 명세 — `spec/API명세서.md`
| 섹션 | 라인 | 헤더 |
| --- | --- | --- |
| Jobs 전체 (Job·Waypoint·Frame·Transform·Grid·Definition) | 3237 | `## 8. Jobs` |
| JOB-001~008 (1차 MVP) | 3237~ | (해당 섹션 안) |
| WAYPOINT-001~005 (1차 MVP) | 3237~ | (해당 섹션 안) |
| FRAME/TRANSFORM/GRID/FLOW/OPERATOR/TEMPLATE (2차+) | 3237~ | (해당 섹션 안) |

### ERD — `spec/ERD명세서.md`
| 엔티티 | 라인 | 헤더 |
| --- | --- | --- |
| jobs | 1207 | `### 4.13 jobs` |
| jobSteps | 1230 | `### 4.14 jobSteps` |
| waypoints | 1363 | `### 4.27 waypoints` |
| coordinateFrames | 1388 | `### 4.28 coordinateFrames` |
| positionTransforms | 1403 | `### 4.29 positionTransforms` |
| jobGrids | 1423 | `### 4.30 jobGrids` |

### DDL — `spec/schema_postgres.sql`
- `jobs` (394), `waypoints` (419), `coordinate_frames` (435), `position_transforms` (445), `job_grids` (459), `job_steps` (483)

---

## 프론트엔드 작업 시 읽을 곳

### 화면 명세 — `spec/화면명세서.md`
| 화면 | 라인 | 비고 |
| --- | --- | --- |
| WS-004 작업 저장/편집 ⭐ 가장 큰 화면 | 181 | 좌표·자세·블록 편집·드래그앤드롭·입력 스키마 |
| WS-005 작업 실행 | 202 | 직접 할당 로봇만 / 작업자 입력 폼 / 반복 횟수 |

### 개발 가이드 — `spec/프론트엔드_개발가이드.md`
- §3.1/3.2 화면 범위, §5.2 화면별 UI 기준 (작업 저장/실행)

---

## 기능 정의 — `spec/기능명세서.md`
- JOB-001 (298): 작업 좌표 및 자세 저장
- JOB-002 (314): 저장 작업 반복 실행
- JOB-003 (323): 블록코딩식 작업 시나리오 편집 (2차 MVP)
- JOB-004 (340): Pick-Move-Place 시나리오 실행

---

## 도메인 메모

### 진행 상황
- ❌ 백엔드 미시작 (~30~50h 1차, +25~40h 2차)
- ⏸ 프론트엔드: 와이어프레임만

### 결정 사항
- **좌표/조인트각 동시 NOT NULL 정책**: `waypoints`/`jobSteps`/`robotPresetPositions` 모두 TCP(`posX/Y/Z+rotX/Y/Z`)와 `jointAnglesJson`(6축) 둘 다 NOT NULL. 사용자가 한쪽만 입력 → 서버 IK/FK로 다른 표현 계산
- **모션 실행 시 우선순위**: `jointAnglesJson` 우선 사용 (IK 다중해 모호성 회피). TCP는 검증·표시·로그용
- **stepOrder**: `(jobId, stepOrder)` UNIQUE. 드래그앤드롭 재정렬 시 `PATCH /jobs/{id}/steps/reorder`
- **참조 우선순위**: `transformId` > `waypointId` > 직접값. `gridId`는 preview/validate에서 cell 확장
- **블록 편집 원본**: `jobs.definitionJson` (편집기 상태). 실행은 평탄화된 `jobSteps`로
- **작업자 입력 스키마**: `jobs.inputSchemaJson` (NUMBER/BOOLEAN/STRING/SELECT). 실행 시 `executions.operatorInputValuesJson`에 스냅샷
- **작업 소유**: `jobs.ownerUserId`. worker는 본인 작업만, manager는 본인 그룹 worker 작업, admin은 사이트 전체
- **실행 권한**: 권한이 아니라 **직접 할당 로봇(`robots.userId = me`)** 만 작업 실행 가능 (모든 역할 동일 규칙)
- **Idempotency-Key 필수**: scope=`JOB_EXECUTE`

### 에러 코드
- `JOB_001~004`: not found / 단계 데이터 / 검증 실패 / 모션 파라미터 오류
- `WAYPOINT_001`, `FRAME_001`, `TRANSFORM_001`, `GRID_001`, `FLOW_001`, `OPERATOR_001`
- `RESOURCE_001`: 다른 작업/실행 이력에서 참조 중이라 삭제 불가

### 2차+ 확장
- `FRAME`/`TRANSFORM`/`GRID` 본격 활용 (1차에서는 직접 좌표 위주)
- 블록 에디터 정착, 조건/반복 블록은 future
- `jobFlowNodes`/`jobFlowEdges`/`jobTemplates`/`jobOperatorInputs` 별도 테이블 분리 (현재는 JSON으로 통합)

### 관련 도메인
- `robots`: 직접 할당 로봇 검증 + Free Drive 활성 시 거부
- `executions`: 실행 결과는 별도 도메인
- `agent`: AI 제안이 새 job 생성 시 `agentSuggestions.generatedJobId` 연결
