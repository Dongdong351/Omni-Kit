# OMNI-KIT 와이어프레임 DOM 정밀 정합 패치

## 목적
`codex_handoff_11_wireframe_alignment.md`로 골격은 잡혔지만, 여전히 **요소의 위치·종류·순서·라벨·클래스명이 와이어프레임과 미세하게 어긋난다**. 본 핸드오프는 "기능 추가"가 아니라 **"DOM diff 줄이기"** 작업이다. 각 화면을 와이어프레임 index.html의 마크업과 1:1로 맞추는 것이 목표.

핸드오프 11이 *what to build*였다면, 본 핸드오프 12는 ***what to delete, rename, reorder***다.

---

## 작업 방식 — DOM Diff 프로토콜

각 화면에 대해 다음 6단계를 순서대로 수행:

### 1. 와이어프레임 DOM 트리 추출
`web/docs/spec/와이어프레임/index.html`에서 해당 `<section id="...">` 블록을 그대로 들고 와서 종이/메모에 옮긴다. **모든** `<article>`, `<div>`, `<button>`, `<input>`, `<select>`, `<label>`, `<span>`, `<small>`, `<strong>`, `<h2>`, `<p>`까지 빠짐없이.

### 2. 현재 React 페이지 DOM 트리 추출
대응되는 페이지 컴포넌트의 JSX를 같은 깊이로 옮긴다.

### 3. 두 트리 좌우로 놓고 diff 표 작성
3컬럼 표:
| 와이어프레임 요소 | 현재 React | 액션 |
|---|---|---|
| `<button class="ghost-btn small" id="fleetSelectAllBtn">전체 선택</button>` | (없음) | **ADD** |
| (없음) | `<Button onClick={navigate('/robots/control')}>제어 화면</Button>` | **REMOVE** |
| `<span class="eyebrow">전체 로봇 · 전체 사이트</span>` | `<p class="eyebrow">WS-002 · Fleet</p>` | **RENAME** (text + tag) |

### 4. 액션 분류
- **ADD**: 와이어프레임에 있는데 React에 없는 요소 → 추가
- **REMOVE**: React에만 있는 요소 → **삭제** (와이어프레임에 없으면 우리도 두지 않는다)
- **RENAME**: 텍스트·className·태그가 다른 요소 → 와이어프레임 기준으로 통일
- **REORDER**: 같은 부모 아래에서 형제 순서가 다른 경우 → 와이어프레임 순서로
- **REPLACE**: 위젯 종류 자체가 다른 경우 (예: 리스트 vs 테이블) → 와이어프레임의 종류로 교체

### 5. 패치 적용
diff 표를 따라 JSX를 수정. UI 프리미티브로 못 만드는 게 있으면 wireframe `<button class="ghost-btn small">` 같은 raw element를 직접 써도 무방. 디자인 일관성보다 와이어프레임 일치가 우선.

### 6. 브라우저 비교 검증
- 와이어프레임: 새 탭에서 `web/docs/spec/와이어프레임/index.html` 직접 열기 (또는 `python -m http.server` 등). 화면 전환은 사이드바 nav-item 클릭으로.
- React: `npm run dev` → `http://localhost:5173`
- **두 탭을 나란히 놓고** 화면별로 1) 패널 개수·위치 2) 버튼 라벨·아이콘·색상 3) 입력 필드 라벨·placeholder 4) 통계 chip 종류·라벨·순서가 동일한지 확인.

---

## 핵심 규칙 (5종)

1. **"있는 그대로 옮긴다"**. 와이어프레임에 없으면 우리도 없다. 와이어프레임에 있으면 우리도 있다. UX 개선·재구성·"더 나은 배치" 시도 금지.
2. **eyebrow 텍스트는 와이어프레임 그대로**. "WS-002 · Fleet" 같은 임의 라벨 → "전체 로봇 · 전체 사이트". 와이어프레임이 `<span class="eyebrow">` 안에 또 다른 `<span>`을 중첩하는 패턴(`전체 로봇 · <span id="fleetScopeLabel">전체 사이트</span>`)을 그대로 옮길 것.
3. **className은 와이어프레임 클래스 그대로 + 추가 변형 금지**. `button-row`를 임의로 `panel-head-actions`로 바꾸지 말 것. `panel-head` vs `panel-header` 같은 미세 차이도 정합. wireframe.css에 정의 없는 클래스를 새로 만들지 말 것.
4. **role-banner는 와이어프레임에 있는 페이지에서만 노출**. 와이어프레임의 `<div class="role-banner">접근 권한: <strong>admin</strong></div>`이 명시된 화면 (admin 전용 6종: devices, mfa, sessions, site-mgmt, tool-io)에만 둔다. 대시보드·실시간 제어·작업 편집·작업 실행·이력·알림·회원정보에는 role-banner를 두지 말 것.
5. **버튼 텍스트는 와이어프레임 한국어 그대로**. "전체정지"는 "전체 정지"가 아니라 "전체정지", "Free Drive ON"이 아니라 와이어프레임 표기 그대로.

