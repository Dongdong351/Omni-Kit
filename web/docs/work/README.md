# work/ — 도메인별 작업 인덱스

`docs/spec/`의 원본 명세서를 도메인 단위로 빠르게 찾기 위한 **포인터 모음**. 본문 복사 X, 라인+헤더만.

## 사용법

1. 작업 시작 시 도메인 폴더의 `INDEX.md`를 먼저 읽는다 (예: 로봇 제어 작업이면 `work/robots/INDEX.md`).
2. INDEX의 **백엔드/프론트엔드 표**를 보고 `spec/`의 어느 파일·라인을 읽을지 결정한다.
3. INDEX의 **도메인 메모**(진행 상황·결정 사항·주의점)도 함께 본다.
4. 라인 번호가 안 맞으면 표의 **헤더 텍스트**로 grep해서 다시 찾는다.

## 도메인 목록

| 도메인 | 설명 |
| --- | --- |
| [common](./common/INDEX.md) | 공통 정책·에러 코드·권한 매트릭스·idempotency·advisory lock·IK/FK |
| [auth](./auth/INDEX.md) | 회원 인증·세션·이메일·MFA·비밀번호 |
| [sites](./sites/INDEX.md) | 사업장·그룹·위임·멤버 |
| [clients](./clients/INDEX.md) | 장치 등록·heartbeat·화이트리스트·WebAuthn |
| [robots](./robots/INDEX.md) | 제어·모델·Tool·I/O·안전·프리셋·Free Drive·SIMULATED |
| [jobs](./jobs/INDEX.md) | 작업·waypoint·grid·블록 편집 |
| [executions](./executions/INDEX.md) | 실행 이력·step 로그 |
| [alerts](./alerts/INDEX.md) | 시스템 알림·공지·배송 채널 |
| [monitoring](./monitoring/INDEX.md) | 대시보드·운영 모니터링 |
| [stt](./stt/INDEX.md) | 음성 명령·로컬 STT |
| [agent](./agent/INDEX.md) | AI Agent (3차 MVP)·임베딩·RAG |
| [worker-tasks](./worker-tasks/INDEX.md) | 작업자 To-do 칸반 |
| [websocket](./websocket/INDEX.md) | 실시간 이벤트 3종 + 인증 ticket |
| [screens](./screens/INDEX.md) | 화면별 → 도메인 매핑 |

## 명세서 변경 시

원본 `spec/*.md`만 갱신하면 된다. INDEX는 라인이 크게 어긋났을 때만 손본다 (헤더 텍스트가 살아 있으면 grep으로 자동 보정).

도메인 메모(진행 상황·결정 사항)는 작업 진행하면서 INDEX.md를 직접 갱신한다.
