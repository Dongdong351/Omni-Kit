# WebSocket 도메인

실시간 이벤트 (3종) · 인증 ticket · 연결 상태 표시.

> 본 INDEX는 **포인터**다. 본문은 `docs/spec/`의 원본 명세서에만 있다.
> 별도 ERD/DDL 없음 — Spring Boot WebSocket 핸들러 + 다른 도메인 테이블 broadcast.

---

## 백엔드 작업 시 읽을 곳

### API 명세 — `spec/API명세서.md`
| 섹션 | 라인 | 헤더 |
| --- | --- | --- |
| WebSocket 전체 | 4244 | `## 12. WebSocket` |
| WS-001 `robot.status.updated` | 4274 | `### WS-001 robot.status.updated` |
| WS-002 `execution.progress.updated` | (이후) | `### WS-002` |
| WS-003 `alert.created` | (이후) | `### WS-003` |

### ERD — 별도 엔티티 없음
- broadcast 대상은 `robotCurrentStatus`(robots), `executions`/`executionStepLogs`(executions), `alerts`(alerts) 변경 이벤트

---

## 프론트엔드 작업 시 읽을 곳

### 구독하는 화면 — `spec/화면명세서.md`
| 이벤트 | 구독 화면 | 비고 |
| --- | --- | --- |
| `robot.status.updated` | WS-002, WS-003, WS-005, WS-008, 모바일 | 로봇 자세·TCP·관절각·연결 상태 |
| `execution.progress.updated` | WS-005 | 작업 실행 진행률 + step 결과 |
| `alert.created` | WS-007, 모바일 | 시스템 알림 + ANNOUNCEMENT push |

### 개발 가이드 — `spec/프론트엔드_개발가이드.md`
- §7.3 실시간 상태, §8 API 연동 (WebSocket ticket 정책)

---

## 도메인 메모

### 진행 상황
- ❌ 백엔드 미시작 (~12~16h, 3 이벤트 + 인증 ticket)
- ⏸ 프론트엔드 미시작
- 담당: 이지언

### 결정 사항
- **이벤트 3종만 1차 MVP**: `robot.status.updated`, `execution.progress.updated`, `alert.created`
- **인증 정책**: 쿠키 기반 upgrade 검증 또는 1회용 ticket 첫 메시지 인증. **URL query string으로 토큰 전달 금지** (프록시/NGINX/브라우저 로그 노출 방지)
- **연결 상태 표시**: `CONNECTED` / `DISCONNECTED` / `RECONNECTING`. 끊김 시 마지막 정상 수신 시각 + 마지막 상태값 유지
- **SIMULATED 어댑터가 broadcast**: 1차 MVP는 MQTT 보류 → 백엔드 시뮬레이터가 `robotCurrentStatus`/`executions` 갱신하면서 직접 WebSocket broadcast
- **권한 범위 필터**: 사용자 사이트/그룹/직접 할당 로봇 범위만 broadcast. 클라이언트 필터에 의존하지 않고 서버에서 발송 대상 결정

### 관련 도메인
- `robots`/`executions`/`alerts`: 이벤트 source
- `auth`: ticket 발급/검증
- `monitoring`: WebSocket 연결 상태 자체도 모니터링 대상