---

## 화면별 DOM 트리 (정합 기준)

각 화면의 `<section>` 직속 자식부터 2~3 depth까지 와이어프레임 원본을 발췌. **이 트리가 정답**. 본 핸드오프 작업 중 React 페이지가 이 트리와 같아야 한다.

### A. WS-002 메인 대시보드 (`OperationsPages.tsx::DashboardPage`)

와이어프레임 출처: `index.html` 라인 171-234

```
section#dashboard
└─ div.dashboard-grid                                            (← 7:3 그리드)
   ├─ article.panel.fleet-panel
   │  ├─ div.panel-head
   │  │  ├─ div
   │  │  │  ├─ span.eyebrow                                       "전체 로봇 · " + <span#fleetScopeLabel>"전체 사이트"</span>
   │  │  │  └─ h2                                                  "로봇 상태 카드 — 카드 클릭으로 선택, 우측 ■로 단일 정지"
   │  │  └─ div.button-row                                        (← panel-head-actions 아님)
   │  │     ├─ button.ghost-btn.small#fleetSelectAllBtn           "전체 선택"
   │  │     ├─ button.ghost-btn.small#fleetClearBtn               "선택 해제"
   │  │     ├─ button.ghost-btn.small.power-btn#powerBtn (disabled)
   │  │     │   ├─ span.power-icon                                 "⏻"
   │  │     │   └─ span.power-label#powerBtnLabel                  "연결"
   │  │     └─ button.primary-btn.danger.fleet-emergency-btn#emergencyBtn   "■ 전체정지"
   │  ├─ div.panel-stat-row#fleetStatRow                          (← 5종 stat chip, 순서 고정)
   │  │  ├─ span.stat-chip.stat-total      [<small>전체</small><strong>0</strong><small>대</small>]
   │  │  ├─ span.stat-chip.stat-normal     [dot][<small>정상</small><strong>0</strong>]
   │  │  ├─ span.stat-chip.stat-error      [dot][<small>오류</small><strong>0</strong>]
   │  │  ├─ span.stat-chip.stat-broken     [dot][<small>고장</small><strong>0</strong>]
   │  │  └─ span.stat-chip.stat-offline    [dot][<small>오프라인</small><strong>0</strong>]
   │  ├─ div.robot-card-grid#robotCardGrid
   │  └─ small.panel-note#fleetEmptyHint                          "접근 가능한 로봇이 없습니다."
   └─ article.panel.dashboard-log-panel    data-role="manager admin"
      ├─ div.panel-head
      │  ├─ div
      │  │  ├─ span.eyebrow                                       "알림 · " + <span#dashLogScope>"전체"</span>
      │  │  └─ h2                                                  "알림 확인"
      │  └─ button.chip                                           "전체 알림 →"
      ├─ div.panel-stat-row
      │  ├─ span.stat-chip.stat-unread    [dot][<small>안 읽은 알림</small><strong>0</strong>]
      │  └─ span.stat-chip.stat-total     [<small>전체 표시</small><strong>0</strong>]
      └─ div.data-list#dashboardLogList
```

**현재 React 페이지에서 흔히 어긋난 점 (반드시 확인할 것)**:
- ❌ 상단 `<div class="role-banner">...PC 워크스테이션...</div>` 같은 게 있다면 **삭제**
- ❌ `eyebrow`에 "WS-002 · Fleet" → "전체 로봇 · 전체 사이트"로 교체
- ❌ "제어 화면" 같은 navigate 버튼이 있다면 **삭제**
- ❌ panel-head-actions → **button-row**로 className 교체
- ❌ stat chip: "작업중" / "미확인 알림" 같은 임의 chip 제거 → **5종 고정**: 전체·정상·오류·고장·오프라인
- ❌ 미확인 알림 chip은 좌측 fleet panel이 아니라 **우측 알림 패널의 stat-row**에 위치
- ❌ "전체 선택", "선택 해제", "⏻ 연결" 버튼 추가
- ❌ "전체 알림 →" chip 링크 추가

---

### B. WS-003 실시간 제어 (`OperationsPages.tsx::RobotControlPage`)

와이어프레임 출처: `index.html` 라인 237-369

