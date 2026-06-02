# OMNI-KIT 프론트엔드 와이어프레임 정합 패치

## 목적
`web/docs/spec/와이어프레임/` 의 PC용 와이어프레임 (vanilla JS 프로토타입) 화면 충실도를 React 구현체(`web/frontend/src/pages/`)가 따라가도록 일괄 정합한다. 현재 라우트는 모두 존재하지만 화면 구성·정보 밀도·인터랙션이 와이어프레임과 어긋나 있고, 일부 화면은 충실도 20~30% 수준이다. 이 핸드오프 하나로 PC 와이어프레임의 모든 핵심 화면을 같은 정보 아키텍처·CSS 토큰·핵심 인터랙션 수준으로 끌어올린다.

태블릿(`web/docs/spec/태블릿_와이어프레임/`)과 모바일(`web/docs/spec/모바일_와이어프레임/`) 정합은 **본 핸드오프 범위 밖** — 별도 후속 핸드오프로 분리.

---

## 사전 학습 (반드시 먼저 읽을 것)

1. `web/docs/spec/와이어프레임/index.html` — 전체 화면 마크업·DOM 구조·data-* 속성
2. `web/docs/spec/와이어프레임/styles.css` (3930줄) — CSS 토큰·panel·stat-chip·axis-control·step-list·grid 레이아웃 정의. **여기서 클래스명·구조를 그대로 React로 옮기는 것이 핵심.**
3. `web/docs/spec/와이어프레임/app.js` (3665줄) — 인터랙션 로직 (필요한 부분만 참고. 우리 구현은 API 클라이언트 + StompJS WS를 쓰니까 1:1로 옮기지 않음)
4. `docs/spec/화면명세서.md` — 각 WS-NNN의 의도·필수 요소·역할별 노출 규칙
5. `CONTRIBUTING.md` — 프로젝트 협업 규칙
6. 기존 UI 프리미티브:
   - `web/frontend/src/components/ui/`: Button, FormField, StatusPill, MetricCard, ActionDialog, EmptyState
   - `web/frontend/src/components/layout/AppShell.tsx` — 사이드바·토픽바 셸
7. 기존 페이지: `web/frontend/src/pages/{AccountPages, AdminPages, AlertsPage, AuthPages, OperationsPages, MobilePage, pageData}.tsx`

---

## 절대 건드리지 말 것 (제약)

- **라우트 정의 (`web/frontend/src/app/App.tsx`, `routing.tsx`)** — 경로·가드·역할 분기 모두 유지
- **API 클라이언트 시그니처 (`web/frontend/src/lib/api/*.ts`)** — 함수명·파라미터 모양·반환 타입 동일하게 유지. 새 호출이 필요하면 같은 파일에 함수를 추가
- **인증/AuthContext, WebSocket 클라이언트(`createStompClient`), useAsyncData·shouldUseLocalSeedData·seed* 시드 데이터** — 호출 패턴 그대로
- **백엔드, application.yml, gradle, docker-compose, mosquitto/nginx 설정** — 일체 손대지 말 것
- **도메인 타입(`web/frontend/src/lib/auth/types.ts`, `lib/api/domain.ts`)** — 새 필드 **추가**는 허용, 기존 필드 변경·제거 금지
- **모바일 페이지(`MobilePage.tsx`)·MobileShell** — 본 핸드오프 범위 밖

---

## 작업 원칙

