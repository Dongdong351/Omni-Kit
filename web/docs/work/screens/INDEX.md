# Screens INDEX

화면별 → 도메인 매핑 인덱스. 화면 단위로 작업할 때 어떤 도메인 INDEX를 같이 봐야 하는지 정리.

> 화면 본문은 `docs/spec/화면명세서.md`에 있다. 각 화면이 호출하는 API/ERD는 `work/{도메인}/INDEX.md` 참고.
> 화면-API 정밀 매핑은 `docs/spec/작업분배_화면-API매핑.md` §1 참조.

---

## 화면별 라인 + 관련 도메인

| 화면 | 라인 | MVP | 권한 | 관련 도메인 |
| --- | ---: | --- | --- | --- |
| WS-001 로그인 | 89 | 1차 | 비로그인 | `auth` |
| WS-002 메인 대시보드 | 132 | 1차 | 인증 모두 | `monitoring`, `robots`, `alerts`, `websocket` |
| WS-003 실시간 제어 ⭐ | 152 | 1차 | admin·manager·worker | `robots` (메인) + `stt` + `websocket` |
| WS-004 작업 저장/편집 ⭐ | 181 | 1차+2차 | worker+ | `jobs` (메인) + `robots`(spec 표시) |
| WS-005 작업 실행 | 202 | 1차 | 직접 할당 로봇 | `jobs`, `executions`, `robots`, `websocket` |
| WS-006 작업 이력 | 226 | 1차 | manager+ | `executions` |
| WS-007 알림/이벤트 | 239 | 2차 | 인증 모두 | `alerts`, `websocket` |
| WS-008 운영 모니터링 | 251 | 1차 | manager+ | `monitoring`, `alerts`(배송), `stt`(로그) |
| WS-009 세션 관리 | 327 | 1차 | admin | `auth` |
| WS-010 이메일 인증 | 340 | 1차 | 비로그인 | `auth` |
| WS-011 비밀번호 찾기 | 359 | 1차 | 비로그인 | `auth` |
| WS-012 회원정보 | 383 | 1차 | 인증 모두 | `auth` + `alerts`(NOTIF) + `clients`(내 장치) |
| WS-013 데스크톱 장치 관리 | 271 | 1차 | admin / manager | `clients` |
| WS-014 관리자 MFA | 309 | 2차 | admin | `auth` |
| WS-015 앱 다운로드 | (별도) | 1차 | 비로그인 | (정적) |
| WS-016 사업장 관리 | 414 | 1차 | admin / manager | `sites` |
| WS-019 Tool · I/O 설정 | 439 | 1차 | admin | `robots` |
| WS-020 AI Agent | 454 | 3차 | 인증 모두 | `agent` |
| WS-021 작업자 To-do | 925 | 1차 | 모두 | `worker-tasks` |
| WS-022 권한 부여 대기 | 877 | 1차 | 멤버십 없는 인증 사용자 | `clients` + `auth` |
| 모바일 라우트 `/mobile` | 470 | 1차 | admin / manager | `robots`(정지) + `alerts`(공지/확인) + `jobs`(작업 시작) |

---

## 공통 UI/반응형/권한 매트릭스 (cross-cutting)

화면 작업 시 거의 항상 같이 봐야 하는 섹션:
- `spec/화면명세서.md` §4 공통 UI 요구사항 (line 516) — 반응형 BP·라우팅 가드·드래그앤드롭·STT·공지 push
- `spec/화면명세서.md` §5 권한별 접근 기준 (line 564) — admin/manager/worker 매트릭스
- `spec/화면명세서.md` §6 화면별 주요 데이터 매핑 (line 562 부근) — 각 화면의 read/write 엔티티 + WS 이벤트
- `spec/프론트엔드_개발가이드.md` 전체 — 기술 스택·라우팅·상태·반응형·테스트

---

## 와이어프레임

`spec/와이어프레임/`, `spec/태블릿_와이어프레임/`, `spec/모바일_와이어프레임/` — 각 BP별 정적 HTML mockup (`index.html` + `app.js` + `styles.css` + `fonts/`).

---

## 도메인 메모

### 화면 진행 상황 (2026-04-29 기준)
- 모든 화면이 와이어프레임 단계. React/Vite/Tauri 본격 구현 미시작
- 먼저 정착할 공통 인프라: 디자인 토큰·라우터 가드·인증 클라이언트·반응형 BP·WebSocket 훅·Three.js R3F 셋업

### 화면 분담 (`spec/작업분배_업무자별.md`)
- **손지유 (계정·관리·알림)**: WS-001/009~012/013/015/016/021/022 + 모바일
- **이지언 (로봇·작업·실시간 + 인프라)**: WS-002/003/004/005/006/008
- **정지용 (AI·STT)**: WS-020 + WS-003 음성 패널 (BE)