```
section#control
└─ div.control-grid                                              (← 좌 3D + 우 탭 패널)
   ├─ article.panel.preview-panel
   │  ├─ div.panel-head
   │  │  ├─ div
   │  │  │  ├─ span.eyebrow                                       "3D 뷰어"
   │  │  │  └─ h2#focusRobotTitle                                  "로봇 워크셀"
   │  │  └─ div.panel-head-actions
   │  │     ├─ button.ghost-btn.small.voice-btn#voiceBtn          "🎙 음성"
   │  │     ├─ button.ghost-btn.small.maintenance-toggle-btn#controlMaintenanceBtn   "🛠 점검 모드 전환"
   │  │     ├─ span.status-speed-pill.top-speed-pill              (Speed pill ±5%)
   │  │     │  ├─ button.status-speed-btn#controlSpeedDown        "−"
   │  │     │  ├─ button.status-speed-meta#controlSpeedDisplay    [<small>Speed</small><strong>100 %</strong>]
   │  │     │  ├─ input.status-speed-input#controlSpeedInput (hidden, type=number, 1~100)
   │  │     │  └─ button.status-speed-btn#controlSpeedUp          "+"
   │  │     └─ span.status-pill#focusModeBadge                     "실 로봇" or "시뮬"
   │  └─ div.robot-stage                                          (← 와이어프레임은 CSS 박스. React는 URDF Canvas 유지)
   │     └─ <Canvas> ... </Canvas>                                (예외 허용 — 3D 부분만 React Three로 대체)
   └─ article.panel.control-panel-tabbed
      ├─ div.control-tabs role="tablist"
      │  ├─ button.control-tab.active data-control-tab="tcp"     "TCP"
      │  ├─ button.control-tab        data-control-tab="joint"   "조인트"
      │  └─ button.control-tab        data-control-tab="quick"   "빠른 실행"
      ├─ div.control-tab-pane.active data-tab-pane="tcp"
      │  ├─ div.tcp-tab-head
      │  │  ├─ label.tcp-frame-select
      │  │  │  ├─ span.frame-eyebrow                              "좌표계"
      │  │  │  └─ select#tcpFrameSelect                           [BASE / TOOL]
      │  │  └─ p.panel-note                                       "위치 ±10mm · 회전 ±5°"
      │  └─ div.axis-control-stack                                 (X/Y/Z 행 × 3, divider, RX/RY/RZ 행 × 3)
      │     ├─ div.axis-row (×3 for X/Y/Z)
      │     │  ├─ button.axis-btn data-axis-jog="X-"              "−"
      │     │  ├─ div.axis-circle [<div.axis-circle-value>0</div><div.axis-circle-label>X</div>]
      │     │  └─ button.axis-btn data-axis-jog="X+"              "+"
      │     ├─ div.axis-divider
      │     └─ div.axis-row (×3 for RX/RY/RZ)
      ├─ div.control-tab-pane data-tab-pane="joint"
      │  ├─ p.panel-note                                          "조인트별 ±5° 단위 미세 조정"
      │  └─ div.axis-control-stack#jointControlGrid              (J1~J6 6행)
      └─ div.control-tab-pane data-tab-pane="quick"
         ├─ div.preset-section-head
         │  ├─ p.panel-note                                       "자주 쓰는 명령을 한 번에 실행"
         │  └─ button.ghost-btn.small#quickActionEditToggleBtn   "✎ 프리셋 변경"
         └─ div.quick-action-grid#quickActionGrid
```

**흔히 어긋난 점**:
- ❌ 우측 패널이 탭 구조가 아니라 grid-3 (HOME/MAINTENANCE/GRIPPER) 형태라면 → **전체 재구성**
- ❌ Speed pill·점검 모드 토글·음성 버튼이 panel head 안이 아닌 다른 곳에 있으면 → 위치 정합
- ❌ 좌표계 select가 빠졌으면 추가
- ❌ TAB 3에 카드가 하드코딩이면 → state 기반 + 편집 토글
- ❌ MAINTENANCE 진입/종료 + GRIPPER 부착/탈착은 와이어프레임에 **없음** → 다른 화면(Tool & I/O 또는 작업 편집)으로 이동 또는 제거

---

### C. WS-004 작업 저장/편집 (`OperationsPages.tsx::JobsPage`)

와이어프레임 출처: `index.html` 라인 372-445