1. **클래스명은 와이어프레임의 것을 우선 채택**. React 페이지에서 `className="dashboard-grid"`, `className="stat-chip stat-normal"`, `className="axis-control-stack"` 같은 와이어프레임 클래스를 그대로 사용. 필요한 CSS는 새 파일 `web/frontend/src/styles/wireframe.css` 를 만들고 `main.tsx`에서 import. 와이어프레임 `styles.css` 의 관련 섹션을 발췌해 옮기되, 글로벌 reset/body 같은 것은 가져오지 말 것 — **panel·grid·chip·axis·step·alert 관련 룰만** 발췌.
2. **기존 UI 프리미티브 우선**. Button/FormField/StatusPill/MetricCard/ActionDialog로 처리 가능한 곳은 새 컴포넌트를 만들지 말 것. 와이어프레임에만 있는 것 (예: axis-jog 버튼, stat-chip, step palette modal)은 `web/frontend/src/components/ui/` 또는 `components/operations/` 하위에 신규 컴포넌트로 추가.
3. **seed 데이터로도 화면이 그대로 보여야 함**. 백엔드 없이 `npm run dev` → 시드 데이터로 모든 새 UI 요소가 의미 있게 렌더되어야 한다 (`shouldUseLocalSeedData()` 분기 유지). 새 UI에 필요한 추가 시드 필드는 `pageData.ts`에 추가.
4. **WS-NNN eyebrow 라벨 유지**. 화면 상단에는 와이어프레임처럼 `<p className="eyebrow">WS-002</p>` 같은 식별자를 노출. 사용자 점검용.
5. **점진 PR이 아니라 단일 PR**. 모든 화면을 한 PR에 묶어서 처리. 페이지별 커밋은 분리해도 무방.

---

## 작업 페이즈

### Phase 0 — 사전 점검 & 갭 노트
시작 전에 5개 핵심 화면(WS-002 / WS-003 / WS-004 / WS-005 / WS-019)을 와이어프레임 index.html과 1:1로 매핑해 `notes/wireframe_gap.md` (임시 작업 파일, 작업 후 삭제 가능)에 갭 표를 만들어 두고 시작. 임의 추측 줄임.

### Phase 1 — 공통 스타일 토큰 이식
- `web/frontend/src/styles/wireframe.css` 신규 생성. 와이어프레임 `styles.css`에서 다음 섹션을 발췌해 그대로 옮긴다 (글로벌 reset·body·font-face는 제외):
  - `.panel`, `.panel-head`, `.panel-header`, `.eyebrow`, `.panel-note`
  - `.stat-chip`, `.stat-dot`, `.panel-stat-row`, 색상 modifier (`.stat-normal/.stat-error/.stat-broken/.stat-offline/.stat-unread/.stat-total`)
  - `.dashboard-grid`, `.control-grid`, `.job-edit-grid`, `.job-run-grid`, `.history-grid`, `.alerts-grid`, `.site-mgmt-grid`, `.tool-io-grid`, `.profile-grid`, `.sessions-grid`, `.mfa-grid`
  - `.robot-card-grid`, `.robot-card` (있다면)
  - `.control-tabs`, `.control-tab`, `.control-tab-pane`, `.axis-control-stack`, `.axis-row`, `.axis-btn`, `.axis-circle`, `.axis-circle-value`, `.axis-divider`, `.quick-action-grid`, `.preset-section-head`
  - `.tcp-tab-head`, `.tcp-frame-select`, `.frame-eyebrow`
  - `.job-list`, `.job-edit-list`, `.job-steps-panel`, `.step-list`, `.coord-grid`, `.joint-grid`
  - `.step-command-modal`, `.step-command-dialog`, `.step-command-grid`
  - `.job-run-step`, `.step-num`, `.run-mode-toggle`, `.run-mode-btn`, `.run-count-label`, `.run-progress-block`, `.progress-track`, `.run-fleet-status`, `.run-state-title`
  - `.status-speed-pill`, `.status-speed-btn`, `.status-speed-meta`, `.status-speed-input`, `.top-speed-pill`
  - `.history-table`, `.history-detail-panel`, `.history-list-panel`, `.step-detail`, `.filter-row`
  - `.alert-list`, `.alerts-list-panel`, `.alerts-detail-panel`, `.alert-popup-stack`
  - `.voice-indicator`, `.voice-pulse`, `.voice-indicator-meta`
  - `.tool-list`, `.tool-list-panel`, `.tool-config-panel`, `.io-panel`, `.io-table`
  - `.site-overview-panel`, `.site-groups-panel`, `.site-members-panel`, `.site-add-member-panel`, `.group-add-form`, `.role-banner`
  - `.run-robot-label`, `.run-robot-meta`, `.run-step2-actions`, `.run-step3-actions`, `.run-add-job-btn`
  - 보조 토큰: `.ghost-btn.small`, `.primary-btn.small`, `.primary-btn.danger`, `.danger`, `.brand-mark`, `.button-row`, `.data-list`, `.data-item`, `.status-list`, `.status-row`, `.status-pill`, `.toast`, `.confirm-modal`, `.confirm-dialog`
