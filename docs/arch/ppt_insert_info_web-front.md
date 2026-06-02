# [web-front] PPT 삽입용 정보

> **프로젝트**: omni-kit — AI Agent 기반 지능형 협동 로봇·온로봇 그리퍼 제어 플랫폼
> **파트 범위**: 데스크톱 운영자/관리자용 웹앱(`web/frontend/`) + 모바일 작업자용 웹앱(`web/frontend-mobile/`)

---

## 1. 한 줄 요약

PolyScope 펜던트를 대체하는 **브라우저 기반 통합 운영 콘솔**.
역할(operator / manager / admin)과 기기(모바일 / 태블릿·PC)에 따라 자동 분기되며, 3D URDF 뷰로 로봇 상태를 실시간 시각화하고 LLM 대화·STT 토글·작업 빌더·모니터링을 한 화면에서 다룬다.

---

## 2. 기술 스택

| 영역 | 채택 기술 | 이유 |
|---|---|---|
| 프레임워크 | React 19 + TypeScript 5.9 | 컴포넌트 단위 분리 + 타입 안정성 |
| 빌드 도구 | Vite 6 | 핫리로드 속도 + 가벼운 빌드 |
| 라우팅 | react-router 7 | nested route 가드 패턴 |
| 데이터 | TanStack Query 5 + axios | 서버 상태 캐싱·재시도 자동화 |
| 폼 | react-hook-form + zod | 선언적 검증 |
| 인증 | `@simplewebauthn/browser` 13 | FIDO2 패스키 |
| 실시간 | 네이티브 `WebSocket` + `@stomp/stompjs` + `sockjs-client` | 단일 세션 정책 + STOMP 토픽 구독 |
| 3D 뷰 | three.js + `@react-three/fiber` + `urdf-loader` | 로봇 자세 시각화 |
| 모바일 앱 | 별도 Vite 번들(`web/frontend-mobile/`) | operator 전용 경량 화면 |
| E2E 테스트 | Playwright 1.59 | 시나리오 검증 |

---

## 3. 화면·라우팅 구조

### 3.1 기기 × 역할 자동 분기 (정책 2026-05-18)

| 사용자 | 기기 | 진입 화면 |
|---|---|---|
| operator | 모바일/PC 무관 | `/mobile` (작업자 칸반·STT 토글) |
| manager · admin | 폰 | `/use-desktop` 안내 화면 |
| manager · admin | 태블릿·PC | `/dashboard` (데스크톱 풀 UI) |

device 화이트리스트가 PENDING 상태이면 `/pending-approval`로 게이트. operator는 device 검사를 우회한다.

### 3.2 라우트 맵 (`src/app/App.tsx`)

```
/login, /auth/password/reset          — 비로그인 전용
/pending-approval                     — device 승인 대기
/mobile                               — operator
/dashboard                            — manager·admin
/robots, /robots/control              — 로봇 리스트 + 실시간 제어
/waypoints                            — 좌표·자세 저장소
/recipes/workspace                    — 작업 레시피 빌더
/executions                           — 실행 이력
/alerts                               — 알림 인박스
/admin/{sessions,client-devices,mfa,site,tool-io}  — 관리자 전용
```

### 3.3 핵심 컴포넌트 (`src/components/operations/`)

- **`LlmChatSticker.tsx`** — 화면 우하단 부유 챗 패널. LLM 대화 이벤트(WebSocket) 실시간 표시 + 사용자 발화 트리거.
- **`AxisJogStack.tsx`** — base / tool / joint 축 단위 jog 컨트롤. 백엔드 `RealRobotJogService` 호출.
- **`StepCommandPalette.tsx` / `StepCoordEditor.tsx`** — Pick & Place 시나리오 단계 편집기.
- **`QuickActionGrid.tsx`** — Home·Pick Ready·E-Stop 등 단일 클릭 제어.
- **`SpeedPill.tsx`** — vel/acc scale 토글 (0.1 / 0.3 / 0.5).
- **`UrdfRobot.tsx`** (`components/robots/`) — three.js로 URDF 모델 렌더링, joint_states 토픽을 실시간 반영.