```
section#job-edit
└─ div.job-edit-grid                                             (← 3컬럼)
   ├─ article.panel.job-list-panel                              (← 좌)
   │  ├─ div.panel-head
   │  │  ├─ div
   │  │  │  ├─ span.eyebrow#jobListEyebrow                       "내 작업 목록"
   │  │  │  └─ h2#jobListTitle                                    "저장된 작업"
   │  │  └─ div.job-list-tools
   │  │     ├─ label.job-filter [span "그룹" + select#jobGroupFilter]
   │  │     ├─ label.job-filter [span "로봇" + select#jobRobotFilter]
   │  │     └─ div.count-row
   │  │        ├─ span.job-list-count#jobListCount               "0건"
   │  │        └─ button.ghost-btn.small#newJobBtn               "+ 새 작업"
   │  └─ div.job-edit-list#jobEditList
   ├─ div.job-edit-left-col                                       (← 중. 두 패널 수직 스택)
   │  ├─ article.panel
   │  │  ├─ span.eyebrow                                          "작업 정보"
   │  │  ├─ h2                                                    "작업 저장 / 편집"
   │  │  ├─ label                                                 "작업명 *" + input#jobName
   │  │  ├─ label                                                 "설명" + textarea#jobDesc rows=2
   │  │  ├─ div.job-action-row
   │  │  │  ├─ button.primary-btn#jobSaveBtn                      "저장"
   │  │  │  ├─ button.ghost-btn#jobUpdateBtn                      "수정"
   │  │  │  └─ button.ghost-btn.danger#jobDeleteBtn               "삭제"
   │  │  ├─ button.ghost-btn.small.maintenance-toggle-btn#jobEditMaintenanceBtn  "🛠 점검 모드 전환"
   │  │  └─ div.auth-error#jobValidationError (hidden)
   │  └─ article.panel
   │     ├─ span.eyebrow                                          "선택 단계 좌표"
   │     ├─ h2#selectedStepTitle                                  "단계 1 — PICK"
   │     ├─ div.coord-grid                                        (X/Y/Z/RX/RY/RZ 6칸)
   │     │  └─ label × 6 [text + input.type=number data-coord]
   │     ├─ p.panel-note                                          "좌표 또는 6축 각도 한쪽만 입력 → 서버가 IK/FK로..."
   │     ├─ div.joint-grid.edit#jobJointGrid                     (J1~J6)
   │     ├─ label                                                 "그리퍼 동작" + select data-coord="gripAction" [NONE/OPEN/CLOSE/HOLD]
   │     └─ button.primary-btn.small.step-save-btn#saveStepBtn   "선택 단계 저장"
   └─ article.panel.job-steps-panel                               (← 우, 세로 길게)
      ├─ span.eyebrow                                             "작업 단계 (Pick / Move / Place / Home)"
      ├─ h2                                                       "좌표 + 6축 각도"
      ├─ div.step-list#jobStepList
      └─ button.ghost-btn.small#addStepBtn                       "+ 단계 추가"

(외부) div.step-command-modal#stepCommandPalette (hidden)
   └─ div.step-command-dialog
      ├─ div.step-command-head [eyebrow "Commands" + h3 "추가할 단계 선택" + close ×]
      └─ div.step-command-grid#stepCommandGrid
```

**흔히 어긋난 점**:
- ❌ 2컬럼 (목록·정보) → **3컬럼** (`.job-edit-grid`)
- ❌ "선택 단계 좌표" 패널 자체가 없으면 추가
- ❌ "그리퍼 동작" select 누락
- ❌ Step Command Palette 모달이 페이지에 마운트되어 있어야 함
- ❌ 작업 정보 패널의 버튼이 "저장만" 또는 "저장+수정"이면 → 저장·수정·삭제 3종으로

---

### D. WS-005 작업 실행 (`OperationsPages.tsx::JobsRunPage`)

와이어프레임 출처: `index.html` 라인 448-518

```
section#job-run
└─ div.job-run-grid                                              (← 3컬럼)
   ├─ article.panel.job-run-step                                 (STEP 1)
   │  ├─ span.step-num                                            "STEP 1"
   │  ├─ h2                                                       "작업 선택"
   │  ├─ p.panel-note#runJobListNote                              "사업장에 등록된 전체 작업입니다. 실행할 작업을 선택하세요."
   │  └─ div.job-list#jobRunList
   ├─ article.panel.job-run-step                                 (STEP 2)
   │  ├─ span.step-num                                            "STEP 2"
   │  ├─ h2                                                       "로봇 선택"
   │  ├─ p.panel-note                                             "실행할 로봇을 직접 선택하세요. 기본 선택 없음 — 그룹 → 로봇 순으로 지정."
   │  ├─ label.run-robot-label [eyebrow.small "그룹" + select#runGroupSelect]
   │  ├─ label.run-robot-label [eyebrow.small "로봇" + select#runRobotSelect]
   │  ├─ div.run-robot-meta#runRobotMeta
   │  └─ div.run-step2-actions
   │     ├─ button.ghost-btn.small.maintenance-toggle-btn#runMaintenanceBtn   "🛠 점검 모드 전환"
   │     └─ button.ghost-btn.small.run-add-job-btn#runAddJobBtn             "+ 작업 추가"
   └─ article.panel.job-run-step                                 (STEP 3)
      ├─ span.step-num                                            "STEP 3"
      ├─ h2#runJobTitle                                           "실행 모드"
      ├─ div.run-mode-toggle role="tablist"
      │  ├─ button.run-mode-btn.active data-run-mode="count"     "N회 실행"
      │  └─ button.run-mode-btn        data-run-mode="loop"      "∞ 반복 실행"
      ├─ label.run-count-label#runCountLabel                     "반복 횟수" + input#repeatInput type=number value=3 min=1
      ├─ p.panel-note#runModeNote                                 "지정한 횟수만큼 실행 후 자동 종료"
      ├─ div.button-row.run-step3-actions
      │  ├─ button.primary-btn#runBtn                            "▶ 실행"
      │  ├─ button.ghost-btn#stopBtn                             "■ 중단"
      │  └─ span.status-speed-pill.top-speed-pill                (Speed pill)
      ├─ div.auth-error#runError (hidden)
      └─ div.run-progress-block
         ├─ span.eyebrow.small                                   "진행"
         ├─ h3.run-state-title#runState                          "대기"
         ├─ div.progress-track [<div#progressBar/>]
         └─ div.run-fleet-status#runFleetStatus
```