- 글로벌은 손대지 말 것. 폰트 face는 기존 `index.html`에서 처리 중인 GmarketSans 그대로.
- `web/frontend/src/main.tsx` (또는 진입점)에 `import './styles/wireframe.css'` 추가.

### Phase 2~6 — 화면별 정합

각 페이즈는 **해당 wireframe 섹션의 마크업·정보 위계·핵심 인터랙션을 그대로 React로 옮기는 것**이 목표. 데이터·API 호출은 기존 API 클라이언트와 시드를 그대로 사용한다.

#### Phase 2 — WS-002 메인 대시보드 (`OperationsPages.tsx::DashboardPage`)

와이어프레임 참조: `index.html` 라인 ~170-234 (`section#dashboard`)

필수 요소:
- **7:3 grid** (`.dashboard-grid`) — 좌: 멀티로봇 fleet 패널, 우: 알림 패널 (`data-role="manager admin"` — operator는 노출 안 함)
- 좌 패널 head: eyebrow "전체 로봇 · {fleetScopeLabel}", h2, 우측 버튼 row
  - 전체 선택 / 선택 해제 / ⏻ 연결·해제 (선택 로봇 통신 토글, 혼재 시 disabled) / **■ 전체정지(빨강, `.primary-btn.danger.fleet-emergency-btn`)**
- **5종 통계 chip 행** (`.panel-stat-row`): 전체/정상/오류/고장/오프라인 (현재 `visibleRobots` 기준 카운트). 각 chip은 `.stat-chip.stat-{kind}` + `.stat-dot` + `<small>` 라벨 + `<strong>` 카운트
- **로봇 카드 그리드** (`.robot-card-grid`): 카드 클릭 시 선택 토글 (`aria-pressed`), 카드 내부에 단일 ■ 정지 버튼. 카드 정보: 이름, 모델, connectionMode, operationStatus 배지, gripperName
- 우 패널: 알림 미확인·전체 표시 chip 2종 + 알림 리스트 (최근 10건) + "전체 알림 →" 링크 (`/alerts` 로 이동)

API/상태:
- 기존 `getDashboard()`, `getRobots()` 사용. dashboard summary 응답이 부족하면 `getRobots()` 결과로 통계 chip을 클라이언트 계산
- 전체정지 → `batchStopRobots(selectedRobotIds, reason, idempotencyKey())` 호출 + `ActionDialog`로 confirm (`confirmText="STOP_SELECTED_ROBOTS"` — `robot.ts` 기존 시그니처와 동일)
- 단일 ■ 정지 → `stopRobot(robotId, reason, idempotencyKey())`
- WebSocket robot.status.updated 구독은 기존 `createStompClient` 로직 그대로

#### Phase 3 — WS-003 실시간 제어 (`OperationsPages.tsx::RobotControlPage`)

와이어프레임 참조: `index.html` 라인 ~236-369 (`section#control`)

필수 요소:
- **좌·우 2컬럼** (`.control-grid`)
- 좌 패널 (`.preview-panel`): 3D 뷰어(기존 URDF) **유지** + 상단 head 액션:
  - 🎙 음성 버튼 (`#voiceBtn`) — 기존 stub 유지, UI만 와이어프레임 모양
  - 🛠 점검 모드 토글 (`.maintenance-toggle-btn`) — `setMaintenance(...)` 호출
  - **Speed pill** (`.status-speed-pill.top-speed-pill`): − / 표시(100%) / + 버튼 + 직접 입력 input (1~100 정수, ±5% step). 누른 값은 컴포넌트 state로 보관, 명령 발행 시 payload 일부로 전달
  - 실/시뮬 배지 (`#focusModeBadge`) — `connectionMode==='SIMULATED' ? '시뮬' : '실 로봇'`