---

## 4. 백엔드 연동 표면

### 4.1 REST API (`src/lib/api/*.ts`)

| 파일 | 책임 |
|---|---|
| `auth.ts` | 로그인·세션·MFA·WebAuthn |
| `robot.ts` | 로봇 상태·명령·jog·gripper |
| `gripper.ts` / `model.ts` / `domain.ts` | 그리퍼 풀, 모델 메타, 도메인 enum |
| `waypoint.ts` / `job.ts` / `execution.ts` | 좌표 저장소·작업·실행 이력 |
| `alert.ts` / `dashboard.ts` | 알림·운영 대시보드 |
| `clientDevice.ts` / `site.ts` | 장치 화이트리스트·사업장 |

axios 인스턴스가 access token을 자동 부착하고, **401·세션 takeover 시 자동 로그아웃**.

### 4.2 WebSocket 실시간 이벤트 (`src/lib/ws.ts`)

| 이벤트 | 소스 | 화면 |
|---|---|---|
| `robot.status.updated` | 백엔드 broadcast (MQTT evt/* 흡수) | 제어/모니터링/모바일 |
| `execution.progress.updated` | 백엔드 simulator/real bridge | 실행 추적 |
| `alert.created` | AlertService | 알림 패널 |
| LLM 대화 메시지 (`LlmConversationWsHandler`) | ROS `web_bridge` → 백엔드 → WS | LlmChatSticker |

**단일 세션 정책** — `WS_SUPERSEDED` 4401 코드 수신 시 토큰 폐기 후 `/login?takeover=1` 강제 이동.

---

## 5. 인증·세션 흐름

1. 사용자가 이메일/비번 로그인 → JWT access 15분, refresh 30일 sliding.
2. WebAuthn 패스키 등록 시 두 번째 로그인부터 패스키만으로 진입.
3. `useAuth()` 컨텍스트가 `user`·`device`·`booting` 상태를 노출.
4. `ProtectedRoute` / `PublicOnlyRoute` / `DesktopOnlyRoute` / `PendingApprovalRoute` 4개 가드가 기기·역할·device 승인 상태에 따라 자동 redirect.

---

## 6. 모바일 트랙 (`web/frontend-mobile/`)

- 별도 Vite 번들(`port 5174`).
- operator 전용 — 로그인 후 `MobileMainPage`만 노출.
- WebView 임베드 가능 (시연 단말: 갤럭시 탭) → STT는 단말 측에서 처리하고 텍스트만 백엔드로 전송하는 정책.

---

## 7. 와이어프레임 정합

- 디자인 단일 출처: `web/docs/spec/와이어프레임/`, `모바일_와이어프레임/`, `태블릿_와이어프레임/`.
- `wireframe.css` + `tokens.css`로 토큰화된 디자인 시스템.
- 검증 도구: `web/.claude/work/screens/INDEX.md` 화면별 도메인 매핑.

---

## 8. 시연·발표에서 보여줄 포인트

1. **단일 콘솔에서 PolyScope 대체** — 좌표 jog · waypoint 저장 · 시나리오 실행 · 3D 뷰 모두 한 화면.
2. **기기·역할별 자동 분기** — 같은 URL이라도 operator는 모바일, manager는 데스크톱으로 자동 라우팅.
3. **실시간 LLM 대화 스티커** — WebSocket으로 받은 `ConversationMessage`를 화면 위에 띄워 음성 명령과 GUI가 한 흐름임을 시각화.
4. **WebAuthn 패스키 로그인** — 산업 현장의 빠른 재로그인.
5. **단일 세션 강제만료** — 동일 계정 중복 로그인 시 즉시 takeover(보안).

---

## 9. 향후 개선 후보

- 3D URDF 뷰에 충돌 영역·워크스페이스 바운드 오버레이.
- 모바일 트랙에서 native WebRTC 마이크 캡처로 STT를 직접 트리거.
- Suggestion 패널 — 백엔드 `agentSuggestions` 도메인(3차 MVP)과 연동.