**흔히 어긋난 점**:
- ❌ "STEP 1/2/3" 라벨이 빠졌으면 추가
- ❌ batch 체크박스 같은 와이어프레임에 없는 컨트롤 → **삭제**
- ❌ N회/반복 토글 없음 → 추가
- ❌ Speed pill 누락
- ❌ Progress block 누락 (대기 상태에서도 보여야 함, 0% 표시)

---

### E. WS-006 작업 이력 (`OperationsPages.tsx::ExecutionsPage`)

와이어프레임 출처: `index.html` 라인 521-571

```
section#history
├─ article.panel
│  ├─ span.eyebrow                                                "조회 필터"
│  ├─ h2                                                          "작업 이력"
│  └─ div.filter-row
│     ├─ label "시작일" + input#histStart type=date
│     ├─ label "종료일" + input#histEnd type=date
│     ├─ label "그룹" + select#histGroup
│     ├─ label "로봇" + select#histRobot
│     ├─ label "상태" + select#histStatus [전체/SUCCESS/FAILED/STOPPED/RUNNING]
│     ├─ label "작업명 검색" + input#histSearch
│     └─ button.ghost-btn.small#histResetBtn                     "기간 초기화"
└─ div.history-grid                                              (2컬럼)
   ├─ article.panel.history-list-panel
   │  ├─ span.eyebrow                                             "이력 목록"
   │  ├─ h2                                                       "실행 기록"
   │  └─ div.table-scroll
   │     └─ table.history-table
   │        ├─ thead tr [th "시작" "로봇" "작업" "상태" "소요"]
   │        └─ tbody#historyRows
   └─ article.panel.history-detail-panel
      ├─ span.eyebrow                                             "상세 로그"
      ├─ h2#historyDetailTitle                                    "선택된 실행 없음"
      └─ ol.step-detail#historyStepDetail
```

---

### F. WS-007 알림 (`AlertsPage.tsx`)

와이어프레임 출처: `index.html` 라인 574-608

```
section#alerts
└─ div.alerts-grid                                               (2컬럼)
   ├─ article.panel.alerts-list-panel
   │  ├─ span.eyebrow                                             "알림 리스트"
   │  ├─ h2#alertCount                                            "알림 0건"
   │  ├─ div.filter-row.alerts-filter-row
   │  │  ├─ label "심각도" + select#alertSeverity [전체/CRITICAL/ERROR/WARN/INFO]
   │  │  ├─ label "유형" + select#alertType [전체/ERROR/WARNING/MAINTENANCE/ANNOUNCEMENT]
   │  │  └─ label "확인 여부" + select#alertAck [전체/미확인만/확인 완료]
   │  └─ div.alert-list#alertList
   └─ article.panel.alerts-detail-panel
      ├─ span.eyebrow                                             "알림 상세"
      ├─ h2#alertDetailTitle                                      "선택된 알림 없음"
      ├─ div#alertDetailBody [<p.panel-note>왼쪽에서 알림을 선택하세요.</p>]
      └─ button.primary-btn#ackBtn (disabled)                    "확인 처리"

(외부 portal, AppShell 또는 페이지 최상단)
├─ div.alert-popup-stack#alertPopupStack            aria-live="polite"
└─ div.alert-popup-stack.center#alertPopupCenter    aria-live="assertive"
```

**흔히 어긋난 점**:
- ❌ MetricCard 3개 (전체/미확인/WebSocket) → **삭제**. 와이어프레임에 없음.
- ❌ "공지 발송" 버튼은 panel head에 별도로 둘 게 아니라, 와이어프레임에는 사이드바 상단/별개 액션. 우선 알림 리스트 panel head에 두되 와이어프레임 스타일로.

---

### G. WS-012 회원정보 (`AccountPages.tsx::ProfilePage`)

와이어프레임 출처: `index.html` 라인 613-645

```
section#profile
└─ div.profile-grid                                              (2컬럼)
   ├─ article.panel.profile-panel
   │  ├─ span.eyebrow                                             "회원정보"
   │  ├─ h2                                                       "내 정보"
   │  └─ div.profile-scroll
   │     ├─ div.profile-row [<strong>로그인 ID</strong> <small#profileUsername>user01</small>]
   │     ├─ div.profile-row [<strong>이메일</strong> <small#profileEmail>...<span.status-pill>인증 완료</span></small>]
   │     ├─ div.profile-row [<strong>권한</strong> <small#profileRole>operator</small>]
   │     ├─ hr
   │     ├─ label "이름 *" + input#profileName
   │     ├─ label "기본 주소" + input#profileAddress
   │     ├─ label "상세 주소" + input#profileAddressDetail
   │     ├─ div.button-row
   │     │  ├─ button.primary-btn#profileSaveBtn                  "저장"
   │     │  └─ button.ghost-btn#profileClearAddressBtn            "주소 비우기"
   │     └─ p.panel-note                                          "로그인 ID, 이메일, 권한은 이 화면에서 수정하지 않습니다. PATCH /auth/me"
   └─ article.panel.my-sites-panel
      ├─ div.panel-head
      │  ├─ div [eyebrow "site memberships" + h2 "내 사이트 역할"]
      ├─ p.panel-note                                             "1차 MVP는 권한 요청 대신 admin이 멤버를 직접 추가합니다."
      └─ div.data-list#mySiteRoleList
```