- 우 패널 (`.control-panel-tabbed`): **3개 탭** (`.control-tabs`, `.control-tab`, `.control-tab-pane`)
  - **TAB 1 TCP**: 좌표계 select(BASE/TOOL) + 6축 jog stack (X/Y/Z/RX/RY/RZ — 위치 ±10mm, 회전 ±5°). 각 row는 `[ − ] (axis-circle: value, label) [ + ]`. 누르면 `sendRobotCommand(robotId, ...)` 호출 — 명령 타입은 `commandType: 'MOVE_TCP'` payload `{ axis, delta, frame }`로 보내고, 백엔드 검증은 기존 RobotCommandRequest 스키마에 맞춰 보냄 (현재 백엔드가 받는 JSON이 자유 형식이라 안전).
  - **TAB 2 조인트**: J1~J6 ±5° 6행 jog. payload `commandType: 'MOVE_JOINT', payload: { joint, deltaDeg }`.
  - **TAB 3 빠른 실행**: 프리셋 카드 그리드 (`.quick-action-grid`). 시드로 HOME / OPEN / CLOSE / PICK_DEMO / PLACE_DEMO 정도 5~6개. "✎ 프리셋 변경" 토글로 카드 자체가 편집 모드(이름·payload 텍스트 input)로 전환 — state만 변경, 저장 API 없음. 그대로 클릭 시 `sendRobotCommand(robotId, '<프리셋 commandType>', idempotencyKey())`.

신규 컴포넌트 (작은 단위로 분리):
- `components/operations/AxisJogStack.tsx` — TCP/Joint 공용 jog stack 컴포넌트
- `components/operations/QuickActionGrid.tsx` — 편집 가능한 프리셋 카드 그리드
- `components/operations/SpeedPill.tsx` — 상단 Speed pill 위젯

#### Phase 4 — WS-004 작업 저장/편집 (`OperationsPages.tsx::JobsPage`)

와이어프레임 참조: `index.html` 라인 ~371-445 (`section#job-edit`)

필수 요소:
- **3컬럼 그리드** (`.job-edit-grid`)
- 좌 (`.job-list-panel`): 작업 목록 + 그룹 필터·로봇 필터 select + 작업 카운트 + ➕ 새 작업
- 중 (`.job-edit-left-col`): 두 패널 세로 스택
  - 작업 정보 패널: 작업명·설명·저장/수정/삭제 + 🛠 점검 모드 토글 (`#jobEditMaintenanceBtn`) + 검증 에러 영역
  - 선택 단계 좌표 패널: `.coord-grid` 6칸 (X/Y/Z/RX/RY/RZ) + `.joint-grid.edit` (J1~J6) + 그리퍼 동작 select (NONE/OPEN/CLOSE/HOLD) + "선택 단계 저장" 버튼
- 우 (`.job-steps-panel`): 작업 단계 세로 리스트 + ➕ 단계 추가 — 클릭 시 **Step Command Palette modal** 오픈
- **Step Command Palette modal** (`.step-command-modal`): 와이어프레임의 `#stepCommandPalette` 마크업 그대로. 카드 그리드로 추가 가능한 단계 종류(MOVE_TCP / MOVE_JOINT / PICK / PLACE / GRIPPER_OPEN / GRIPPER_CLOSE / WAIT / HOME 등) 보여주고 선택 시 새 step 추가

API/상태:
- 기존 `getJobs / saveJob / updateJob / validateJob` 그대로 사용. 단계 편집은 클라이언트 state에서 처리하고 저장 시 전체 recipe payload로 전송.
- 그룹·로봇 필터는 클라이언트 사이드 필터만 (시드 데이터 활용).

신규 컴포넌트:
- `components/operations/StepCoordEditor.tsx`
- `components/operations/StepCommandPalette.tsx`

#### Phase 5 — WS-005 작업 실행 (`OperationsPages.tsx::JobsRunPage`)

와이어프레임 참조: `index.html` 라인 ~447-518 (`section#job-run`)

