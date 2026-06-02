# Monitoring 도메인

대시보드 · 운영 모니터링 (CPU/Memory/응답 시간/heartbeat/Prometheus/Grafana) · 알림 배송 이력 · 음성 명령 로그.

> 본 INDEX는 **포인터**다. 본문은 `docs/spec/`의 원본 명세서에만 있다.
> Monitoring은 별도 엔티티가 적고 cross-cutting 성격이 강하다 — `auditLogs`/`notificationDeliveries`/`voiceCommandLogs`는 다른 도메인 테이블 재활용.

---

## 백엔드 작업 시 읽을 곳

### API 명세 — `spec/API명세서.md`
| 섹션 | 라인 | 헤더 |
| --- | --- | --- |
| Dashboard | 1200 | `## 3. Dashboard` |
| Monitoring | 4223 | `## 11. Monitoring` |

### ERD — `spec/ERD명세서.md`
| 엔티티 | 라인 | 비고 |
| --- | --- | --- |
| auditLogs | 1665 | `common` 도메인과 공유 |
| notificationDeliveries | 1824 | `alerts` 도메인 |
| voiceCommandLogs | 1628 | `stt` 도메인 |
| robotCurrentStatus | 1585 | `robots` 도메인 |

### DDL — `spec/schema_postgres.sql`
- 별도 테이블 없음. cross-cutting 테이블 재활용: `audit_logs` (229), `notification_deliveries` (712), `voice_command_logs` (620), `robot_current_status` (590)

---

## 프론트엔드 작업 시 읽을 곳

### 화면 명세 — `spec/화면명세서.md`
| 화면 | 라인 | 비고 |
| --- | --- | --- |
| WS-002 메인 대시보드 | 132 | 로봇 상태 요약 + 최근 알림 |
| WS-008 운영 모니터링 | 251 | manager+ 전용. 알림 배송 + 음성 로그 패널 포함 |

### 개발 가이드 — `spec/프론트엔드_개발가이드.md`
- §11 로그와 알림 UI 기준

---

## 기능 정의 — `spec/기능명세서.md`
- DASH-001 (line 134): 데스크톱/웹 대시보드 및 장비 상태 조회
- MON-001 (line 364): 실시간 장비 모니터링

---

## 도메인 메모

### 진행 상황
- ❌ 백엔드 미시작 (~2~4h, 단순 조회 위주)
- ⏸ 프론트엔드: 와이어프레임만

### 결정 사항
- **외부 도구 연동**: Prometheus 수집 + Grafana 대시보드 링크 또는 내장 패널
- **WebSocket 상태 fallback**: 연결 끊김 시 마지막 정상 수신 시각 + 마지막 상태값 유지 표시
- **알림 배송 패널**: `delivery_status` 필터 (PENDING/SENT/FAILED/SKIPPED) + 시도 횟수 + 에러 메시지
- **음성 명령 로그 패널**: 인식 텍스트 / 매핑 명령 / 실행 여부

### 관련 도메인
- `robots`: `robotCurrentStatus` 실시간
- `alerts`: `notificationDeliveries` 배송 이력
- `stt`: `voiceCommandLogs`
- `common`: `auditLogs` 감사 추적