---

### H. WS-013 데스크톱 장치 관리 (`AdminPages.tsx::ClientDevicesPage`)

와이어프레임 출처: `index.html` 라인 648-662

```
section#devices data-role="admin"
├─ div.role-banner                                                "접근 권한: <strong>admin</strong>"
└─ article.panel.devices-panel
   ├─ span.eyebrow                                                "등록 장치"
   ├─ h2                                                          "Tauri 데스크톱 앱 fleet"
   └─ div.table-scroll
      └─ table.devices-table
         ├─ thead tr [th "사용자" "장치명" "OS" "앱 / 에이전트" "STT" "마지막 heartbeat" "상태" "작업"]
         └─ tbody#deviceRows
```

---

### I. WS-014 관리자 MFA (`AccountPages.tsx::MfaPage`)

와이어프레임 출처: `index.html` 라인 665-703

```
section#mfa data-role="admin"
├─ div.role-banner                                                "접근 권한: <strong>admin</strong> · 2차 MVP"
└─ div.mfa-grid                                                  (3패널)
   ├─ article.panel
   │  ├─ span.eyebrow                                             "MFA 상태"
   │  ├─ h2#mfaStatusTitle                                        "활성"
   │  └─ div.status-list
   │     ├─ div.status-row [<strong>마지막 사용</strong><small>...</small>]
   │     ├─ div.status-row [<strong>등록 인증 수단</strong><small>TOTP (1)</small>]
   │     └─ div.status-row [<strong>복구 코드</strong><small>10개 중 8개 사용 가능</small>]
   ├─ article.panel
   │  ├─ span.eyebrow                                             "TOTP 등록"
   │  ├─ h2                                                       "새 인증 수단"
   │  ├─ div.qr-placeholder                                       "📱<br><small>QR 코드</small>"
   │  ├─ p.panel-note                                             "Google Authenticator / 1Password 등에서 스캔"
   │  ├─ label "인증 코드 입력 (6자리)" + input#mfaTotpCode placeholder="123456" maxLength=6
   │  └─ button.primary-btn#mfaVerifyBtn                          "검증 + 등록"
   └─ article.panel
      ├─ span.eyebrow                                             "인증 수단 관리"
      ├─ h2                                                       "등록된 수단"
      ├─ div.data-list
      │  └─ div.data-item × n
      ├─ button.ghost-btn#mfaRotateBtn                            "복구 코드 재발급"
      └─ p.panel-note                                             "마지막 MFA 수단 제거는 정책에 따라 제한될 수 있습니다."
```

---

### J. WS-009 세션 관리 (`AccountPages.tsx::SessionsPage`)

와이어프레임 출처: `index.html` 라인 706-748

```
section#sessions data-role="admin"
├─ div.role-banner                                                "접근 권한: <strong>admin</strong>"
├─ article.panel
│  ├─ span.eyebrow                                                "필터"
│  ├─ h2                                                          "세션 검색"
│  └─ div.filter-row
│     ├─ label "사용자" + input#sessionUserFilter placeholder="user01"
│     └─ label "활성 여부" + select#sessionActiveFilter [전체/활성/만료]
└─ div.sessions-grid                                             (2컬럼)
   ├─ article.panel.sessions-list-panel
   │  ├─ span.eyebrow                                             "세션 목록"
   │  ├─ h2                                                       "active sessions"
   │  └─ div.table-scroll
   │     └─ table.sessions-table [th "사용자" "장치" "마지막 사용" "만료" "상태" "작업"]
   └─ article.panel.sessions-detail-panel
      ├─ span.eyebrow                                             "세션 상세"
      ├─ h2#sessionDetailTitle                                    "선택된 세션 없음"
      ├─ div#sessionDetailBody
      ├─ label "만료 사유" + input#revokeReason placeholder="비정상 접근 의심"
      └─ button.primary-btn.danger#revokeBtn (disabled)          "강제 만료"
```

---

### K. WS-016 사업장 관리 (`AdminPages.tsx::SiteManagementPage`)

와이어프레임 출처: `index.html` 라인 751-827

**탭 구조 폐기**. 한 화면 그리드 4패널로:

```
section#site-mgmt data-role="admin"
├─ div.role-banner                                                "접근 권한: <strong>admin</strong>"
└─ div.site-mgmt-grid
   ├─ article.panel.site-overview-panel
   │  ├─ span.eyebrow                                             "site overview"
   │  ├─ h2#siteOverviewTitle                                     "사업장 정보"
   │  └─ div.status-list × 6 [사업장명/siteCode/상태/주소/활성 멤버/그룹]
   ├─ article.panel.site-groups-panel
   │  ├─ div.panel-head [eyebrow "operator groups" + h2 "그룹 관리"]
   │  ├─ p.panel-note                                             "SITE-021~024 + user_group..."
   │  ├─ div.group-add-form
   │  │  ├─ input#newGroupName placeholder="그룹명 (예: 포장 C조)"
   │  │  ├─ input#newGroupDesc placeholder="설명 (선택)"
   │  │  └─ button.primary-btn.small#addGroupBtn                  "+ 그룹 추가"
   │  └─ div.data-list#siteGroupList
   ├─ article.panel.site-members-panel
   │  ├─ div.panel-head
   │  │  ├─ div [eyebrow "members" + h2 "사업장 멤버"]
   │  │  └─ div.filter-row.inline [select#siteMemberStatusFilter [전체/ACTIVE/SUSPENDED]]
   │  └─ div.table-scroll
   │     └─ table.site-members-table [th "사용자" "역할" "그룹" "상태" "승인자" "작업"]
   └─ article.panel.site-add-member-panel
      ├─ div.panel-head [eyebrow "direct manager add" + h2 "매니저 직접 추가"]
      ├─ p.panel-note                                             "SITE-018 + user_group..."
      ├─ label "사용자 ID" + input#siteAddMemberUsername
      ├─ label "그룹" + select#siteAddMemberGroup
      ├─ button.primary-btn#siteAddMemberBtn                      "+ 매니저 추가"
      └─ div.data-list#siteMemberActionList

(외부) div.confirm-modal#adminTransferModal (hidden, TRANSFER_ADMIN 확인 문구)
```

---

### L. WS-019 Tool & I/O (`AdminPages.tsx::ToolIoPage`)

와이어프레임 출처: `index.html` 라인 830-889

```
section#tool-io data-role="admin"
├─ div.role-banner                                                "접근 권한: <strong>admin</strong>"
└─ div.tool-io-grid
   ├─ article.panel.tool-list-panel
   │  ├─ div.panel-head [eyebrow "robot tools" + h2 "Tool 목록" + button.ghost-btn.small#addToolBtn "+ Tool 등록"]
   │  ├─ p.panel-note                                             "로봇 모델별 사용 가능 Tool. GRIPPER/VACUUM/WELDER/CUSTOM."
   │  └─ div.tool-list#toolList
   ├─ article.panel.tool-config-panel
   │  ├─ span.eyebrow                                             "tool configuration"
   │  ├─ h2#toolCfgTitle                                          "선택된 Tool 없음"
   │  ├─ div.coord-grid (6칸 TCP X/Y/Z/RX/RY/RZ)
   │  ├─ label "Payload (kg)" + input#toolPayload type=number
   │  ├─ div.coord-grid (3칸 CoG X/Y/Z)
   │  ├─ label.row-check [<input type=checkbox#toolDefault/> 기본 설정으로]
   │  └─ button.primary-btn.small#saveToolCfgBtn                  "설정 저장"
   └─ article.panel.io-panel
      ├─ div.panel-head [eyebrow "i/o signals + external devices" + h2 "I/O 매핑" + button.ghost-btn.small#addIoMappingBtn "+ 매핑 추가"]
      ├─ p.panel-note                                             "로봇 I/O ↔ CNC/컨베이어/센서/PLC 등 외부 장비 신호 연결."
      └─ div.table-scroll
         └─ table.io-table [th "로봇 신호" "방향" "외부 장비" "외부 신호" "작업"]
```

**중요**: Robot 모델·Gripper 모델 마스터 패널은 와이어프레임에 **없음** → 제거 또는 별도 admin 화면으로 이동. 현재 ToolIoPage에서 그리는 MasterPanel 3개(Robot 모델/Gripper 모델/Tool 목록 → metric)를 **이 3개 패널 구조로 교체**.

---

### M. WS-001 로그인 / WS-011 비밀번호 찾기 / WS-022 권한 부여 대기 (`AuthPages.tsx`)

와이어프레임 출처: `index.html` 라인 12-97

#### WS-001 로그인
```
section.auth-card.view-auth.active data-auth="login"
├─ div.brand-mark                                                 "PX"
├─ h1                                                             "Omni-Kit"
├─ p.auth-sub                                                     "로컬 STT 기반 협동로봇 제어 플랫폼"
├─ h2                                                             "로그인"
├─ label "아이디" + input#loginUsername placeholder="user01"
├─ label "비밀번호" + input#loginPassword type=password placeholder="••••••••"
├─ (역할 select 데모는 우리 구현에선 불필요 — 제거)
├─ div.auth-error#loginError (hidden)
├─ button.primary-btn#loginBtn                                    "로그인"
├─ div.auth-links
│  └─ button.link data-go-auth="pw-reset"                        "비밀번호 찾기"
└─ p.auth-help                                                    "PC · 태블릿은 admin / manager 전용. 작업자(operator)는 모바일 앱에서만 접속 가능합니다."
```