필수 요소:
- **3컬럼 그리드** (`.job-run-grid`)
- 각 패널은 `.job-run-step` + `<span className="step-num">STEP 1/2/3</span>` 라벨
- **STEP 1 작업 선택**: 작업 목록 (`.job-list#jobRunList`). 선택 표시.
- **STEP 2 로봇 선택**: 그룹 select → 로봇 select 2단. 선택 로봇 메타(`.run-robot-meta`) 표시 (모델·상태). 하단 `.run-step2-actions` 행에 🛠 점검 모드 + ➕ 작업 추가 (JobsPage로 라우팅)
- **STEP 3 실행 모드**:
  - 토글 (`.run-mode-toggle`): "N회 실행" / "∞ 반복 실행" 2-탭
  - N회 모드일 때만 반복 횟수 input 노출
  - 모드별 설명 (`#runModeNote`) 자동 갱신
  - 액션 row (`.run-step3-actions`): ▶ 실행 + ■ 중단 + **Speed pill** (Phase 3 컴포넌트 재사용)
  - 에러 영역 (`.auth-error#runError`)
  - 진행 블록 (`.run-progress-block`): eyebrow + 상태 타이틀 (대기/실행 중/완료/실패) + progress bar (`.progress-track`) + 다중로봇 fleet 진행 상황 (`.run-fleet-status`, 카드 그리드로 각 로봇 step 진행률)

API/상태:
- 기존 `runJob`, `batchRunJobs` 호출. ActionDialog로 confirm 후 호출.
- 실행 모드 "반복"이면 repeatCount=-1 또는 별도 모드 플래그 (백엔드 DTO에 없으면 일단 N=999 같은 임시값 + 별도 TODO)
- WebSocket `/topic/executions/{executionId}` 구독으로 progress·fleet status 갱신 (기존 createStompClient 패턴).

#### Phase 6 — WS-006 작업 이력 (`OperationsPages.tsx::ExecutionsPage`)

와이어프레임 참조: `index.html` 라인 ~520-571 (`section#history`)

필수 요소:
- 상단 필터 패널 (`.filter-row`): 시작일·종료일·그룹·로봇·상태·작업명 검색·기간 초기화 버튼 7개
- 본문 2컬럼 (`.history-grid`):
  - 좌 (`.history-list-panel`): 테이블 `.history-table` (시작·로봇·작업·상태·소요)
  - 우 (`.history-detail-panel`): 선택된 실행의 step-detail `<ol className="step-detail">` (각 단계 시작·종료·status·메시지)
- 필터는 클라이언트 사이드 (기존 `getExecutions()` 응답을 받아 필터링)

#### Phase 7 — WS-007 알림 (`AlertsPage.tsx`)

와이어프레임 참조: `index.html` 라인 ~573-608 (`section#alerts`) + alert popup 마크업 (`#alertPopupStack`, `#alertPopupCenter`)

필수 요소:
- 2컬럼 (`.alerts-grid`)
- 좌 (`.alerts-list-panel`): h2 "알림 N건" + 3종 필터 (`.alerts-filter-row`: 심각도 / 유형 / 확인 여부) + 알림 리스트
- 우 (`.alerts-detail-panel`): 선택된 알림 상세 + 확인 처리 버튼
- **popup stack 두 종**: AppShell 또는 페이지 컴포넌트 최상단에 portal로 마운트
  - 우측 하단 일반 popup (`.alert-popup-stack`)
  - 화면 중앙 robot popup (`.alert-popup-stack.center`)
  - WS-003 `alert.created` 이벤트 수신 시 robotId 유무로 분기. 3초 후 자동 dismiss.

API: 기존 `getAlerts`, `acknowledgeAlert`, `sendAnnouncement` 그대로. 공지 발송 모달은 현재 구현 유지하되 폼 라벨·중요도 옵션만 와이어프레임에 맞게 정리.

#### Phase 8 — WS-019 Tool & I/O (`AdminPages.tsx::ToolIoPage`)

와이어프레임 참조: `index.html` 라인 ~829-889 (`section#tool-io`)

필수 요소:
- 3컬럼 그리드 (`.tool-io-grid`):
  - 좌 (`.tool-list-panel`): Tool 목록 + ➕ Tool 등록 (기존 `createGripper` 사용. **단, 호출 페이로드가 백엔드 DTO와 안 맞아 400 에러 — 본 핸드오프 범위 밖. 호출은 시도하되 catch로 시드만 갱신**)
  - 우 (`.tool-config-panel`): 선택된 Tool의 Configuration 폼
    - `.coord-grid` 6칸 TCP X/Y/Z/RX/RY/RZ
    - Payload (kg) input
    - `.coord-grid` 3칸 CoG X/Y/Z
    - "기본 설정으로" 체크박스
    - "설정 저장" 버튼 (현재는 API 없음 — TODO 주석으로 막아두고 시드만 갱신)
  - 하단 (`.io-panel`): I/O 매핑 테이블 (`.io-table`) — 로봇 신호 / 방향 / 외부 장비 / 외부 신호 / 작업 컬럼. ➕ 매핑 추가 버튼 (모달 또는 인라인 폼)

