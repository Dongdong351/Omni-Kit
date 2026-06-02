# Executions 도메인

작업 실행 이력 · 단계별 step 로그 · SIMULATED 어댑터 진행률.

> 본 INDEX는 **포인터**다. 본문은 `docs/spec/`의 원본 명세서에만 있다.

---

## 백엔드 작업 시 읽을 곳

### API 명세 — `spec/API명세서.md`
| 섹션 | 라인 | 헤더 |
| --- | --- | --- |
| Executions 전체 | 3828 | `## 9. Executions` |
| EXEC-001/002 (이력 조회·상세 로그) | 3828~ | (해당 섹션 안) |

### ERD — `spec/ERD명세서.md`
| 엔티티 | 라인 | 헤더 |
| --- | --- | --- |
| executions | 1449 | `### 4.31 executions` |
| executionStepLogs | 1464 | `### 4.32 executionStepLogs` |

### DDL — `spec/schema_postgres.sql`
- `executions` (515), `execution_step_logs` (529)

---

## 프론트엔드 작업 시 읽을 곳

### 화면 명세 — `spec/화면명세서.md`
| 화면 | 라인 | 비고 |
| --- | --- | --- |
| WS-005 작업 실행 (실시간 진행률) | 202 | `execution.progress.updated` 구독 |
| WS-006 작업 이력 | 226 | manager+ 전용 |

---

## 기능 정의 — `spec/기능명세서.md`
- EXEC-001 (line 352): 작업 이력 및 단순 로그 조회

---

## 도메인 메모

### 진행 상황
- ❌ 백엔드 미시작 (~5~8h)
- ⏸ 프론트엔드: 와이어프레임만

### 결정 사항
- **status enum**: `READY`, `RUNNING`, `SUCCESS`, `FAILED`, `STOPPED`
- **executionStepLogs는 manager+ 전용 노출**: worker에게는 상세 실행 로그 비공개
- **operatorInputValuesJson**: `jobs.inputSchemaJson`으로 정의된 폼 값을 실행 시점에 스냅샷
- **SIMULATED 어댑터가 직접 갱신**: 명령 수신 → `executions.status` 변경 + step별 `executionStepLogs` 추가 + WebSocket `execution.progress.updated` broadcast (1차 MVP)
- **step lock**: 같은 `executionId` step 추가는 `(executionId, stepOrder)` UNIQUE로 직렬화
- **executionStepLogs.actionType/status**: `jobSteps`와 같은 enum (PICK/MOVE/PLACE/HOME/WAYPOINT × READY/RUNNING/SUCCESS/FAILED/STOPPED)

### 에러 코드
- `EXEC_001`: not found

### 관련 도메인
- `jobs`: `executions.jobId` 참조
- `robots`: `executions.robotId`. SIMULATED 어댑터는 robots와 executions 둘 다 갱신
- `websocket`: `execution.progress.updated` 이벤트
- `alerts`: 실행 실패 시 `alerts.executionId`/`alerts.errorCode` 연결