#### WS-022 권한 부여 대기
```
section.auth-card.view-auth.wide data-auth="pending-approval"
├─ div.brand-mark                                                 "PX"
├─ h2                                                             "관리자 승인 대기 중"
├─ p.auth-sub                                                     "로그인은 완료되었습니다. 아래 장치 정보를 관리자가 확인 후 사이트에 추가합니다."
├─ ol.approval-steps
│  ├─ li.done                                                     "1. 회원가입"
│  ├─ li.done                                                     "2. 장치 등록 (CLIENT-001)"
│  ├─ li.active                                                   "3. 관리자 승인 대기"
│  └─ li                                                          "4. 사이트 진입"
├─ div.device-info-card
│  ├─ h3                                                          "내 장치 정보 (관리자 화면 WS-013과 동일 — 크로스체크용)"
│  └─ dl.device-meta [장치 유형/장치명/OS/앱 버전/Install ID/Fingerprint/등록 시각]
├─ p.auth-help
├─ button.primary-btn data-go-auth="login"                       "상태 새로고침 / 다시 로그인"
└─ button.link data-go-auth="login"                              "로그아웃"
```

#### WS-011 비밀번호 찾기
와이어프레임 그대로.

---

## 페이지별 우선순위 (시간 부족 시 이 순서로)

1. **WS-002 대시보드** — 가장 자주 보이는 화면. role-banner 제거, stat chip 5종으로, "전체 선택/선택 해제/⏻ 연결" 버튼 추가
2. **WS-003 실시간 제어** — 우측 패널이 탭 구조가 아니면 전체 재구성. MAINTENANCE/GRIPPER 패널이 와이어프레임에 없으면 제거
3. **WS-005 작업 실행** — STEP 라벨, N회/반복 토글, Speed pill, Progress block
4. **WS-004 작업 저장/편집** — 3컬럼 + 선택 단계 좌표 + Step Palette
5. **WS-019 Tool & I/O** — Robot 모델/Gripper 모델 마스터 패널 제거, tool-list + tool-config + io-panel 3패널로
6. **WS-007 알림** — MetricCard 3개 제거, 필터 3종
7. **WS-016 사업장 관리** — 탭 폐기, 4패널 그리드
8. **WS-013/014/009** — role-banner, 컬럼·필터 정합
9. **WS-012/001/011/022** — 마크업 미세 정합

---

## 검증 / 산출물

### Phase별 체크리스트 (PR 본문에 첨부)
화면 13종 × 다음 7항목:
- [ ] DOM 트리 비교 표 작성 완료
- [ ] ADD 항목 모두 반영
- [ ] REMOVE 항목 모두 삭제 (와이어프레임에 없는 요소)
- [ ] RENAME 항목 모두 적용 (텍스트·className)
- [ ] REORDER 항목 적용 (형제 순서)
- [ ] role-banner 정책 적용 (admin 전용 6종에만)
- [ ] 브라우저 옆비교 1회 완료

### 빌드 검증
```
cd web/frontend && npm run build
```
TypeScript 에러 0, Vite 빌드 성공.

### 시각 검증 (필수)
와이어프레임 html을 로컬에서 띄워 (`python -m http.server 7777` 등), React dev 서버(5173)와 옆 탭으로 띄워서 13개 화면 모두 시각 비교. 캡처·검증 노트는 PR 본문에 첨부.

---

## 절대 건드리지 말 것 (재확인)

- 라우트 (`App.tsx`, `routing.tsx`)
- API 클라이언트 시그니처
- AuthContext / createStompClient / useAsyncData
- 도메인 타입 (`lib/api/domain.ts`, `lib/auth/types.ts`) — 필드 추가만 허용, 변경·삭제 금지
- 백엔드 / 인프라
- 모바일·태블릿 페이지

---

## 범위 밖 (별도 후속)

- 모바일·태블릿 와이어프레임 정합
- 백엔드 DTO 매칭 (Tool/Robot Model Create 페이로드)
- MQTT 어댑터·운영 하드닝
- JwtAuthFilter RuntimeException → 401 정합
- alert popup stack 실시간 동작 정밀화

---

## 작업 시작 전 체크리스트

- [ ] 와이어프레임 `index.html` 통독 (3050줄 정도)
- [ ] 현재 React 페이지 6개 통독
- [ ] 본 핸드오프의 화면별 DOM 트리 13개 모두 정독
- [ ] "절대 건드리지 말 것" 재확인
- [ ] 브라우저로 와이어프레임 띄워서 시각적으로 한 번 둘러보기