**참고**: Robot 모델·Gripper 모델 등록 UI는 Tool & I/O 화면이 아니라 별도 admin 화면으로 분리하거나 현재처럼 같이 두되, **현재의 하드코딩 더미 페이로드 호출은 제거**하고 TODO로 남길 것 (백엔드 DTO 필드가 너무 많아 본 화면 범위 밖).

#### Phase 9 — WS-016 사업장 관리 (`AdminPages.tsx::SiteManagementPage`)

와이어프레임 참조: `index.html` 라인 ~750-827 (`section#site-mgmt`)

**결정 필요**: 와이어프레임은 한 화면 grid 4패널(overview + groups + members + 매니저 직접 추가), 현재 구현은 탭 5개(overview/members/groups/transfer/meta). 본 핸드오프에선 **와이어프레임의 grid 레이아웃으로 통일**하되, `transfer`(admin 위임)와 `meta`(사이트 메타 수정) 두 액션은 별도 ActionDialog로 빼서 상단 액션 버튼으로 노출. 

필수 요소:
- `.site-mgmt-grid` 4패널
- `.site-overview-panel`: 사업장 정보 status-list (사업장명·siteCode·상태·주소·활성 멤버·그룹)
- `.site-groups-panel`: 그룹 추가 인라인 폼(`.group-add-form`: 이름 + 설명 input + ➕) + 그룹 목록
- `.site-members-panel`: 멤버 테이블 (사용자·역할·그룹·상태·승인자·작업) + 상태 필터
- `.site-add-member-panel`: 매니저 직접 추가 폼 — 사용자 ID·그룹 select·➕ 매니저 추가. operator는 회원가입/초대 플로우로만 추가된다는 안내 텍스트 포함
- 상단 role-banner (`접근 권한: admin`)
- ActionDialog 2종: 관리자 권한 위임(`TRANSFER_ADMIN` 확인 문구), 멤버 제거(`DELETE_MEMBER`)

API: 기존 그대로.

#### Phase 10 — WS-013 데스크톱 장치 (`AdminPages.tsx::ClientDevicesPage`)

와이어프레임 참조: `index.html` 라인 ~647-662 (`section#devices`)

필수 요소:
- role-banner
- 테이블 컬럼: 사용자·장치명·OS·앱/에이전트·STT·마지막 heartbeat·상태·작업 (현재 누락된 사용자/STT/heartbeat 컬럼 추가)
- 첫 승인 부트스트랩 안내: APPROVED 디바이스가 0대인 상태에서 PENDING 첫 승인 시도 시 안내 텍스트 (memory의 AuthSessionGuard 부트스트랩 규칙 — 작업 보조)

#### Phase 11 — WS-014 MFA (`AccountPages.tsx::MfaPage`)

와이어프레임 참조: `index.html` 라인 ~664-703 (`section#mfa`)

필수 요소:
- 3패널 grid (`.mfa-grid`): MFA 상태 / TOTP 등록 / 인증 수단 관리
- 좌: 상태 status-list (마지막 사용·등록 수단·복구 코드 잔여)
- 중: QR placeholder + secret + 6자리 코드 input + 검증 등록 버튼
- 우: 등록된 수단 리스트 + 제거 + 복구 코드 재발급

#### Phase 12 — WS-009 세션 관리 (`AccountPages.tsx::SessionsPage`)

와이어프레임 참조: `index.html` 라인 ~705-748 (`section#sessions`)

필수 요소:
- 상단 필터 패널 (사용자 검색·활성 여부)
- 2컬럼 `.sessions-grid`: 좌 테이블, 우 상세
- 강제 만료 버튼 + 만료 사유 input + `REVOKE_SESSION` 확인 문구 (`ActionDialog`)

