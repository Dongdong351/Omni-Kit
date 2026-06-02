# Agent 도메인 (3차 MVP)

AI Agent (Gemini 기반) · 대화 세션 · 메시지 · 작업 제안 · 임베딩(pgvector RAG).

> 본 INDEX는 **포인터**다. 본문은 `docs/spec/`의 원본 명세서에만 있다.

---

## 백엔드 작업 시 읽을 곳

### API 명세 — `spec/API명세서.md`
| 섹션 | 라인 | 헤더 |
| --- | --- | --- |
| Agent 전체 (대화 + 메시지 + 제안 + 임베딩) | 2983 | `## 7. Agent` |
| AGENT-001~009 + EMBED-001/002 | 2983~ | (해당 섹션 안) |

### ERD — `spec/ERD명세서.md`
| 엔티티 | 라인 | 헤더 |
| --- | --- | --- |
| agentConversations | 1722 | `### 4.40 agentConversations` |
| agentMessages | 1740 | `### 4.41 agentMessages` |
| agentSuggestions | 1758 | `### 4.42 agentSuggestions` |
| embeddings | 1782 | `### 4.43 embeddings` |

### DDL — `spec/schema_postgres.sql`
- `agent_conversations` (634), `agent_messages` (647), `agent_suggestions` (660), `embeddings` (680)

---

## 프론트엔드 작업 시 읽을 곳

### 화면 명세 — `spec/화면명세서.md`
| 화면 | 라인 | 비고 |
| --- | --- | --- |
| WS-020 AI Agent | 454 | 3차 MVP. 대화 세션 + 메시지 + 작업 제안 패널 |

---

## 기능 정의 — `spec/기능명세서.md`
- AGENT-001 (line 471): Agent 기반 자동 작업 제안 (3차 MVP)

---

## 도메인 메모

### 진행 상황
- ❌ 3차 MVP — 미시작 (~30~45h)
- 담당: 정지용

### 결정 사항
- **인프라 분리**: FastAPI AI 서버가 Gemini API 호출 + 임베딩 처리. Spring Boot는 대화/제안 메타데이터 보관 + 사용자 권한 검증
- **벡터 차원**: `embeddings.embedding vector(768)` = Gemini `text-embedding-004` 기준
- **인덱스**: pgvector HNSW (`embeddings_vector_hnsw_idx ON embeddings USING hnsw (embedding vector_cosine_ops)`)
- **임베딩 source 종류**: `JOB`, `JOB_TEMPLATE`, `DOCUMENT`, `COMMAND_PRESET`, `ALERT`, `SUGGESTION`
- **제안 유형**: `JOB_OPTIMIZATION`, `NEW_SCENARIO`, `MAINTENANCE_HINT`, `COMMAND_RECOMMENDATION`
- **제안 상태**: `PENDING` → `REVIEWED`/`ACCEPTED`/`REJECTED`/`EXPIRED`
- **수락 시 새 작업 생성**: `agentSuggestions.generatedJobId` 연결, Idempotency scope=`AGENT_ACCEPT`
- **권한 범위**: admin = 사이트 전체, manager = 본인 그룹, worker = 본인

### 에러 코드
- `CONVERSATION_001`, `SUGGESTION_001`, `EMBEDDING_001`

### 관련 도메인
- `jobs`: 제안이 새 job 생성 (`generatedJobId`)
- `robots`: 제안이 특정 로봇 대상일 수 있음 (`agentSuggestions.robotId`)