#### Phase 13 — WS-012 회원정보 (`AccountPages.tsx::ProfilePage`)

와이어프레임 참조: `index.html` 라인 ~612-645 (`section#profile`)

필수 요소:
- 2컬럼 `.profile-grid`: 좌 회원정보 폼 + 우 내 사이트 역할 리스트
- 폼: 로그인 ID·이메일·권한 (read-only) + 이름·기본 주소·상세 주소 (편집) + 저장·주소 비우기
- 주소 필드는 백엔드 DTO에 없으면 일단 클라이언트 state만 (`updateMe`는 name만 보냄). TODO 주석.

#### Phase 14 — WS-001 로그인 / WS-011 비밀번호 찾기 / WS-022 권한 부여 대기 (`AuthPages.tsx`)

와이어프레임 참조: `index.html` 라인 ~12-97 (`.auth-shell` 영역)

필수 요소:
- 공통: `.brand-mark "PX"` + `<h1>Omni-Kit</h1>` + `<p className="auth-sub">로컬 STT 기반 협동로봇 제어 플랫폼</p>`
- WS-001 로그인: 아이디·비밀번호 + 비밀번호 찾기 링크 + "PC·태블릿은 admin/manager 전용. 작업자(operator)는 모바일 앱에서만" 안내 텍스트
- WS-011 비밀번호 찾기: 이메일 input + 재설정 메일 발송 + cooldown 표시 + 새 비밀번호/확인 + 변경
- WS-022 권한 부여 대기: 4단계 진행 상태 `<ol className="approval-steps">` (회원가입·장치 등록·관리자 승인 대기·사이트 진입) + 내 장치 정보 카드 + 상태 새로고침/로그아웃

---

## 검증 / 산출물

각 페이즈 완료 후:
1. `cd web/frontend && npm run build` → TypeScript 에러 0 + Vite 빌드 성공
2. `npm run dev` → 시드 데이터(`shouldUseLocalSeedData()=true`) 상태에서 각 라우트가 와이어프레임과 시각적으로 일치
3. 브라우저에서 와이어프레임 (`web/docs/spec/와이어프레임/index.html`)을 직접 열고 React 페이지와 옆에 띄워 1:1 비교 — 패널 위계·텍스트 라벨·핵심 인터랙션 동등 여부 확인

산출물 PR에 다음 포함:
- 변경 파일 목록 + 각 페이지별 핵심 diff 요약
- Phase별 체크리스트 (체크 표시)
- 와이어프레임 대비 누락된 인터랙션이 있다면 TODO 주석으로 명시 + PR 본문에 후속 핸드오프 후보 리스트

---

## 범위 밖 (별도 후속 핸드오프로 분리)

- **모바일 화면 정합** — `web/docs/spec/모바일_와이어프레임/` 기준 `MobilePage.tsx` 재작업
- **태블릿 화면 정합** — `web/docs/spec/태블릿_와이어프레임/`
- **백엔드 DTO 정합** — `AdminPages.createGripper/createRobotModel/createGripperModel` 페이로드가 백엔드 NotNull 필수 필드를 안 채워서 400 나는 이슈 (codex_handoff_10 별도 보고)
- **MQTT 어댑터 도입** — codex_handoff (예정) 11 또는 12로 분리
- **MQTT 운영 하드닝** — TLS·password_file·ACL 토픽 정합
- **JwtAuthFilter RuntimeException 500 → 401 정합** — 별도 백엔드 패치

---

## 작업 시작 전 체크리스트

작업 들어가기 전에 다음을 명시적으로 확인:
- [ ] 와이어프레임 3개 파일 (`index.html`, `styles.css`, `app.js`) 통독 완료
- [ ] 기존 React 페이지 6개 파일 통독 완료
- [ ] 기존 UI 프리미티브 (Button/FormField/StatusPill/MetricCard/ActionDialog) 시그니처 확인
- [ ] `pageData.ts`의 seed 데이터·`shouldUseLocalSeedData` 동작 이해
- [ ] `createStompClient` WebSocket 패턴 이해
- [ ] 상단 "절대 건드리지 말 것" 항목 재확인
