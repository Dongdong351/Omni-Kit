// Omni-Kit Prototype — 화면명세서 기반
// 14개 화면: WS-001~014 (인증 3개 + 메인 11개)
// 한 계정으로 다중 로봇 운영

// ===== State =====
const state = {
  loggedIn: false,
  currentUser: { username: "user01", email: "user01@example.com", role: "admin" },
  view: "dashboard",
  authView: "login",
  focusRobotId: "ur5e-01",
  selectedRobotIds: ["ur5e-01", "ur5e-02"],
  selectedJobId: "job-1",
  selectedStepId: 1,
  selectedHistoryId: null,
  selectedAlertId: null,
  selectedSessionId: null,
  running: false,
  progressTimer: null,
  cooldown: { pwReset: 0 },
  stepPaletteOpen: false,
  speed: 100,
  selectedAgentConvId: null,
  presetEditMode: false,        // (구) 하단 프리셋 리스트 변경 모드 (현재 미사용)
  quickActionEditMode: false,   // 빠른실행 카드 편집 모드 (- 제거 + 추가)
  tcpFrame: "base",             // TCP 탭 기준 좌표계: "base" | "tool"
  quickActions: null,           // 사용자 빠른실행 카드 목록. 첫 렌더 때 DEFAULT 복사
  jobGroupFilter: "",           // 작업 저장/편집 그룹 필터 ("" = 전체)
  jobRobotFilter: "",           // 작업 저장/편집 로봇 필터 ("" = 전체)
  runGroupFilter: "",           // 작업 실행 STEP2 그룹 필터 ("" = 전체)
  runRobotId: "",               // 작업 실행에서 선택된 로봇 ID (점검 모드 대상)
  runMode: "count",             // 실행 모드: "count" (N회 실행) | "loop" (반복 실행)
};

// 빠른실행 카드 기본 세트 — 사용자가 ✎ 변경에서 제거하거나 + 추가 가능
const DEFAULT_QUICK_ACTIONS = [
  { id: "qa-home",          kind: "home",             icon: "⌂", title: "홈 위치",     desc: "지정된 홈으로 복귀" },
  { id: "qa-ready",         kind: "ready",            icon: "▶", title: "준비 자세",   desc: "대기 위치로" },
  { id: "qa-save-pose",     kind: "save-pose",        icon: "📍", title: "현재 위치 저장", desc: "현재 TCP·조인트를 새 프리셋 카드로 추가" },
  { id: "qa-gripper-open",  kind: "gripper-open",     icon: "◌", title: "그리퍼 열기", desc: "OPEN" },
  { id: "qa-gripper-close", kind: "gripper-close",    icon: "●", title: "그리퍼 닫기", desc: "CLOSE" },
  { id: "qa-freedrive",     kind: "freedrive-toggle", icon: "🔒", title: "프리드라이브 ON", desc: "현재 OFF · 모터 락 — 클릭 시 ON" },
];

// ===== 표시 라벨 매핑 — 내부 enum은 영문 유지(DB·API 정합), 화면 표시만 한국어 =====
// SQL operation_status: IDLE / RUNNING / PAUSED / STOPPED / ERROR (omni-kit.sql robot_status)
// MAINTENANCE는 SQL 상에 없는 UI 전용 플래그 (robot.maintenanceMode)로 별도 관리.
// OFFLINE은 SQL 상에 없으며 connection_status=false (mqtt=DISCONNECTED)로 표현.
const STATUS_LABEL = {
  RUNNING: "실행 중",
  IDLE:    "대기",
  PAUSED:  "일시정지",
  STOPPED: "정지",
  ERROR:   "오류",
};
// MQTT 표시 라벨 — SQL robot_status.connection_status BOOLEAN의 화면 표현
const MQTT_LABEL = {
  CONNECTED:    "연결됨",
  DISCONNECTED: "끊김",
};
// 로봇 모드 — SQL에는 없는 UI 전용 (시뮬레이터 구분용)
const MODE_LABEL = {
  REAL:      "실 로봇",
  SIMULATED: "가상",
};
// SQL severity (user_log/recipe_log/alert): INFO / WARN / ERROR / CRITICAL
const SEVERITY_LABEL = {
  INFO:     "정보",
  WARN:     "경고",
  ERROR:    "오류",
  CRITICAL: "치명적",
};
// 운영 활동 로그 action 코드 → 한국어 라벨
const LOG_ACTION_LABEL = {
  JOB_RUN_START:       "작업 시작",
  JOB_RUN_FAILED:      "작업 실패",
  JOB_RUN_SUCCESS:     "작업 완료",
  EMERGENCY_STOP:      "비상 정지",
  DEVICE_APPROVED:     "디바이스 승인",
  DEVICE_BLOCKED:      "디바이스 차단",
  FREE_DRIVE_ENABLE:   "프리드라이브 활성",
  FREE_DRIVE_DISABLE:  "프리드라이브 비활성",
  ANNOUNCEMENT_SEND:   "공지 발송",
  MEMBER_GROUP_CHANGE: "그룹 변경",
  ALERT_ACK:           "알림 확인",
  ROBOT_MAINTENANCE:   "로봇 점검",
  LOGIN_SUCCESS:       "로그인",
  LOGIN_FAILED:        "로그인 실패",
  MFA_DEACTIVATE_ON_DEMOTION: "MFA 자동 정리(권한 강등)",
};
const labelStatus   = (v) => STATUS_LABEL[v]   ?? v;
const labelMqtt     = (v) => MQTT_LABEL[v]     ?? v;
const labelMode     = (v) => MODE_LABEL[v]     ?? v;
const labelSeverity = (v) => SEVERITY_LABEL[v] ?? v;
const labelAction   = (v) => LOG_ACTION_LABEL[v] ?? v;

// ===== Mock data =====
// 데이터 모델 분리 (ERD 정합):
//  - mode: 로봇 정의/타입 (robots.mqtt_topic 기반 식별) — REAL / SIMULATED. 고정값.
//  - mqtt: 통신 연결 상태 (robot_current_status.connection_status) — CONNECTED / DISCONNECTED. 토글 대상.
// 따라서 SIMULATED 로봇도 CONNECTED/DISCONNECTED 토글 가능.
// groupId: manager가 자기 그룹 로봇만 보게 하기 위한 필드. admin은 전체 사이트.
// poweredOn: 로봇 전원 ON/OFF (전원 OFF 로봇은 연결 시도 시 실패)
const robots = [
  { id: "ur5e-01", name: "포장 로봇 1호기", model: "UR5e", groupId: "packing-a", status: "RUNNING", job: "박스 팰릿 적재", mqtt: "CONNECTED", mode: "REAL", poweredOn: true,
    tcp: { x: 320, y: -180, z: 110, rx: 0, ry: 90, rz: 0 }, joints: [12, -45, 90, -45, 12, 0],
    gripper: { state: "OPEN", angle: 34, force: 42 } },
  { id: "ur5e-02", name: "포장 로봇 2호기", model: "UR5e", groupId: "packing-a", status: "ERROR", job: "그리퍼 오류 발생", mqtt: "CONNECTED", mode: "REAL", poweredOn: true,
    tcp: { x: 210, y: 60, z: 180, rx: 0, ry: 60, rz: 0 }, joints: [0, -40, 88, -40, 0, 0],
    gripper: { state: "CLOSE", angle: 0, force: 0 } },
  // 시뮬레이션 로봇: mode=SIMULATED는 고정, mqtt=CONNECTED로 일반 로봇과 동일하게 토글 가능
  { id: "sim-ur5e-01", name: "시뮬레이션 로봇", model: "UR5e (가상)", groupId: "packing-b", status: "IDLE", job: "프리뷰 대기", mqtt: "CONNECTED", mode: "SIMULATED", poweredOn: true,
    tcp: { x: 260, y: 0, z: 150, rx: 0, ry: 75, rz: 0 }, joints: [0, -45, 90, -45, 0, 0],
    gripper: { state: "OPEN", angle: 30, force: 0 } },
  // 검수 로봇 3호기: 통신 끊김 + 전원 OFF 상태 — 연결 시도 시 "전원이 꺼져있습니다" 팝업 트리거
  // SQL: operation_status=IDLE이지만 connection_status=false로 통신 끊김 표현 (OFFLINE은 enum 아님)
  { id: "ur5e-03", name: "검수 로봇 3호기", model: "UR5e", groupId: "packing-b", status: "IDLE", job: "연결 끊김", mqtt: "DISCONNECTED", mode: "REAL", poweredOn: false,
    tcp: { x: 0, y: 0, z: 0, rx: 0, ry: 0, rz: 0 }, joints: [0, 0, 0, 0, 0, 0],
    gripper: { state: "—", angle: 0, force: 0 } },
];

// 대시보드 로그 박스용 mock — admin/manager가 볼 수 있는 운영 활동 로그.
// groupId: manager는 자기 그룹과 그룹 무관 사이트 전역 로그만 볼 수 있음. admin은 전체.
// read: 사용자가 로그 박스에서 확인했는지 여부 (false=안 읽음). 안 읽은 수는 패널 헤더 칩에 표시.
// SQL user_log mock — severity ∈ INFO/WARN/ERROR/CRITICAL, action 필드는 SQL log_type에 매핑.
const dashboardLogs = [
  { id: "log-1",  time: "2026-04-28 09:42", action: "JOB_RUN_START",       actor: "user03", actorRole: "operator",  groupId: "packing-a", robotId: "ur5e-01", severity: "INFO",  message: "Box Palletizing 작업 시작",                         read: false },
  { id: "log-2",  time: "2026-04-28 09:38", action: "EMERGENCY_STOP",      actor: "user02", actorRole: "manager", groupId: "packing-a", robotId: "ur5e-01", severity: "ERROR", message: "포장 로봇 1호기 비상정지",                            read: false },
  { id: "log-3",  time: "2026-04-28 09:30", action: "DEVICE_APPROVED",     actor: "user01", actorRole: "admin",   groupId: "",          robotId: null,      severity: "INFO",  message: "포장실 PC-2 디바이스 승인",                           read: false },
  { id: "log-4",  time: "2026-04-28 09:15", action: "FREE_DRIVE_ENABLE",   actor: "user03", actorRole: "operator",  groupId: "packing-a", robotId: "ur5e-02", severity: "WARN",  message: "Free Drive 활성 (자동 해제 120s)",                    read: false },
  { id: "log-5",  time: "2026-04-28 09:02", action: "ANNOUNCEMENT_SEND",   actor: "user01", actorRole: "admin",   groupId: "",          robotId: null,      severity: "INFO",  message: "전체 공지 발송: 오늘 17:00 회식 안내",                read: true  },
  { id: "log-6",  time: "2026-04-28 08:54", action: "MEMBER_GROUP_CHANGE", actor: "user01", actorRole: "admin",   groupId: "packing-b", robotId: null,      severity: "INFO",  message: "user04 그룹 이동: 포장 A조 → 포장 B조",               read: true  },
  { id: "log-7",  time: "2026-04-27 17:48", action: "JOB_RUN_FAILED",      actor: "user03", actorRole: "operator",  groupId: "packing-b", robotId: "ur5e-03", severity: "ERROR", message: "Inspection Flow 실패 (errorCode=GR-003)",            read: false },
  { id: "log-8",  time: "2026-04-27 14:30", action: "ALERT_ACK",           actor: "user02", actorRole: "manager", groupId: "packing-a", robotId: "ur5e-01", severity: "INFO",  message: "그리퍼 유지보수 알림 확인",                           read: true  },
  { id: "log-9",  time: "2026-04-27 11:22", action: "ROBOT_MAINTENANCE",   actor: "user01", actorRole: "admin",   groupId: "packing-b", robotId: "ur5e-03", severity: "WARN",  message: "검수 3호기 점검 모드 진입",                           read: true  },
  { id: "log-10", time: "2026-04-27 09:00", action: "LOGIN_SUCCESS",       actor: "user02", actorRole: "manager", groupId: "packing-a", robotId: null,      severity: "INFO",  message: "user02 로그인",                                       read: true  },
];

const jobs = [
  { id: "job-1", robotId: "ur5e-01", ownerUsername: "user01", updatedAt: "2026-04-27 11:02", name: "박스 팰릿 적재", desc: "박스 적재 표준", steps: [
    { id: 1, type: "HOME",   posX: 0,   posY: 0,    posZ: 340, rotX: 0, rotY: 0,  rotZ: 0, gripAction: "OPEN",  joints: [0, -90, 90, 0, 0, 0] },
    { id: 2, type: "PICK",   posX: 320, posY: -180, posZ: 110, rotX: 0, rotY: 90, rotZ: 0, gripAction: "CLOSE", joints: [12, -45, 90, -45, 12, 0] },
    { id: 3, type: "MOVE",   posX: 460, posY: 0,    posZ: 250, rotX: 0, rotY: 90, rotZ: 0, gripAction: "HOLD",  joints: [30, -55, 75, -30, 0, 0] },
    { id: 4, type: "PLACE",  posX: 610, posY: 120,  posZ: 92,  rotX: 0, rotY: 90, rotZ: 0, gripAction: "OPEN",  joints: [50, -50, 80, -45, 0, 0] },
    { id: 5, type: "HOME",   posX: 0,   posY: 0,    posZ: 340, rotX: 0, rotY: 0,  rotZ: 0, gripAction: "NONE",  joints: [0, -90, 90, 0, 0, 0] },
  ]},
  { id: "job-2", robotId: "ur5e-01", ownerUsername: "user01", updatedAt: "2026-04-26 17:48", name: "컨베이어 피킹", desc: "컨베이어 동기화", steps: [
    { id: 1, type: "HOME", posX: 0, posY: 0, posZ: 340, rotX: 0, rotY: 0, rotZ: 0, gripAction: "OPEN", joints: [0,-90,90,0,0,0] },
    { id: 2, type: "PICK", posX: 200, posY: -100, posZ: 60, rotX: 0, rotY: 80, rotZ: 0, gripAction: "CLOSE", joints: [10,-50,85,-40,10,0] },
  ]},
  { id: "job-3", robotId: "ur5e-03", ownerUsername: "user02", updatedAt: "2026-04-25 09:12", name: "비전 검사", desc: "비전 검사", steps: [
    { id: 1, type: "MOVE", posX: 100, posY: 0, posZ: 200, rotX: 0, rotY: 90, rotZ: 0, gripAction: "NONE", joints: [0,-60,60,-30,0,0] },
  ]},
  { id: "job-4", robotId: "ur5e-02", ownerUsername: "user02", updatedAt: "2026-04-24 16:30", name: "비전 분류 A라인", desc: "비전 분류 A라인", steps: [
    { id: 1, type: "HOME", posX: 0, posY: 0, posZ: 340, rotX: 0, rotY: 0, rotZ: 0, gripAction: "OPEN", joints: [0,-90,90,0,0,0] },
    { id: 2, type: "PICK", posX: 280, posY: -120, posZ: 90, rotX: 0, rotY: 85, rotZ: 0, gripAction: "CLOSE", joints: [8,-48,86,-42,8,0] },
    { id: 3, type: "PLACE", posX: 540, posY: 80, posZ: 95, rotX: 0, rotY: 85, rotZ: 0, gripAction: "OPEN", joints: [40,-50,82,-44,0,0] },
  ]},
  { id: "job-5", robotId: "ur5e-01", ownerUsername: "step01", updatedAt: "2026-04-22 13:05", name: "정기 점검 루틴", desc: "정기 점검 루틴", steps: [
    { id: 1, type: "HOME", posX: 0, posY: 0, posZ: 340, rotX: 0, rotY: 0, rotZ: 0, gripAction: "OPEN", joints: [0,-90,90,0,0,0] },
    { id: 2, type: "MOVE", posX: 150, posY: 0, posZ: 280, rotX: 0, rotY: 60, rotZ: 0, gripAction: "NONE", joints: [0,-60,60,-30,0,0] },
  ]},
  { id: "job-6", robotId: "ur5e-02", ownerUsername: "user01", updatedAt: "2026-04-20 10:14", name: "트레이 로딩", desc: "트레이 로딩 시나리오", steps: [
    { id: 1, type: "HOME", posX: 0, posY: 0, posZ: 340, rotX: 0, rotY: 0, rotZ: 0, gripAction: "OPEN", joints: [0,-90,90,0,0,0] },
    { id: 2, type: "PICK", posX: 240, posY: -150, posZ: 80, rotX: 0, rotY: 88, rotZ: 0, gripAction: "CLOSE", joints: [10,-50,85,-40,10,0] },
    { id: 3, type: "PLACE", posX: 480, posY: 100, posZ: 90, rotX: 0, rotY: 88, rotZ: 0, gripAction: "OPEN", joints: [38,-50,80,-44,0,0] },
  ]},
];

const histories = [
  { id: "h1", time: "2026-04-27 14:32", robotId: "ur5e-01", robot: "포장 로봇 1호기", job: "박스 팰릿 적재", status: "SUCCESS", duration: "02분 18초",
    steps: [{ s: "HOME", r: "ok" }, { s: "PICK", r: "ok" }, { s: "MOVE", r: "ok" }, { s: "PLACE", r: "ok" }, { s: "HOME", r: "ok" }] },
  { id: "h2", time: "2026-04-27 14:32", robotId: "ur5e-02", robot: "포장 로봇 2호기", job: "박스 팰릿 적재", status: "SUCCESS", duration: "02분 24초",
    steps: [{ s: "HOME", r: "ok" }, { s: "PICK", r: "ok" }, { s: "PLACE", r: "ok" }] },
  { id: "h3", time: "2026-04-27 13:58", robotId: "ur5e-01", robot: "포장 로봇 1호기", job: "컨베이어 피킹", status: "STOPPED", duration: "00분 44초",
    steps: [{ s: "HOME", r: "ok" }, { s: "PICK", r: "stop" }] },
  { id: "h4", time: "2026-04-27 11:21", robotId: "ur5e-03", robot: "검수 로봇 3호기", job: "비전 검사", status: "FAILED", duration: "01분 12초",
    steps: [{ s: "MOVE", r: "ok" }, { s: "VISION", r: "fail" }] },
];

// SQL alert mock — severity ∈ INFO/WARN/ERROR/CRITICAL, type → alert_type (free text), code → 운영용 식별자.
// log_type ∈ USER_LOG/RECIPE_LOG (NULL이면 stand-alone 알림). robotId가 있는 알림은 RECIPE_LOG 계열로 매핑.
const alerts = [
  { id: "a1", severity: "WARN",  type: "WARNING",      log_type: "RECIPE_LOG", title: "그리퍼 유지보수 필요", content: "포장 1호기 그리퍼의 누적 사용 시간이 정비 기준에 도달했습니다.", code: "MAINT-001", robotId: "ur5e-01", time: "2026-04-27 14:30", acknowledged: false },
  { id: "a2", severity: "ERROR", type: "ERROR",        log_type: "RECIPE_LOG", title: "Inspection 파지 실패", content: "검수 3호기가 대상 물체를 파지하지 못했습니다 (errorCode=GR-003).", code: "GR-003", robotId: "ur5e-03", time: "2026-04-27 11:24", acknowledged: false },
  { id: "a3", severity: "INFO",  type: "MAINTENANCE",  log_type: "USER_LOG",   title: "MQTT 응답 지연", code: "MQ-004", content: "포장 2호기 MQTT 응답 시간 기준치 일시 초과.", robotId: "ur5e-02", time: "2026-04-27 09:18", acknowledged: true },
  { id: "msg-seed-1", severity: "INFO", type: "ANNOUNCEMENT", log_type: null, title: "오늘 17:00 회식 안내", content: "퇴근 후 1층 로비에서 모입니다. 가능한 분만 참여 부탁드려요.", code: "ANNOUNCE", robotId: null, time: "2026-04-28 09:00", senderName: "김사장", senderRole: "admin", target: "ALL", acknowledged: false },
];

const services = [
  { name: "Spring Boot", status: "UP",   info: "8080 / 142ms" },
  { name: "FastAPI",     status: "UP",   info: "8001 / 88ms" },
  { name: "PostgreSQL",  status: "UP",   info: "5432 / 4 conn" },
  { name: "Redis",       status: "UP",   info: "6379" },
  { name: "MQTT",        status: "UP",   info: "1883 / 4 robots" },
  { name: "NGINX",       status: "UP",   info: "443 TLS" },
];

const devices = [
  { id: "d1", worker: "user01", name: "포장실 PC-1",   os: "Windows 11", appVer: "1.2.3", agentVer: "1.0.5", sttEngine: "whisper.cpp v1.7.1", sttModel: "ggml-small-q5_1", lastHeartbeat: "5초 전",  status: "ACTIVE", lastError: null },
  { id: "d2", worker: "user02", name: "포장실 PC-2",   os: "Windows 11", appVer: "1.2.3", agentVer: "1.0.5", sttEngine: "whisper.cpp v1.7.1", sttModel: "ggml-small-q5_1", lastHeartbeat: "12초 전", status: "ACTIVE", lastError: null },
  { id: "d3", worker: "user03", name: "정비실 노트북", os: "macOS 14",   appVer: "1.2.2", agentVer: "1.0.4", sttEngine: "—", sttModel: "—", lastHeartbeat: "3분 전",   status: "BLOCKED", lastError: "STT model checksum mismatch" },
  { id: "d4", worker: "guest01", name: "임시 PC",     os: "Windows 11", appVer: "1.1.0", agentVer: "0.9.0", sttEngine: "—", sttModel: "—", lastHeartbeat: "2일 전",   status: "REVOKED", lastError: "Token revoked" },
];

const sessions = [
  { id: "s1", worker: "user01", device: "포장실 PC-1", ua: "Tauri 2.10 / Windows 11", ip: "192.168.0.10", created: "2026-04-27 09:00", lastUsed: "방금 전",  expires: "2026-05-04 09:00", active: true },
  { id: "s2", worker: "user02", device: "포장실 PC-2", ua: "Tauri 2.10 / Windows 11", ip: "192.168.0.11", created: "2026-04-27 08:55", lastUsed: "5분 전",   expires: "2026-05-04 08:55", active: true },
  { id: "s3", worker: "step01", device: "Chrome",      ua: "Chrome 130 / macOS",    ip: "203.0.113.5",  created: "2026-04-27 10:20", lastUsed: "2분 전",   expires: "2026-05-04 10:20", active: true },
  { id: "s4", worker: "user03", device: "정비실 노트북", ua: "Tauri 2.10 / macOS",   ip: "192.168.0.30", created: "2026-04-25 14:00", lastUsed: "3일 전",   expires: "2026-05-02 14:00", active: false },
];

const stepCommands = [
  { type: "HOME", label: "Home", icon: "⌂", hint: "기준 자세로 복귀", gripAction: "OPEN", pos: [0, 0, 340], rot: [0, 0, 0], joints: [0, -90, 90, 0, 0, 0] },
  { type: "PICK", label: "Pick", icon: "⊓", hint: "대상 위치로 이동 후 파지", gripAction: "CLOSE", pos: [240, -150, 80], rot: [0, 90, 0], joints: [10, -50, 85, -40, 10, 0] },
  { type: "MOVE", label: "Move to", icon: "↗", hint: "지정 좌표로 이동", gripAction: "HOLD", pos: [320, 0, 220], rot: [0, 90, 0], joints: [20, -55, 75, -35, 0, 0] },
  { type: "PLACE", label: "Place", icon: "⊔", hint: "목표 위치에 배치", gripAction: "OPEN", pos: [480, 120, 90], rot: [0, 90, 0], joints: [38, -50, 80, -44, 0, 0] },
  { type: "WAIT", label: "Wait", icon: "◷", hint: "다음 단계 전 대기", gripAction: "NONE", pos: [0, 0, 0], rot: [0, 0, 0], joints: [0, 0, 0, 0, 0, 0] },
  { type: "SET", label: "Set", icon: "─●─", hint: "속도/출력 값 설정", gripAction: "NONE", pos: [0, 0, 0], rot: [0, 0, 0], joints: [0, 0, 0, 0, 0, 0] },
  { type: "TOOL_FORCE", label: "Tool Force", icon: "↧", hint: "툴 힘 제어", gripAction: "HOLD", pos: [0, 0, 0], rot: [0, 0, 0], joints: [0, 0, 0, 0, 0, 0] },
  { type: "COMMENT", label: "Comment", icon: "□", hint: "작업 메모 추가", gripAction: "NONE", pos: [0, 0, 0], rot: [0, 0, 0], joints: [0, 0, 0, 0, 0, 0] },
];

// ===== Mock data — 부가 기능 =====
const presets = [
  { id: "p1", robotId: "ur5e-01", name: "Home", description: "기본 홈 위치", isHome: true, displayOrder: 0, iconName: "home" },
  { id: "p2", robotId: "ur5e-01", name: "Pick 영역 위", description: "PICK 안전 진입 위치", isHome: false, displayOrder: 1, iconName: "pickup" },
  { id: "p3", robotId: "ur5e-01", name: "정비 자세", description: "그리퍼 점검용", isHome: false, displayOrder: 2, iconName: "wrench" },
];

const safetyLimits = [
  { id: "s1", robotId: "ur5e-01", name: "포장 영역 박스", limitType: "WORKSPACE_BOX", enforcement: "RESTRICT", priority: 1, enabled: true, summary: "x[-500..500] y[-300..300] z[0..600]" },
  { id: "s2", robotId: "ur5e-01", name: "최대 TCP 속도", limitType: "TCP_MAX_SPEED", enforcement: "RESTRICT", priority: 2, enabled: true, summary: "≤ 800 mm/s" },
  { id: "s3", robotId: "ur5e-01", name: "조인트 한계 J6", limitType: "JOINT_LIMIT", enforcement: "MONITOR", priority: 3, enabled: true, summary: "J6 ±170°" },
];

const versionsByJob = {
  "job-1": [
    { id: "v3", versionNumber: 3, message: "프리셋 위치 적용", createdBy: "user01", createdAt: "2026-04-27 11:02" },
    { id: "v2", versionNumber: 2, message: "Pick 좌표 보정", createdBy: "user01", createdAt: "2026-04-26 17:48" },
    { id: "v1", versionNumber: 1, message: "초기 버전", createdBy: "user01", createdAt: "2026-04-20 09:00" },
  ],
};

const templates = [
  { id: "t1", templateName: "Pick & Place 기본", templateType: "PICK_PLACE", description: "Pick → Move → Place → Home" },
  { id: "t2", templateName: "CNC Lathe Tending", templateType: "CNC_LATHE", description: "CNC 도어 ↔ 척 사이 부품 이송" },
  { id: "t3", templateName: "Grid 적재 (5x5)", templateType: "GRID", description: "5x5 그리드에 순차 적재" },
];

const operatorInputsByJob = {
  "job-1": [
    { id: "oi1", inputName: "boxCount", label: "상자 개수", dataType: "NUMBER", required: true, default: 12, displayOrder: 0 },
    { id: "oi2", inputName: "skipDamaged", label: "손상 박스 건너뛰기", dataType: "BOOLEAN", required: false, default: true, displayOrder: 1 },
  ],
};

const modulesByJob = {
  "job-1": [
    { id: "m1", moduleName: "Main Program", functions: [
      { id: "f1", functionName: "pickOne" },
      { id: "f2", functionName: "placeOne" },
    ]},
    { id: "m2", moduleName: "Gripper", functions: [
      { id: "f3", functionName: "openWide" },
      { id: "f4", functionName: "closeFirm" },
    ]},
  ],
};

const siteInfo = {
  siteName: "서울 본사 1공장",
  siteCode: "SITE-001",
  status: "ACTIVE",
  address: "서울특별시 강남구 테헤란로 212",
  groups: [
    { id: "packing-a", name: "포장 A조", managerCount: 1, workerCount: 2 },
    { id: "packing-b", name: "포장 B조", managerCount: 1, workerCount: 1 },
  ],
  members: [
    { id: "sm1", username: "user01", siteRole: "admin", status: "ACTIVE", groupId: "", groupName: "—", approvedBy: "—" },
    { id: "sm2", username: "user02", siteRole: "manager", status: "ACTIVE", groupId: "packing-a", groupName: "포장 A조", approvedBy: "user01" },
    { id: "sm3", username: "user03", siteRole: "operator", status: "ACTIVE", groupId: "packing-a", groupName: "포장 A조", approvedBy: "user01" },
    { id: "sm4", username: "user04", siteRole: "operator", status: "SUSPENDED", groupId: "packing-b", groupName: "포장 B조", approvedBy: "user01" },
  ],
};

const tools = [
  { id: "tl1", robotModelName: "UR5e", toolName: "OnRobot 2FG7", toolType: "GRIPPER", manufacturer: "OnRobot",
    cfg: { tcpX: 0, tcpY: 0, tcpZ: 175.5, tcpRx: 0, tcpRy: 0, tcpRz: 0, payloadKg: 1.2, cogX: 0, cogY: 0, cogZ: 90, isDefault: true } },
  { id: "tl2", robotModelName: "UR5e", toolName: "Vacuum Suction", toolType: "VACUUM", manufacturer: "Schmalz",
    cfg: { tcpX: 0, tcpY: 0, tcpZ: 200, tcpRx: 0, tcpRy: 0, tcpRz: 0, payloadKg: 0.8, cogX: 0, cogY: 0, cogZ: 100, isDefault: false } },
];

const ioMappings = [
  { id: "io1", robotSignal: "DI0", direction: "INPUT",  externalDevice: "CNC Lathe #1", externalSignal: "DOOR_CLOSED" },
  { id: "io2", robotSignal: "DO0", direction: "OUTPUT", externalDevice: "CNC Lathe #1", externalSignal: "REQ_OPEN" },
  { id: "io3", robotSignal: "DI1", direction: "INPUT",  externalDevice: "Conveyor A",   externalSignal: "ITEM_DETECTED" },
];

const agentConvs = [
  { id: "ac1", title: "Box Palletizing 최적화 문의", status: "ACTIVE", updatedAt: "2026-04-27 14:30",
    messages: [
      { role: "operator",      content: "Box Palletizing 작업의 사이클 타임을 줄일 방법이 있나요?" },
      { role: "ASSISTANT", content: "현재 Pick→Move→Place 사이의 blendRadius가 2mm로 짧습니다. 5mm로 키우면 약 8% 단축 가능합니다. 안전 한계 위반은 없는지 검증 후 적용해 보세요." },
    ],
    suggestions: [
      { id: "as1", suggestionType: "JOB_OPTIMIZATION", title: "blendRadius 2 → 5mm 조정", status: "PENDING", summary: "사이클 타임 ≈ -8%" },
    ]
  },
  { id: "ac2", title: "Inspection Flow 새 시나리오", status: "ACTIVE", updatedAt: "2026-04-26 10:12",
    messages: [
      { role: "operator",      content: "검수 후 불량품을 별도 트레이로 분류하고 싶어요." },
      { role: "ASSISTANT", content: "기존 Inspection Flow에 PLACE_DEFECT 분기 노드를 추가한 새 시나리오를 제안합니다." },
    ],
    suggestions: [
      { id: "as2", suggestionType: "NEW_SCENARIO", title: "불량품 분류 분기 추가", status: "PENDING", summary: "jobFlowNodes 1개 + edge 2개" },
    ]
  },
];

const notificationChannels = [
  { id: "nc1", channelType: "WEB",      channelTarget: "in-app",                 displayName: "인앱",    enabled: true,  minSeverity: "INFO", typeFilter: ["ERROR","WARNING","ANNOUNCEMENT"], verifiedAt: "2026-04-25 09:00" },
  { id: "nc2", channelType: "EMAIL",    channelTarget: "user01@example.com",     displayName: "업무 메일", enabled: true,  minSeverity: "WARN", typeFilter: ["ERROR","WARNING"],                verifiedAt: "2026-04-25 09:05" },
  { id: "nc3", channelType: "PUSH_FCM", channelTarget: "fcm-token-abc...",       displayName: "내 안드로이드", enabled: true,  minSeverity: "INFO", typeFilter: ["ERROR","ANNOUNCEMENT"],          verifiedAt: "2026-04-28 08:30" },
];

const deliveries = [
  { id: "d1", alertTitle: "Inspection 파지 실패", channelType: "EMAIL",    target: "user01@example.com", status: "SENT",   attempt: 1, lastAttemptAt: "2026-04-27 11:25" },
  { id: "d2", alertTitle: "Inspection 파지 실패", channelType: "PUSH_FCM", target: "fcm-token-abc...",   status: "SENT",   attempt: 1, lastAttemptAt: "2026-04-27 11:25" },
  { id: "d3", alertTitle: "오늘 17:00 회식 안내",   channelType: "PUSH_FCM", target: "fcm-token-abc...",   status: "SENT",   attempt: 1, lastAttemptAt: "2026-04-28 09:00" },
  { id: "d4", alertTitle: "MQTT 응답 지연",       channelType: "SLACK",    target: "#packing-ops",       status: "SKIPPED", attempt: 0, lastAttemptAt: "—" },
];

const voiceLogs = [
  { id: "v1", recognizedText: "Box Palletizing 작업을 3회 실행", mappedCommand: "JOB_EXECUTE jobId=job-1 repeat=3", executed: true,  createdAt: "2026-04-27 14:10" },
  { id: "v2", recognizedText: "1호기 정지",                       mappedCommand: "ROBOT_STOP robotId=ur5e-01",      executed: true,  createdAt: "2026-04-27 13:55" },
  { id: "v3", recognizedText: "비상 정지",                       mappedCommand: "EMERGENCY_STOP",                  executed: true,  createdAt: "2026-04-27 13:30" },
  { id: "v4", recognizedText: "...",                             mappedCommand: null,                              executed: false, createdAt: "2026-04-27 13:20" },
];

// Free Drive state
const freeDriveState = { active: false, startedAt: null, expiresAt: null, lastEnabledAt: null };

// 음성 / STT state
// mode = "PTT" (1차 — 입력 시작/종료) | "ALWAYS" (2차 — 음소거 ON/OFF, 발화 즉시 인식)
const voiceState = { mode: "PTT", recording: false, muted: true, lastText: null, alwaysTimer: null };

// mock 발화 후보 (테스트 발화 시뮬레이션)
const voiceMockUtterances = [
  "1호기 정지",
  "Box Palletizing 작업을 3회 실행",
  "비상 정지",
  "1호기 홈 위치로",
  "그리퍼 닫기",
  "그리퍼 열어",
  "2호기 일시 정지",
  "음소거",
  "Inspection Flow 실행",
  "...",  // 매핑 실패 시뮬레이션
];

// 인식 텍스트를 명령으로 매핑 (mock 규칙 기반 — 실제는 NLU/Gemini 연동)
function mapVoiceToCommand(text) {
  if (!text || text === "...") return null;
  if (/비상\s*정지|emergency/i.test(text)) return "EMERGENCY_STOP";
  const stopMatch = text.match(/(\d)호기.*(?:정지|stop)/);
  if (stopMatch) return `ROBOT_STOP robotId=ur5e-${stopMatch[1].padStart(2, "0")}`;
  if (/홈\s*위치|home/i.test(text)) return "PRESET_RECALL home";
  if (/그리퍼.*(닫|close)/.test(text)) return "GRIPPER_COMMAND action=CLOSE";
  if (/그리퍼.*(열|open)/.test(text)) return "GRIPPER_COMMAND action=OPEN";
  if (/(\S+)\s*작업.*실행|실행.*(\S+)\s*작업/.test(text)) {
    const repeat = (text.match(/(\d+)\s*회/) || [])[1] || "1";
    return `JOB_EXECUTE jobId=${state.selectedJobId || "—"} repeat=${repeat}`;
  }
  if (/음소거|뮤트|mute/i.test(text)) return "VOICE_MUTE_TOGGLE";
  return null;
}

// ===== Helpers =====
const $  = (s) => document.querySelector(s);
const $$ = (s) => [...document.querySelectorAll(s)];

function showToast(msg) {
  const t = $("#toast");
  t.textContent = msg;
  t.classList.add("show");
  clearTimeout(showToast._t);
  showToast._t = setTimeout(() => t.classList.remove("show"), 2400);
}

// ===== Alert popup (WS-003 alert.created 즉시 표시) =====
// robotId가 있는 로봇 관련 알림은 화면 중앙, 그 외 일반 알림(공지 등)은 우측 하단
function showAlertPopup(alert, opts = {}) {
  const isRobotAlert = !!alert.robotId;
  const stack = $(isRobotAlert ? "#alertPopupCenter" : "#alertPopupStack");
  if (!stack) return;
  const isAnnounce = alert.type === "ANNOUNCEMENT";
  const cardClass = isAnnounce ? "ANNOUNCEMENT" : alert.severity;
  const isCritical = alert.severity === "ERROR" || alert.severity === "CRITICAL";
  const headLabel = isAnnounce ? "📢 사업장 공지" : (isCritical ? "🚨 긴급 알림" : "🔔 알림");
  const meta = isAnnounce
    ? `${alert.time} · 보낸이 ${alert.senderName || "—"} · 대상 ${alert.target === "ALL" ? "전체 직원" : alert.target}`
    : `${alert.time} · ${alert.code || ""} · ${alert.severity}`;

  const node = document.createElement("div");
  node.className = `alert-popup ${cardClass}`;
  node.dataset.alertId = alert.id;
  node.innerHTML = `
    <div class="alert-popup-head">
      <span class="eyebrow">${headLabel}</span>
      <button class="alert-popup-close" type="button" aria-label="닫기">×</button>
    </div>
    <h3 class="alert-popup-title">${alert.title}</h3>
    <small class="alert-popup-meta">${meta}</small>
    <p class="alert-popup-content">${alert.content}</p>
    <div class="alert-popup-actions">
      <button class="dismiss-btn" type="button">나중에</button>
      <button class="ack-btn" type="button">확인 처리</button>
    </div>
  `;

  const close = (apply) => {
    if (apply) {
      const a = alerts.find(x => x.id === alert.id);
      if (a) a.acknowledged = true;
      if (typeof renderAlerts === "function") renderAlerts();
    }
    node.classList.add("is-leaving");
    setTimeout(() => node.remove(), 200);
  };

  node.querySelector(".alert-popup-close").addEventListener("click", () => close(false));
  node.querySelector(".dismiss-btn").addEventListener("click", () => close(false));
  node.querySelector(".ack-btn").addEventListener("click", () => close(true));

  stack.appendChild(node);

  // INFO severity 시스템 알림은 자동 닫힘. ANNOUNCEMENT / ERROR / CRITICAL은 사용자 액션 대기.
  if (!isAnnounce && alert.severity === "INFO" && !opts.persist) {
    setTimeout(() => close(false), 6000);
  }
}

// 미확인 ANNOUNCEMENT/HIGH 알림을 로그인 직후 자동 팝업
function popUpUnseenCriticalAlerts() {
  // SQL severity 기준: ERROR / CRITICAL은 즉시 팝업, ANNOUNCEMENT는 항상 즉시 팝업
  const targets = alerts.filter(a => !a.acknowledged && (a.type === "ANNOUNCEMENT" || a.severity === "ERROR" || a.severity === "CRITICAL"));
  // 한 번에 너무 많이 띄우지 않도록 최대 3개
  targets.slice(0, 3).forEach((a, i) => {
    setTimeout(() => showAlertPopup(a), 250 * i + 400);
  });
}

const getFocus = () => robots.find(r => r.id === state.focusRobotId) || robots[0];
const getSelectedJob = () => jobs.find(j => j.id === state.selectedJobId) || jobs[0];

// ===== Auth flow =====
function showAuth(view) {
  state.authView = view;
  $$("[data-auth]").forEach(el => el.classList.toggle("active", el.dataset.auth === view));
}

function login() {
  // 로그인 화면의 역할 선택 → 사이드바 역할 선택과 동기화
  const role = $("#loginRoleSelect").value || "admin";
  // PC · 태블릿 (이 웹 와이어프레임)에서는 operator 로그인 차단 — 모바일 앱 전용
  if (role === "operator") {
    const err = $("#loginError");
    if (err) {
      err.hidden = false;
      err.textContent = "작업자(operator)는 모바일 앱에서만 로그인할 수 있습니다. PC · 태블릿에서는 admin / manager 계정으로 진입하세요.";
    }
    return;
  }
  state.loggedIn = true;
  state.view = "dashboard";
  state.stepPaletteOpen = false;
  state.currentUser.username = $("#loginUsername").value || "user01";
  state.currentUser.role = role;
  $("#roleSelect").value = role;

  $("#authShell").hidden = true;
  $("#appShell").hidden = false;
  document.body.dataset.screen = "app";
  showAuth("login");
  renderAccount();
  applyRoleVisibility();
  switchView("dashboard");
  renderAll();
  showToast(`${role} 권한으로 로그인되었습니다.`);
  popUpUnseenCriticalAlerts();
}

function logout(reason) {
  stopJob();
  state.loggedIn = false;
  state.view = "dashboard";
  state.stepPaletteOpen = false;
  $("#authShell").hidden = false;
  $("#appShell").hidden = true;
  document.body.dataset.screen = "login";
  showAuth("login");
  switchView("dashboard");
  renderStepCommandPalette();
  if (reason && reason.startsWith("unauthorized-access:")) {
    const target = reason.split(":")[1];
    const err = $("#loginError");
    if (err) {
      err.hidden = false;
      err.textContent = `권한 없는 화면(${target})에 접근하여 강제 로그아웃되었습니다. 다시 로그인하세요.`;
    }
  }
}

// ===== View routing =====
function canAccessView(viewId) {
  const view = document.getElementById(viewId);
  if (!view) return false;
  const allowed = view.dataset.role;
  if (!allowed) return true;
  return allowed.split(/\s+/).includes(state.currentUser.role);
}

// 1차 MVP 권한은 admin / manager / worker를 사용한다.
const isAdminRole = (r) => r === "admin";

function switchView(viewId) {
  const view = $("#" + viewId);
  if (!view) return;
  // 권한 검사 — 권한 없는 화면은 강제 로그아웃
  if (!canAccessView(viewId)) {
    const allowed = view.dataset.role || "—";
    showToast(`권한이 없는 화면(${viewId}, 필요 권한: ${allowed})에 접근하여 강제 로그아웃됩니다.`);
    setTimeout(() => logout(`unauthorized-access:${viewId}`), 600);
    return;
  }
  state.view = viewId;
  // body data-view: CSS에서 화면별 요소 표시 제어 (예: 상단 포커스 로봇 셀렉트는 control일 때만)
  document.body.dataset.view = viewId;
  $$(".view").forEach(v => v.classList.toggle("active", v.id === viewId));
  $$(".nav-item").forEach(n => n.classList.toggle("active", n.dataset.view === viewId));
  const meta = {
    dashboard:  ["WS-002", "메인 대시보드"],
    control:    ["WS-003", "실시간 제어"],
    "job-edit": ["WS-004", "작업 저장 / 편집"],
    "job-run":  ["WS-005", "작업 실행"],
    history:    ["WS-006", "작업 이력"],
    alerts:     ["WS-007", "알림 / 이벤트"],
    profile:    ["WS-012", "회원정보"],
    devices:    ["WS-013", "데스크톱 장치 관리"],
    mfa:        ["WS-014", "관리자 MFA"],
    sessions:   ["WS-009", "세션 관리"],
    "site-mgmt": ["WS-016", "사업장 관리"],
    "tool-io":   ["WS-019", "Tool · I/O 설정"],
    // monitoring(WS-008), agent(WS-020) — 화면 제거됨
  }[viewId];
  if (meta) {
    $("#pageEyebrow").textContent = meta[0];
    $("#pageTitle").textContent = meta[1];
  }
}

function applyRoleVisibility() {
  // 권한 없는 사이드바 항목은 완전히 숨김 (직접 진입 시도 시 switchView가 강제 로그아웃)
  const role = state.currentUser.role;
  $$("[data-role]").forEach(item => {
    // .view 섹션은 표시 여부를 active 클래스로 관리하므로 여기서 hidden 처리 X
    if (item.classList.contains("view")) return;
    const ok = item.dataset.role.split(/\s+/).includes(role);
    item.hidden = !ok;
    item.classList.remove("role-restricted");
  });
}

// ===== Renderers =====
function renderAccount() {
  $("#accountName").textContent = state.currentUser.username;
  // 역할 한국어 라벨 (admin/manager/operator → 관리자/매니저/작업자)
  const ROLE_KO = { admin: "관리자", manager: "매니저", operator: "작업자" };
  $("#accountRole").textContent = ROLE_KO[state.currentUser.role] || state.currentUser.role;
  $("#accountAvatar").textContent = state.currentUser.username.slice(0, 2).toUpperCase();
  $("#profileUsername").textContent = state.currentUser.username;
  $("#profileEmail").firstChild.nodeValue = state.currentUser.email + " ";
  $("#profileRole").textContent = state.currentUser.role;
}

function renderFleetStrip() {
  const strip = $("#fleetStrip");
  if (!strip) return;  // fleet-bar 제거 시 무시
  strip.innerHTML = robots.map(r => {
    const focused = r.id === state.focusRobotId ? " focused" : "";
    const selected = state.selectedRobotIds.includes(r.id) ? " selected" : "";
    const klass = r.mode === "SIMULATED" ? "simulated" :
                  r.mqtt === "DISCONNECTED" ? "offline" :
                  r.status === "RUNNING" ? "busy" : "";
    return `
      <button class="fleet-pill ${klass}${focused}${selected}" data-fleet="${r.id}" type="button">
        <span class="dot"></span>
        <span class="pill-name">${r.name}</span>
        <span class="pill-state">${r.status} · ${r.mqtt}</span>
      </button>
    `;
  }).join("");
}

// ===== 로봇 점검 모드 토글 (작업 실행 / 작업 저장·편집 공통) =====
// SQL 정합: operation_status enum에 MAINTENANCE 값이 없으므로 status는 STOPPED로 두고,
// "점검 중" 표시는 별도 maintenanceMode 플래그(앱 전용)로 분기.
// ON:  maintenanceMode=true, status=STOPPED, job="점검 중"
// OFF: 직전 상태로 복원 (저장된 _preMaintenanceState)
function toggleRobotMaintenance(r) {
  if (!r) return;
  if (r.maintenanceMode) {
    // OFF — 이전 상태 복원
    const prev = r._preMaintenanceState;
    r.maintenanceMode = false;
    if (prev) {
      r.status = prev.status;
      r.job = prev.job;
      delete r._preMaintenanceState;
    } else {
      r.status = "IDLE";
      r.job = "준비 완료";
    }
    showToast(`${r.name} · 점검 모드 해제`);
  } else {
    // ON — 현재 상태 백업 후 STOPPED로 전환 + maintenanceMode 플래그 ON
    r._preMaintenanceState = { status: r.status, job: r.job };
    r.maintenanceMode = true;
    r.status = "STOPPED";
    r.job = "점검 중";
    showToast(`${r.name} · 점검 모드 진입 (실행 명령 차단)`);
  }
  renderRobots();
  renderJobRun();
}

// ===== 점검 모드 OFF 시 모션/그리퍼/프리셋 차단 + 경고 팝업 =====
// 정책: 안전을 위해 실시간 제어의 모든 작동 명령은 점검 모드 ON 상태에서만 허용.
// 호출자: 동작 진입 시 가드 호출 → true 반환 시 차단(return)
function guardMaintenance(focus) {
  if (!focus) return true;
  if (focus.maintenanceMode) return false;  // 점검 모드 ON → 통과
  showMaintenanceWarning(focus);
  return true;
}
function showMaintenanceWarning(focus) {
  const stack = $("#alertPopupCenter");
  if (!stack) {
    showToast(`⚠ ${focus.name} 점검 모드를 먼저 켜야 조작할 수 있습니다`);
    return;
  }
  // 디바운스: 같은 경고 팝업이 이미 떠 있으면 새로 띄우지 않음
  if (stack.querySelector(".maintenance-warning")) return;
  const node = document.createElement("div");
  node.className = "alert-popup HIGH maintenance-warning";
  node.innerHTML = `
    <div class="alert-popup-head">
      <span class="eyebrow">🛠 점검 모드 필요</span>
      <button class="alert-popup-close" type="button" aria-label="닫기">×</button>
    </div>
    <h3 class="alert-popup-title">${focus.name}이(가) 점검 모드 OFF 상태입니다</h3>
    <small class="alert-popup-meta">실시간 제어는 안전을 위해 점검 모드 ON에서만 작동합니다</small>
    <p class="alert-popup-content">
      3D 패널 우상단 <strong>🛠 점검 모드 전환</strong> 버튼으로 ON으로 전환 후 다시 시도하세요.
    </p>
    <div class="alert-popup-actions">
      <button class="ack-btn" type="button">확인</button>
    </div>
  `;
  const close = () => { node.classList.add("is-leaving"); setTimeout(() => node.remove(), 200); };
  node.querySelector(".alert-popup-close").addEventListener("click", close);
  node.querySelector(".ack-btn").addEventListener("click", close);
  stack.appendChild(node);
  setTimeout(close, 5000);
}

// ===== 프리드라이브 활성 중 다른 동작 차단 + 경고 팝업 =====
// 호출자: 동작 진입 시 가드 호출 → true 반환 시 차단(return)
function guardFreeDrive(focus) {
  if (!focus?.freeDriveOn) return false;
  showFreeDriveWarning(focus);
  return true;
}
function showFreeDriveWarning(focus) {
  // 로봇 관련 경고 → 화면 중앙 스택
  const stack = $("#alertPopupCenter");
  if (!stack) {
    showToast(`⚠ ${focus.name} 프리드라이브 활성 중 — 다른 동작 불가`);
    return;
  }
  // 디바운스: 같은 경고 팝업이 이미 떠 있으면 새로 띄우지 않음
  if (stack.querySelector(".freedrive-warning")) return;

  const node = document.createElement("div");
  node.className = "alert-popup MEDIUM freedrive-warning";
  node.innerHTML = `
    <div class="alert-popup-head">
      <span class="eyebrow">⚠ 프리드라이브 활성 중</span>
      <button class="alert-popup-close" type="button" aria-label="닫기">×</button>
    </div>
    <h3 class="alert-popup-title">${focus.name}의 모터 락이 해제된 상태입니다</h3>
    <small class="alert-popup-meta">프리드라이브 ON 중에는 모션 명령을 받지 않습니다</small>
    <p class="alert-popup-content">
      TCP·조인트 미세 조정, 홈/준비 자세, 그리퍼 동작은 <strong>프리드라이브 OFF</strong> 후 다시 시도하세요.
    </p>
    <div class="alert-popup-actions">
      <button class="ack-btn" type="button">확인</button>
    </div>
  `;
  const close = () => { node.classList.add("is-leaving"); setTimeout(() => node.remove(), 200); };
  node.querySelector(".alert-popup-close").addEventListener("click", close);
  node.querySelector(".ack-btn").addEventListener("click", close);
  stack.appendChild(node);
  // 5초 후 자동 닫기
  setTimeout(close, 5000);
}

// ===== 누르고 있으면 연속 발동하는 헬퍼 =====
// pointerdown 시 즉시 1회 실행 + INITIAL_DELAY 후부터 REPEAT_INTERVAL마다 반복.
// pointerup/pointerleave/pointercancel 시 정지. 마우스·터치 모두 지원.
function bindHoldRepeat(selector, actionFn, opts = {}) {
  const INITIAL_DELAY = opts.initialDelay ?? 350;     // 첫 반복까지 대기 (오타 방지)
  const REPEAT_INTERVAL = opts.repeatInterval ?? 100; // 반복 간격
  document.addEventListener("pointerdown", e => {
    const btn = e.target.closest(selector);
    if (!btn || btn.disabled) return;
    if (e.pointerType === "mouse" && e.button !== 0) return; // 좌클릭만
    e.preventDefault();

    // 1회 즉시 실행 (탭 동작)
    actionFn(btn, { isFirst: true });

    let initialTimer = null;
    let intervalId   = null;
    const stop = () => {
      if (initialTimer) clearTimeout(initialTimer);
      if (intervalId)   clearInterval(intervalId);
      initialTimer = intervalId = null;
      btn.removeEventListener("pointerup", stop);
      btn.removeEventListener("pointercancel", stop);
      btn.removeEventListener("pointerleave", stop);
      window.removeEventListener("pointerup", stop);
      window.removeEventListener("blur", stop);
    };
    initialTimer = setTimeout(() => {
      intervalId = setInterval(() => actionFn(btn, { isFirst: false }), REPEAT_INTERVAL);
    }, INITIAL_DELAY);

    btn.addEventListener("pointerup", stop);
    btn.addEventListener("pointercancel", stop);
    btn.addEventListener("pointerleave", stop);
    window.addEventListener("pointerup", stop);  // 버튼 밖에서 손 떼도 정지
    window.addEventListener("blur", stop);       // 창 포커스 잃으면 정지 (안전)
  });
}

// ===== 빠른실행 탭 — 사용자가 변경 가능한 quick action 카드 렌더 =====
// state.quickActions 배열 기준. 편집 모드 ON: 각 카드에 − / 마지막에 + 카드.
// 기본 6개(홈/준비/현재 위치 저장/그리퍼 열기·닫기/프리드라이브) + 사용자 추가 카드(현재 TCP 캡처).
function renderQuickActions(focus) {
  const grid = $("#quickActionGrid");
  if (!grid) return;
  // 첫 진입 시 기본 세트 복사
  if (!Array.isArray(state.quickActions)) {
    state.quickActions = DEFAULT_QUICK_ACTIONS.map(qa => ({ ...qa }));
  }
  const editMode = !!state.quickActionEditMode;

  // 편집 토글 버튼 라벨
  const toggleBtn = $("#quickActionEditToggleBtn");
  if (toggleBtn) {
    toggleBtn.textContent = editMode ? "✓ 완료" : "✎ 프리셋 변경";
    toggleBtn.classList.toggle("is-editing", editMode);
  }

  let html = state.quickActions.map(qa => {
    let { icon, title, desc } = qa;
    let extraClass = "";
    // 프리드라이브 토글은 현재 상태에 따라 라벨/아이콘이 동적
    if (qa.kind === "freedrive-toggle") {
      const on = !!focus?.freeDriveOn;
      icon  = on ? "🔓" : "🔒";
      title = on ? "프리드라이브 OFF" : "프리드라이브 ON";
      desc  = on ? "현재 ON · 손으로 이동 가능 — 클릭 시 OFF" : "현재 OFF · 모터 락 — 클릭 시 ON";
      extraClass = " quick-action-toggle" + (on ? " is-on" : "");
    }
    const removeBtn = editMode
      ? `<span class="qa-remove" data-remove-quick="${qa.id}" aria-label="제거">−</span>`
      : "";
    return `
      <button class="quick-action-btn${extraClass}${editMode ? " editing" : ""}"
              type="button" data-quick="${qa.kind}" data-quick-id="${qa.id}">
        ${removeBtn}
        <span class="quick-action-icon">${icon}</span>
        <strong>${title}</strong>
        <small>${desc}</small>
      </button>
    `;
  }).join("");

  if (editMode) {
    html += `
      <button type="button" class="preset-add-card" id="quickActionAddBtn">
        <span class="preset-add-icon">+</span>
        <strong>현재 위치 저장</strong>
        <small>지금 TCP·조인트 위치를 카드로 추가</small>
      </button>
    `;
  }
  grid.innerHTML = html;
}

// ===== 실시간 제어 — 조인트 탭 렌더 (J1~J6 위→아래 6 행, ±0.1°) =====
function renderJointTab(focus) {
  const grid = $("#jointControlGrid");
  if (!grid) return;
  // TCP 탭과 동일한 단일 컬럼 스택. 표시: 항상 소수점 1자리 ("12.0°")
  const fmt = (v) => (Number(v ?? 0)).toFixed(1);
  const buildRow = (i) => `
      <div class="axis-row">
        <button class="axis-btn" type="button" data-joint-jog="${i}-" aria-label="J${i+1} -0.1도">−</button>
        <div class="axis-circle">
          <div class="axis-circle-value" id="jointValue${i}">${fmt(focus.joints[i])}°</div>
          <div class="axis-circle-label">J${i+1}</div>
        </div>
        <button class="axis-btn" type="button" data-joint-jog="${i}+" aria-label="J${i+1} +0.1도">+</button>
      </div>`;
  grid.innerHTML = [0, 1, 2, 3, 4, 5].map(buildRow).join("");
}

// ===== 상단 power 버튼 — 선택 로봇 통신 연결/해제 =====
// 규칙 (mqtt = CONNECTED/DISCONNECTED 두 상태만 존재. SIMULATED 모드도 동일하게 토글):
//  - 미선택 → 비활성
//  - 선택된 로봇이 모두 CONNECTED → "연결 해제" 활성
//  - 선택된 로봇이 모두 DISCONNECTED → "연결" 활성
//  - 혼재 → 비활성
function getSelectedConnectionMode() {
  const selected = robots.filter(r => state.selectedRobotIds.includes(r.id));
  if (selected.length === 0) return { mode: "none", canToggle: false };
  const states = new Set(selected.map(r => r.mqtt));
  if (states.size > 1) return { mode: "mixed", canToggle: false };
  const only = [...states][0];
  if (only === "CONNECTED")    return { mode: "connected",    canToggle: true, next: "disconnect" };
  if (only === "DISCONNECTED") return { mode: "disconnected", canToggle: true, next: "connect" };
  return { mode: "other", canToggle: false };  // 예외 방어용 (정상 데이터엔 미발생)
}

function renderPowerBtn() {
  const btn = $("#powerBtn");
  const label = $("#powerBtnLabel");
  if (!btn || !label) return;
  const info = getSelectedConnectionMode();
  btn.classList.remove("power-btn--connect", "power-btn--disconnect");

  if (!info.canToggle) {
    btn.disabled = true;
    if (info.mode === "none")          { label.textContent = "연결";       btn.title = "로봇을 먼저 선택하세요"; }
    else if (info.mode === "mixed")    { label.textContent = "연결 혼재"; btn.title = "선택한 로봇의 통신 상태가 혼재되어 있습니다 (모두 같은 상태일 때만 가능)"; }
    else                               { label.textContent = "연결";       btn.title = "선택한 로봇은 통신 연결/해제 대상이 아닙니다"; }
    return;
  }

  btn.disabled = false;
  if (info.next === "disconnect") {
    label.textContent = "연결 해제";
    btn.classList.add("power-btn--disconnect");
    btn.title = `선택한 ${state.selectedRobotIds.length}대 통신 연결을 해제합니다`;
  } else {
    label.textContent = "연결";
    btn.classList.add("power-btn--connect");
    btn.title = `선택한 ${state.selectedRobotIds.length}대 통신을 연결합니다`;
  }
}

function togglePowerForSelected() {
  const info = getSelectedConnectionMode();
  if (!info.canToggle) return;

  const failures = [];   // 전원 OFF 등으로 연결 실패한 로봇
  const succeeded = [];

  state.selectedRobotIds.forEach(id => {
    const r = robots.find(x => x.id === id);
    if (!r) return;
    if (info.next === "connect") {
      // 전원 OFF면 연결 시도 실패 — mqtt 상태 변경 X
      if (r.poweredOn === false) {
        failures.push(r);
        return;
      }
      r.mqtt = "CONNECTED";
      // 연결 시 status는 IDLE로 (SQL operation_status enum에 OFFLINE 값 없음 → mqtt로 표현)
      if (r.status !== "ERROR" && r.status !== "RUNNING") r.status = "IDLE";
      if (!r.job || r.job === "연결 끊김") r.job = "준비 완료";
      succeeded.push(r);
    } else {
      // 통신 끊김은 connection_status=false로 표현, operation_status는 그대로
      r.mqtt = "DISCONNECTED";
      r.status = "IDLE";
      r.job = "연결 끊김";
      succeeded.push(r);
    }
  });

  renderRobots();
  renderFleetStrip();

  if (failures.length > 0) {
    showConnectFailurePopup(failures, succeeded.length, info.next);
  } else {
    showToast(`선택한 ${succeeded.length}대 통신 ${info.next === "connect" ? "연결" : "해제"} 명령 전송`);
  }
}

// 전원 OFF로 연결 실패한 로봇 목록 — 로봇 관련이므로 화면 중앙
function showConnectFailurePopup(failures, succeededCount, mode) {
  const stack = $("#alertPopupCenter");
  if (!stack) {
    // 폴백: alert popup 인프라 없으면 toast로 요약
    showToast(`${failures.length}대 연결 실패: 전원 OFF (${failures.map(r => r.name).join(", ")})`);
    return;
  }
  const node = document.createElement("div");
  node.className = "alert-popup HIGH connect-fail-popup";
  node.innerHTML = `
    <div class="alert-popup-head">
      <span class="eyebrow">⚠ 연결 실패</span>
      <button class="alert-popup-close" type="button" aria-label="닫기">×</button>
    </div>
    <h3 class="alert-popup-title">${failures.length}대 ${mode === "connect" ? "연결" : "해제"} 실패</h3>
    <small class="alert-popup-meta">
      ${succeededCount > 0 ? `${succeededCount}대는 정상 처리됨` : "정상 처리된 로봇 없음"}
    </small>
    <ul class="connect-fail-list">
      ${failures.map(r => `
        <li>
          <strong>${r.name}</strong>
          <span>해당 로봇은 전원이 꺼져있습니다</span>
        </li>
      `).join("")}
    </ul>
    <div class="alert-popup-actions">
      <button class="ack-btn" type="button">확인</button>
    </div>
  `;
  const close = () => { node.classList.add("is-leaving"); setTimeout(() => node.remove(), 200); };
  node.querySelector(".alert-popup-close").addEventListener("click", close);
  node.querySelector(".ack-btn").addEventListener("click", close);
  stack.appendChild(node);
}

// ===== 권한별 가시 로봇/로그 헬퍼 =====
// admin: 사이트 전체 / manager: 본인이 속한 그룹 / operator: 전체 (기존 동작 유지)
function getCurrentMember() {
  const u = state.currentUser?.username;
  return siteInfo.members.find(m => m.username === u) || null;
}

function getVisibleRobots() {
  const role = state.currentUser?.role;
  if (role !== "manager") return robots;          // admin/worker는 전체
  const me = getCurrentMember();
  if (!me?.groupId) return robots;                // 그룹 미배정 manager는 전체 (정책에 따라 [] 도 가능)
  return robots.filter(r => r.groupId === me.groupId);
}

function renderRobotCards(visibleRobots) {
  const grid = $("#robotCardGrid");
  if (!grid) return;
  const role = state.currentUser?.role;
  const me = getCurrentMember();
  // 패널 헤더 라벨 (전체 사이트 vs 그룹명)
  const scopeLabel = $("#fleetScopeLabel");
  if (scopeLabel) {
    scopeLabel.textContent = role === "manager" && me?.groupName
      ? `${me.groupName} 그룹`
      : "전체 사이트";
  }

  // === 카드 상태 분류 ===
  // normal  : 정상 (mqtt=CONNECTED, status가 RUNNING/IDLE/PAUSED/MAINTENANCE)
  // error   : 오류 (status=ERROR) — 무조건 최상단 정렬
  // broken  : 고장 (poweredOn=false) — X 표시, 사용 불가
  // offline : 오프라인 (mqtt=DISCONNECTED 또는 status=OFFLINE) — 회색
  // 우선순위: 고장 > 오류 > 오프라인 > 정상
  const states = visibleRobots.map(r => ({ r, s: getRobotCardState(r) }));

  // 통계 — 전체 / 정상 / 오류 / 고장 / 오프라인
  const counts = {
    total:   states.length,
    normal:  states.filter(x => x.s === "normal").length,
    error:   states.filter(x => x.s === "error").length,
    broken:  states.filter(x => x.s === "broken").length,
    offline: states.filter(x => x.s === "offline").length,
  };
  const setChipNum = (sel, n) => { const el = $(sel); if (el) el.textContent = n; };
  setChipNum("#statFleetTotal",   counts.total);
  setChipNum("#statFleetNormal",  counts.normal);
  setChipNum("#statFleetError",   counts.error);
  setChipNum("#statFleetBroken",  counts.broken);
  setChipNum("#statFleetOffline", counts.offline);

  if (!visibleRobots.length) {
    grid.innerHTML = "";
    $("#fleetEmptyHint")?.style.setProperty("display", "block");
    return;
  }
  $("#fleetEmptyHint")?.style.setProperty("display", "none");

  // 정렬 — 오류(error) 무조건 최상단, 그 외 (정상→오프라인→고장 순서로 자연 노출)
  const ORDER = { error: 0, normal: 1, offline: 2, broken: 3 };
  const sorted = states.slice().sort((a, b) => ORDER[a.s] - ORDER[b.s]);

  grid.innerHTML = sorted.map(({ r, s }) => {
    const checked = state.selectedRobotIds.includes(r.id);
    const isRunning = r.status === "RUNNING";
    const isSim = r.mode === "SIMULATED";
    // 카드 하단 부속 텍스트 — 상태별 라벨
    const subText =
      s === "broken"  ? "고장 — 사용 불가" :
      s === "offline" ? "오프라인 — 통신 끊김" :
      s === "error"   ? (r.job || "오류 발생") :
                        (r.job || "준비 완료");
    return `
      <div class="robot-card state-${s}${checked ? " selected" : ""}"
           data-robot-card="${r.id}">
        ${s === "broken" ? `<span class="broken-x" aria-hidden="true"></span>` : ""}
        <div class="card-main">
          <strong class="card-title">${r.name}${isSim ? ` <span class="sim-badge">가상</span>` : ""}</strong>
          <span class="card-sub">${subText}</span>
        </div>
        <div class="card-actions">
          <button type="button" class="card-stop-btn${isRunning ? " active" : ""}"
                  data-stop-robot="${r.id}" ${isRunning ? "" : "disabled"}
                  title="${isRunning ? `${r.name} 정지` : "작업 중이 아닙니다"}"
                  aria-label="단일 로봇 정지">■</button>
          <button type="button" class="card-goto-btn" data-goto-robot="${r.id}"
                  title="${r.name} 상세 보기" aria-label="상세 보기">→</button>
        </div>
      </div>
    `;
  }).join("");
}

// 로봇 카드 상태 분류 — 색상/X 표시/통계 모두 이 결과를 사용
// SQL: connection_status BOOLEAN(=mqtt) + operation_status enum(=status) + poweredOn(앱 전용)을 조합
function getRobotCardState(r) {
  if (r.poweredOn === false)        return "broken";
  if (r.status === "ERROR")         return "error";
  if (r.mqtt === "DISCONNECTED")    return "offline";
  return "normal";
}

// 대시보드 로그 박스 — admin은 전체, manager는 자기 그룹 + 사이트 전역(groupId="")
function renderDashboardLogs() {
  const list = $("#dashboardLogList");
  if (!list) return;
  const role = state.currentUser?.role;
  if (role !== "admin" && role !== "manager") {
    list.innerHTML = "";
    return;
  }
  const me = getCurrentMember();
  let scoped = dashboardLogs;
  if (role === "manager" && me?.groupId) {
    scoped = dashboardLogs.filter(l => l.groupId === me.groupId || l.groupId === "");
  }
  // 최신순 정렬
  scoped = scoped.slice().sort((a, b) => (a.time < b.time ? 1 : -1));
  // 안 읽은 수는 권한 범위 내 전체에서 카운트, 표시는 최근 8개로 자름
  const unreadCount = scoped.filter(l => !l.read).length;
  const filtered = scoped.slice(0, 8);

  // 스코프 라벨
  const scope = $("#dashLogScope");
  if (scope) scope.textContent = (role === "manager" && me?.groupName) ? `${me.groupName} + 사이트` : "전체 사이트";

  // 안 읽은 로그 / 전체 표시 칩 갱신
  const unreadEl = $("#statLogUnread"); if (unreadEl) unreadEl.textContent = unreadCount;
  const totalEl  = $("#statLogTotal");  if (totalEl)  totalEl.textContent  = scoped.length;
  // 안 읽은 0건이면 칩 색 톤다운
  const unreadChip = unreadEl?.closest(".stat-chip");
  if (unreadChip) unreadChip.classList.toggle("zero", unreadCount === 0);

  if (!filtered.length) {
    list.innerHTML = `<small style="color:var(--muted)">표시할 알림이 없습니다.</small>`;
    return;
  }
  // 사이트 역할(actor) 한국어 라벨
  const ROLE_LABEL = { admin: "관리자", manager: "매니저", operator: "작업자" };
  list.innerHTML = filtered.map(l => `
    <div class="log-item severity-${(l.severity || "low").toLowerCase()}${l.read ? " is-read" : ""}">
      <span class="log-action" title="${l.action}">${labelAction(l.action)}</span>
      <div class="log-body">
        <div class="log-msg">${l.read ? "" : "<span class=\"unread-dot\" aria-label=\"안 읽음\"></span>"}${l.message}</div>
        <div class="log-meta">${l.time} · ${l.actor} (${ROLE_LABEL[l.actorRole] || l.actorRole})${l.robotId ? ` · ${l.robotId}` : ""}</div>
      </div>
      <span class="status-pill ${severityClass(l.severity)}">${labelSeverity(l.severity)}</span>
    </div>
  `).join("");
}

function renderRobots() {
  const focus = getFocus();
  // 상단 topbar 좌측 — 실시간 제어 탭의 포커스 로봇 셀렉트
  const topFocusSel = $("#topFocusRobotSelect");
  if (topFocusSel) {
    topFocusSel.innerHTML = robots.map(r =>
      `<option value="${r.id}" ${r.id === state.focusRobotId ? "selected" : ""}>${r.name}</option>`
    ).join("");
  }
  // (구) focusRobotSelect — 상단에서 제거됨, 다른 화면이 같은 ID 재사용 시 대비
  const focusSelect = $("#focusRobotSelect");
  if (focusSelect) {
    focusSelect.innerHTML = robots.map(r =>
      `<option value="${r.id}" ${r.id === state.focusRobotId ? "selected" : ""}>${r.name}</option>`
    ).join("");
  }

  // 대시보드 통계는 패널 헤더 칩에서 표시 (renderRobotCards에서 처리).
  // metric-grid 카드 5개는 제거됨 → ID 참조 정리, 다른 화면이 같은 ID를 재사용할 경우 대비 옵셔널.
  const visibleRobots = getVisibleRobots();
  const m1 = $("#metricFleet");      if (m1) m1.textContent = `${visibleRobots.length} devices`;
  const onlineCount = visibleRobots.filter(r => r.mqtt === "CONNECTED").length;
  const m2 = $("#metricFleetSub");   if (m2) m2.textContent = `${onlineCount} online · ${visibleRobots.length - onlineCount} offline`;
  const m3 = $("#metricGripper");    if (m3) m3.textContent = focus.gripper.state === "—" ? "—" : `${focus.gripper.state} ${focus.gripper.angle}mm`;
  const m4 = $("#activeJobName");    if (m4) m4.textContent = focus.job;
  const m5 = $("#metricMqtt");       if (m5) m5.textContent = focus.mqtt;

  // Dashboard fleet — 로봇 카드 그리드 (manager는 자기 그룹만, admin은 전체)
  renderRobotCards(visibleRobots);

  // 운영 활동 로그 박스 (admin/manager 전용)
  renderDashboardLogs();

  // 상단 power 버튼 — 선택 로봇의 통신 상태에 따라 연결/해제/비활성 갱신
  renderPowerBtn();

  // Dashboard alerts (대시보드에서 제거됨 — 다른 화면이 dashAlertList를 다시 추가할 경우 대비)
  const dashAlerts = $("#dashAlertList");
  if (dashAlerts) {
    dashAlerts.innerHTML = alerts.slice(0, 3).map(a =>
      `<div class="data-item row">
         <div><strong>${a.title}</strong><br><small>${a.time} · ${a.code}</small></div>
         <span class="status-pill ${severityClass(a.severity)}">${a.severity}</span>
       </div>`
    ).join("");
  }

  // Control - rail (실시간 제어의 robot rail 패널 제거됨 → element 없으면 스킵)
  const railEl = $("#controlRobotRail");
  if (railEl) railEl.innerHTML = robots.map(r => `
    <button class="rail-item${r.id === state.focusRobotId ? " active" : ""}${r.mqtt === "DISCONNECTED" ? " disabled" : ""}" type="button" data-focus-robot="${r.id}">
      <strong>${r.name}</strong>
      <small>${r.status} · ${r.mqtt}</small>
    </button>
  `).join("");

  // Control - 헤더 (3D 패널 헤더의 로봇명 + 모드 배지)
  const focusTitle = $("#focusRobotTitle"); if (focusTitle) focusTitle.textContent = focus.name;
  const focusMode  = $("#focusModeBadge");  if (focusMode)  focusMode.textContent  = labelMode(focus.mode);
  // Control - 점검 모드 토글 버튼 (3D 패널 헤더, 스피드 pill 좌측)
  const ctrlMBtn = $("#controlMaintenanceBtn");
  if (ctrlMBtn) {
    const on = !!focus?.maintenanceMode;
    ctrlMBtn.classList.toggle("is-on", on);
    ctrlMBtn.textContent = on ? "🛠 점검 모드 해제" : "🛠 점검 모드 전환";
    ctrlMBtn.disabled = !focus;
  }
  // Control - 점검 모드 OFF면 시각적 dim (control view에 클래스 토글)
  const ctrlView = $("#control");
  if (ctrlView) ctrlView.classList.toggle("maintenance-off", !focus?.maintenanceMode);

  // (구) status panel — 제거됨, 다른 화면이 같은 ID 재사용 시 대비
  const statusList = $("#focusStatusList");
  if (statusList) {
    statusList.innerHTML = [
      ["로봇",      labelStatus(focus.status)],
      ["MQTT",     labelMqtt(focus.mqtt)],
      ["모드",      labelMode(focus.mode)],
      ["현재 작업", focus.job],
      ["TCP",      `X ${focus.tcp.x} · Y ${focus.tcp.y} · Z ${focus.tcp.z}`],
      ["회전",      `RX ${focus.tcp.rx}° · RY ${focus.tcp.ry}° · RZ ${focus.tcp.rz}°`],
      ["그리퍼",    `${focus.gripper.state} ${focus.gripper.angle}mm`],
    ].map(([t, v]) => `<div class="status-row"><strong>${t}</strong><small>${v}</small></div>`).join("");
  }

  // TCP 탭 — X/Y/Z + RX/RY/RZ 원형 디스플레이 갱신
  const ax = $("#axisValueX");  if (ax)  ax.textContent  = focus.tcp.x;
  const ay = $("#axisValueY");  if (ay)  ay.textContent  = focus.tcp.y;
  const az = $("#axisValueZ");  if (az)  az.textContent  = focus.tcp.z;
  const arx = $("#axisValueRX"); if (arx) arx.textContent = `${focus.tcp.rx}°`;
  const ary = $("#axisValueRY"); if (ary) ary.textContent = `${focus.tcp.ry}°`;
  const arz = $("#axisValueRZ"); if (arz) arz.textContent = `${focus.tcp.rz}°`;

  // 조인트 탭 — J1~J6 미세 조정 (단일 컬럼 6 행)
  renderJointTab(focus);

  // 빠른 실행 탭 — 카드 동적 렌더 (편집 모드, 프리드라이브 상태 자동 동기화 포함)
  renderQuickActions(focus);

  // (구) jointGrid — 3D 미리보기 하단 표시 제거됨, 호환 가드
  const jg = $("#jointGrid");
  if (jg) jg.innerHTML = focus.joints.map((deg, i) =>
    `<div class="joint-cell"><strong>J${i+1}</strong><span>${deg}°</span></div>`
  ).join("");

  // Control - batch summary (실시간 제어의 일괄 제어 패널 제거됨 → element 없을 때 무시)
  const batchSummary = $("#batchSummary");
  if (batchSummary) {
    batchSummary.innerHTML = state.selectedRobotIds.length
      ? state.selectedRobotIds.map(id => {
          const r = robots.find(x => x.id === id);
          return r ? `<span class="batch-chip">${r.name}</span>` : "";
        }).join("")
      : `<small style="color:var(--muted)">선택된 로봇이 없습니다.</small>`;
  }

  if (typeof renderStatusBar === "function") renderStatusBar();
}

// SQL severity → CSS status-pill 보조 클래스
function severityClass(s) {
  if (s === "CRITICAL" || s === "ERROR") return "error";
  if (s === "WARN") return "warning";
  return "";  // INFO 및 그 외
}

// ===== WS-004 단계 순서 변경 (드래그앤드롭) =====
// fromIdx: 드래그 시작 인덱스, toIdx: 삽입할 위치(0..length).
// step.id를 1부터 재할당해 stepOrder 의미를 유지 (ERD: jobSteps.stepOrder UNIQUE in jobId).
function reorderJobSteps(fromIdx, toIdx) {
  const job = getSelectedJob();
  if (!job) return;
  if (fromIdx === toIdx || fromIdx === toIdx - 1) return;
  const arr = job.steps;
  const [moving] = arr.splice(fromIdx, 1);
  // splice 이후 toIdx가 fromIdx보다 컸다면 한 칸 당겨짐
  const adjustedTo = toIdx > fromIdx ? toIdx - 1 : toIdx;
  arr.splice(adjustedTo, 0, moving);
  // step.id 재할당 (mock — 실제 백엔드는 PATCH /jobs/{id}/steps/reorder로 stepOrder만 갱신)
  arr.forEach((s, i) => { s.id = i + 1; });
  // 선택 단계도 새 id로 추적
  state.selectedStepId = moving.id;
  renderJobEdit();
  renderJobEditList();
  renderJobRun();
  showToast(`단계 순서 변경됨 — 실제 API: PATCH /jobs/${job.id}/steps/reorder`);
}

// ===== WS-004 Job list (left/top panel) =====
function visibleJobsForCurrentUser() {
  const role = state.currentUser.role;
  const me = state.currentUser.username;
  return isAdminRole(role) ? [...jobs] : jobs.filter(j => j.ownerUsername === me);
}

function renderJobEditList() {
  const isadmin = isAdminRole(state.currentUser.role);
  const me = state.currentUser.username;
  const eyebrow = $("#jobListEyebrow");
  const title   = $("#jobListTitle");
  const note    = $("#jobListNote");
  const listEl  = $("#jobEditList");
  if (!listEl) return;

  // 헤더 텍스트
  if (eyebrow) eyebrow.textContent = isadmin ? "관리자 — 전체 작업" : "내 작업 목록";
  if (title)   title.textContent   = isadmin ? "전체 작업" : `${me}님이 저장한 작업`;
  if (note)    note.textContent    = "각 작업은 로봇에 연결되어 있습니다. 그룹·로봇 필터로 좁혀보세요.";

  // 그룹 필터 옵션 — 항상 전체 + 사이트 그룹 목록
  const groupSel = $("#jobGroupFilter");
  if (groupSel) {
    const cur = state.jobGroupFilter || "";
    groupSel.innerHTML =
      `<option value="">전체 그룹</option>` +
      siteInfo.groups.map(g => `<option value="${g.id}" ${cur === g.id ? "selected" : ""}>${g.name}</option>`).join("");
  }

  // 로봇 필터 옵션 — 그룹 선택에 따라 후보 좁아짐 (그룹 미선택 시 전체 로봇)
  const robotSel = $("#jobRobotFilter");
  if (robotSel) {
    const cur = state.jobRobotFilter || "";
    const candidateRobots = state.jobGroupFilter
      ? robots.filter(r => r.groupId === state.jobGroupFilter)
      : robots;
    // 그룹이 바뀌어서 현재 선택된 로봇이 후보에 없으면 자동 reset
    if (cur && !candidateRobots.some(r => r.id === cur)) {
      state.jobRobotFilter = "";
    }
    const curApplied = state.jobRobotFilter || "";
    robotSel.innerHTML =
      `<option value="">전체 로봇</option>` +
      candidateRobots.map(r => `<option value="${r.id}" ${curApplied === r.id ? "selected" : ""}>${r.name}</option>`).join("");
  }

  // 작업 필터링: 권한(소유) → 그룹 → 로봇 순서 적용
  let list = isadmin ? [...jobs] : jobs.filter(j => j.ownerUsername === me);
  if (state.jobGroupFilter) {
    const robotIdsInGroup = new Set(robots.filter(r => r.groupId === state.jobGroupFilter).map(r => r.id));
    list = list.filter(j => j.robotId && robotIdsInGroup.has(j.robotId));
  }
  if (state.jobRobotFilter) {
    list = list.filter(j => j.robotId === state.jobRobotFilter);
  }

  $("#jobListCount").textContent = `${list.length}건`;

  if (list.length === 0) {
    listEl.innerHTML = `<p class="panel-note empty">조건에 해당하는 작업이 없습니다. 필터를 바꾸거나 우측에서 새 작업을 작성하세요.</p>`;
    return;
  }

  // 단일 평면 리스트 — 카드에 로봇·그룹 정보 노출
  listEl.innerHTML = `<div class="job-owner-rows">${list.map(j => jobCardHtml(j, isadmin)).join("")}</div>`;
}

function jobCardHtml(j, withDelete) {
  const sel = j.id === state.selectedJobId ? " selected" : "";
  const robot = robots.find(r => r.id === j.robotId);
  const group = robot ? siteInfo.groups.find(g => g.id === robot.groupId) : null;
  const robotInfo = robot
    ? `🤖 ${robot.name}${group ? ` · ${group.name}` : ""}`
    : `🤖 (로봇 미지정)`;
  const del = withDelete
    ? `<button class="job-card-delete" data-admin-delete-job="${j.id}" title="관리자 삭제" aria-label="작업 삭제">×</button>`
    : "";
  return `
    <div class="job-edit-card${sel}" data-edit-job="${j.id}">
      <div class="job-card-info">
        <strong>${j.name}</strong>
        <small>${robotInfo} · ${j.steps.length}단계 · ${j.ownerUsername} · ${j.updatedAt}</small>
      </div>
      ${del}
    </div>
  `;
}

// ===== WS-004 Job edit =====
function renderJobEdit() {
  const visible = visibleJobsForCurrentUser();
  // 현재 선택 작업이 권한 범위 밖이면 첫 번째 가시 작업으로 보정
  if (!visible.find(j => j.id === state.selectedJobId)) {
    state.selectedJobId = visible[0]?.id || null;
    state.selectedStepId = 1;
  }
  const job = getSelectedJob();
  if (!job) {
    state.stepPaletteOpen = false;
    $("#jobName").value = "";
    $("#jobDesc").value = "";
    $("#jobStepList").innerHTML = `<p class="panel-note">선택된 작업이 없습니다.</p>`;
    $("#selectedStepTitle").textContent = "—";
    $("#jobJointGrid").innerHTML = "";
    renderStepCommandPalette();
    return;
  }
  $("#jobName").value = job.name;
  $("#jobDesc").value = job.desc;
  $("#jobStepList").innerHTML = job.steps.map((s, idx) => `
    <div class="step-item${s.id === state.selectedStepId ? " selected" : ""}" data-step-id="${s.id}" data-step-index="${idx}" draggable="true">
      <span class="step-drag-handle" aria-label="순서 변경 핸들" title="드래그하여 순서 변경">⋮⋮</span>
      <div class="step-item-info">
        <strong>${s.id}. ${s.type}</strong>
        <small>X ${s.posX} · Y ${s.posY} · Z ${s.posZ}</small>
      </div>
    </div>
  `).join("");
  renderStepCommandPalette();

  const step = job.steps.find(s => s.id === state.selectedStepId) || job.steps[0];
  if (step) {
    $("#selectedStepTitle").textContent = `단계 ${step.id} — ${step.type}`;
    $$('[data-coord]').forEach(input => {
      const key = input.dataset.coord;
      if (key in step) input.value = step[key];
    });
    $("#jobJointGrid").innerHTML = step.joints.map((deg, i) =>
      `<div class="joint-cell"><strong>J${i+1}</strong><input type="number" value="${deg}" data-joint-idx="${i}"></div>`
    ).join("");
  }
}

function renderStepCommandPalette() {
  const palette = $("#stepCommandPalette");
  const grid = $("#stepCommandGrid");
  if (!palette || !grid) return;
  palette.hidden = !state.stepPaletteOpen;
  grid.innerHTML = stepCommands.map(cmd => `
    <button class="step-command-card" data-add-step-type="${cmd.type}">
      <span class="step-command-icon">${cmd.icon}</span>
      <strong>${cmd.label}</strong>
      <small>${cmd.hint}</small>
    </button>
  `).join("");
}

function addJobStep(commandType) {
  const job = getSelectedJob();
  if (!job) { showToast("작업을 먼저 선택하세요."); return; }
  const command = stepCommands.find(c => c.type === commandType) || stepCommands.find(c => c.type === "MOVE");
  const newId = job.steps.length ? Math.max(...job.steps.map(s => s.id)) + 1 : 1;
  const [posX, posY, posZ] = command.pos;
  const [rotX, rotY, rotZ] = command.rot;
  job.steps.push({
    id: newId,
    type: command.type,
    posX, posY, posZ,
    rotX, rotY, rotZ,
    gripAction: command.gripAction,
    joints: [...command.joints],
  });
  state.selectedStepId = newId;
  state.stepPaletteOpen = false;
  renderJobEdit();
  renderJobEditList();
  renderJobRun();
  showToast(`${command.label} 단계 ${newId} 추가됨.`);
}

function saveSelectedStep() {
  const job = getSelectedJob();
  if (!job) { showToast("작업을 먼저 선택하세요."); return; }
  const step = job.steps.find(s => s.id === state.selectedStepId);
  if (!step) { showToast("저장할 단계를 선택하세요."); return; }

  $$('[data-coord]').forEach(input => {
    const key = input.dataset.coord;
    if (!(key in step)) return;
    step[key] = input.type === "number" ? Number(input.value || 0) : input.value;
  });
  step.joints = $$('[data-joint-idx]')
    .sort((a, b) => Number(a.dataset.jointIdx) - Number(b.dataset.jointIdx))
    .map(input => Number(input.value || 0));

  renderJobEdit();
  renderJobEditList();
  renderJobRun();
  showToast(`단계 ${step.id} 좌표가 반영되었습니다.`);
}

// ===== WS-005 Job run =====
// dropdown 사용 중 innerHTML 재생성으로 닫히는 문제 방지용 캐시
let _runGroupOptionsCache = "";
let _runRobotOptionsCache = "";

function renderJobRun() {
  // STEP 1 — 사업장 전체 작업 (소유자 무관). 작업 실행은 어떤 작업이든 가능 → 자기 소유 필터 없음.
  // (작업 저장/편집 화면은 본인 소유만 보이는 것과 별개 정책)
  const visibleJobs = [...jobs];
  // 자동 선택 없음 — 사용자가 직접 선택. 다만 이전 선택이 사라진 경우만 빈 상태로 초기화.
  if (state.selectedJobId && !visibleJobs.find(j => j.id === state.selectedJobId)) {
    state.selectedJobId = null;
  }
  const listEl = $("#jobRunList");
  if (listEl) {
    listEl.innerHTML = visibleJobs.length
      ? visibleJobs.map(j => {
          const r = robots.find(x => x.id === j.robotId);
          return `
            <div class="job-list-item${j.id === state.selectedJobId ? " selected" : ""}" data-run-job="${j.id}">
              <strong>${j.name}</strong>
              <small>🤖 ${r?.name || "(로봇 미지정)"} · ${j.steps.length}단계 · ${j.ownerUsername}</small>
            </div>`;
        }).join("")
      : `<p class="panel-note">사업장에 등록된 작업이 없습니다.</p>`;
  }

  // STEP 2 — 그룹 셀렉트 (권한별 가시 로봇 기준으로 그룹 후보 추출)
  const visibleRobots = getVisibleRobots ? getVisibleRobots() : robots;
  const visibleGroupIds = [...new Set(visibleRobots.map(r => r.groupId).filter(Boolean))];
  const visibleGroups = siteInfo.groups.filter(g => visibleGroupIds.includes(g.id));

  const groupSel = $("#runGroupSelect");
  if (groupSel) {
    // 옵션 시그니처가 바뀌었을 때만 innerHTML 재생성 (dropdown 인터럽션 방지)
    const groupSig = visibleGroups.map(g => g.id + ":" + g.name).join("|");
    if (groupSig !== _runGroupOptionsCache) {
      groupSel.innerHTML =
        `<option value="">전체 그룹</option>` +
        visibleGroups.map(g => `<option value="${g.id}">${g.name}</option>`).join("");
      _runGroupOptionsCache = groupSig;
    }
    // 선택만 동기화 (innerHTML 건드리지 않고 .value 속성만)
    const targetGroup = state.runGroupFilter || "";
    if (groupSel.value !== targetGroup) groupSel.value = targetGroup;
  }

  // STEP 2 — 로봇 셀렉트 (그룹 필터 적용 후 후보)
  const candidateRobots = state.runGroupFilter
    ? visibleRobots.filter(r => r.groupId === state.runGroupFilter)
    : visibleRobots;
  // 자동 선택 없음 — 사용자가 STEP 2에서 직접 로봇을 선택해야 함.
  // 단, 그룹 필터 변경 등으로 기존 선택이 후보에서 사라진 경우만 빈 상태로 초기화.
  const selectedJob = visibleJobs.find(j => j.id === state.selectedJobId);
  if (state.runRobotId && !candidateRobots.some(r => r.id === state.runRobotId)) {
    state.runRobotId = "";
  }
  const robotSel = $("#runRobotSelect");
  if (robotSel) {
    // 옵션 시그니처(후보 ID + 점검 상태)가 바뀌었을 때만 재생성
    const robotSig = candidateRobots.map(r => r.id + (r.maintenanceMode ? ":M" : "")).join("|");
    if (robotSig !== _runRobotOptionsCache) {
      robotSel.innerHTML = candidateRobots.length
        ? `<option value="">(로봇 선택)</option>` + candidateRobots.map(r =>
            `<option value="${r.id}">${r.name}${r.maintenanceMode ? " 🛠 점검" : ""}</option>`
          ).join("")
        : `<option value="">(해당 그룹에 로봇 없음)</option>`;
      _runRobotOptionsCache = robotSig;
    }
    const targetRobot = state.runRobotId || "";
    if (robotSel.value !== targetRobot) robotSel.value = targetRobot;
  }
  const focusRunRobot = robots.find(r => r.id === state.runRobotId);
  // 로봇 메타
  const meta = $("#runRobotMeta");
  if (meta) {
    if (!focusRunRobot) {
      meta.innerHTML = `<small style="color:var(--muted)">선택된 로봇이 없습니다.</small>`;
    } else {
      const group = siteInfo.groups.find(g => g.id === focusRunRobot.groupId);
      const statusLabel = focusRunRobot.maintenanceMode ? "점검 중" : labelStatus(focusRunRobot.status);
      const mqttLabel = labelMqtt(focusRunRobot.mqtt);
      const isJobRobot = selectedJob?.robotId === focusRunRobot.id;
      meta.innerHTML = `
        ${isJobRobot ? `<div class="run-meta-row"><span class="eyebrow small">매칭</span><strong style="color:var(--accent-2)">작업의 연결 로봇 ✓</strong></div>` : `<div class="run-meta-row"><span class="eyebrow small">매칭</span><strong style="color:var(--warn)">작업의 연결 로봇과 다름</strong></div>`}
        <div class="run-meta-row"><span class="eyebrow small">상태</span><strong>${statusLabel}</strong></div>
        <div class="run-meta-row"><span class="eyebrow small">통신</span><strong>${mqttLabel}</strong></div>
        <div class="run-meta-row"><span class="eyebrow small">그룹</span><strong>${group?.name || "—"}</strong></div>
      `;
    }
  }
  // 점검 모드 버튼 상태
  const mBtn = $("#runMaintenanceBtn");
  if (mBtn) {
    const on = !!focusRunRobot?.maintenanceMode;
    mBtn.classList.toggle("is-on", on);
    mBtn.textContent = on ? "🛠 점검 모드 해제" : "🛠 점검 모드 전환";
    mBtn.disabled = !focusRunRobot;
  }

  // STEP 3 — 실행 가능 여부: 점검 모드 ON + 통신 연결(mqtt CONNECTED) + 작업 선택
  const canRun = !!focusRunRobot
              && !!focusRunRobot.maintenanceMode
              && focusRunRobot.mqtt !== "DISCONNECTED"
              && !!selectedJob;
  const runBtn = $("#runBtn");
  if (runBtn) {
    runBtn.disabled = !canRun;
    runBtn.title = canRun
      ? "작업 실행"
      : (!selectedJob ? "STEP 1에서 작업을 선택하세요"
        : !focusRunRobot ? "STEP 2에서 로봇을 선택하세요"
        : !focusRunRobot.maintenanceMode ? "점검 모드를 먼저 켜야 실행 가능합니다"
        : "로봇 통신 연결을 확인하세요");
  }
  // STEP 3 — 실행 모드 토글 + 횟수 입력 표시 제어
  const mode = state.runMode || "count";
  $$(".run-mode-btn").forEach(b => b.classList.toggle("active", b.dataset.runMode === mode));
  const countLabel = $("#runCountLabel");
  const modeNote   = $("#runModeNote");
  if (countLabel) countLabel.style.display = mode === "count" ? "" : "none";
  if (modeNote) {
    modeNote.textContent = mode === "count"
      ? "지정한 횟수만큼 실행 후 자동 종료"
      : "수동 ■ 중단까지 계속 반복";
  }
  // STEP 3 제목: 선택 작업명 표시
  const job = selectedJob || getSelectedJob();
  const titleEl = $("#runJobTitle");
  if (titleEl) titleEl.textContent = job ? `${job.name} — 실행` : "실행 모드";

  // (구) Run targets / Fleet status — 호환 유지: 선택된 단일 로봇 한 대를 대상으로
  const tgtList = $("#runTargetsList");
  if (tgtList) {
    if (focusRunRobot) {
      const excluded = focusRunRobot.maintenanceMode || focusRunRobot.mqtt === "DISCONNECTED";
      const reason = focusRunRobot.maintenanceMode ? "점검 중" : "연결 해제";
      tgtList.innerHTML = `
        <div class="run-target${excluded ? " excluded" : ""}">
          <span>▶ ${focusRunRobot.name}</span>
          ${excluded ? `<small>${reason} — 제외</small>` : `<small style="color:var(--accent-2)">READY</small>`}
        </div>`;
    } else {
      tgtList.innerHTML = `<small style="color:var(--muted)">로봇이 선택되지 않았습니다.</small>`;
    }
  }
  const fleetEl = $("#runFleetStatus");
  if (fleetEl) {
    if (focusRunRobot) {
      const status = state.running ? "RUNNING" : focusRunRobot.maintenanceMode ? "STOPPED" : (focusRunRobot.mqtt === "DISCONNECTED" ? "EXCLUDED" : "READY");
      const w = state.running ? "60%" : "0%";
      fleetEl.innerHTML = `
        <div class="run-fleet-row">
          <span>${focusRunRobot.name}</span>
          <span class="progress-mini"><span style="width:${w}"></span></span>
          <small>${status}</small>
        </div>`;
    } else {
      fleetEl.innerHTML = "";
    }
  }

  if (typeof renderStatusBar === "function") renderStatusBar();
}

// ===== WS-006 History =====
// 그룹/로봇 옵션 드롭다운 시그니처 캐시 (열려있는 동안 innerHTML 재생성 방지)
let _histGroupOptionsCache = "";
let _histRobotOptionsCache = "";

function renderHistory() {
  const start  = $("#histStart")?.value  || "";  // YYYY-MM-DD (없으면 하한 없음)
  const end    = $("#histEnd")?.value    || "";  // YYYY-MM-DD (없으면 상한 없음)
  const status = $("#histStatus")?.value || "";
  const search = $("#histSearch")?.value.toLowerCase() || "";

  // === 그룹/로봇 셀렉트 옵션 채우기 ===
  // 권한별 가시 로봇 기준으로 그룹 후보 추출 (작업 실행 화면과 동일 패턴)
  const visibleRobots = getVisibleRobots ? getVisibleRobots() : robots;
  const visibleGroupIds = [...new Set(visibleRobots.map(r => r.groupId).filter(Boolean))];
  const visibleGroups   = siteInfo.groups.filter(g => visibleGroupIds.includes(g.id));

  const groupSel = $("#histGroup");
  if (groupSel) {
    const groupSig = visibleGroups.map(g => g.id + ":" + g.name).join("|");
    if (groupSig !== _histGroupOptionsCache) {
      const prev = groupSel.value;
      groupSel.innerHTML =
        `<option value="">전체 그룹</option>` +
        visibleGroups.map(g => `<option value="${g.id}">${g.name}</option>`).join("");
      _histGroupOptionsCache = groupSig;
      // 이전 값 보존 (있으면)
      if (Array.from(groupSel.options).some(o => o.value === prev)) groupSel.value = prev;
    }
  }
  const groupFilter = groupSel?.value || "";

  // 로봇 셀렉트 — 그룹 필터 적용 후 후보 좁힘
  const candidateRobots = groupFilter
    ? visibleRobots.filter(r => r.groupId === groupFilter)
    : visibleRobots;
  const robotSel = $("#histRobot");
  if (robotSel) {
    const robotSig = groupFilter + "|" + candidateRobots.map(r => r.id).join(",");
    if (robotSig !== _histRobotOptionsCache) {
      const prev = robotSel.value;
      robotSel.innerHTML =
        `<option value="">전체 로봇</option>` +
        candidateRobots.map(r => `<option value="${r.id}">${r.name}</option>`).join("");
      _histRobotOptionsCache = robotSig;
      // 그룹이 바뀌어 이전 로봇이 후보에서 사라지면 "" 로 폴백
      robotSel.value = candidateRobots.some(r => r.id === prev) ? prev : "";
    }
  }
  const robotFilter = robotSel?.value || "";

  // === 이력 행 필터 ===
  const rows = histories.filter(h => {
    const date = (h.time || "").slice(0, 10);     // "YYYY-MM-DD HH:MM" → "YYYY-MM-DD"
    if (start && date < start) return false;
    if (end   && date > end)   return false;
    if (status && h.status !== status) return false;
    if (search && !h.job.toLowerCase().includes(search)) return false;
    if (robotFilter && h.robotId !== robotFilter) return false;
    if (groupFilter) {
      const r = robots.find(x => x.id === h.robotId);
      if (!r || r.groupId !== groupFilter) return false;
    }
    return true;
  });

  $("#historyRows").innerHTML = rows.length ? rows.map(h => {
    const robotName = robots.find(x => x.id === h.robotId)?.name || h.robot;
    return `
    <tr data-history-id="${h.id}" class="${h.id === state.selectedHistoryId ? "selected" : ""}">
      <td>${h.time}</td>
      <td>${robotName}</td>
      <td>${h.job}</td>
      <td><span class="status-pill ${h.status === "SUCCESS" ? "" : h.status === "FAILED" ? "error" : "warning"}">${h.status}</span></td>
      <td>${h.duration}</td>
    </tr>`;
  }).join("") : `<tr><td colspan="5" style="text-align:center;color:var(--muted);padding:24px">조건에 맞는 이력이 없습니다.</td></tr>`;

  const sel = histories.find(h => h.id === state.selectedHistoryId);
  if (sel) {
    $("#historyDetailTitle").textContent = `${sel.job} — ${sel.robot}`;
    $("#historyStepDetail").innerHTML = sel.steps.map(s => {
      const cls = s.r === "ok" ? "success" : s.r === "fail" ? "failed" : "running";
      return `<li class="${cls}">${s.s} — ${s.r}</li>`;
    }).join("");
  } else {
    $("#historyDetailTitle").textContent = "선택된 실행 없음";
    $("#historyStepDetail").innerHTML = `<li>좌측 표에서 행을 클릭하세요.</li>`;
  }
}

// ===== WS-007 Alerts =====
function renderAlerts() {
  const sev = $("#alertSeverity")?.value;
  const type = $("#alertType")?.value;
  const ack = $("#alertAck")?.value;

  const list = alerts.filter(a => {
    if (sev && a.severity !== sev) return false;
    if (type && a.type !== type) return false;
    if (ack === "true" && !a.acknowledged) return false;
    if (ack === "false" && a.acknowledged) return false;
    return true;
  });

  $("#alertCount").textContent = `알림 ${list.length}건`;
  $("#alertList").innerHTML = list.map(a => `
    <div class="alert-item ${a.severity}${a.acknowledged ? " acknowledged" : ""}${a.id === state.selectedAlertId ? " selected" : ""}" data-alert-id="${a.id}">
      <div class="head">
        <strong>${a.title}</strong>
        <span class="status-pill ${severityClass(a.severity)}">${a.severity}</span>
      </div>
      <small>${a.time} · ${a.type} · ${a.code}</small>
    </div>
  `).join("");

  const sel = alerts.find(a => a.id === state.selectedAlertId);
  if (sel) {
    $("#alertDetailTitle").textContent = sel.title;
    $("#alertDetailBody").innerHTML = `
      <div class="data-item row"><strong>유형</strong><small>${sel.type}</small></div>
      <div class="data-item row"><strong>심각도</strong><small>${sel.severity}</small></div>
      <div class="data-item row"><strong>코드</strong><small>${sel.code}</small></div>
      <div class="data-item row"><strong>발생</strong><small>${sel.time}</small></div>
      <div class="data-item row"><strong>로봇</strong><small>${robots.find(r => r.id === sel.robotId)?.name || sel.robotId}</small></div>
      <p style="font-size:12px;color:var(--ink);line-height:1.6;margin-top:8px">${sel.content}</p>
      <div class="data-item row"><strong>확인 여부</strong><small>${sel.acknowledged ? "확인 완료" : "미확인"}</small></div>
    `;
    $("#ackBtn").disabled = sel.acknowledged;
    $("#ackBtn").textContent = sel.acknowledged ? "확인 완료" : "확인 처리";
  } else {
    $("#alertDetailTitle").textContent = "선택된 알림 없음";
    $("#alertDetailBody").innerHTML = `<p class="panel-note">왼쪽에서 알림을 선택하세요.</p>`;
    $("#ackBtn").disabled = true;
  }
}

// ===== WS-008 Monitoring (화면 제거됨, 호환 유지) =====
function renderServices() {
  const grid = $("#serviceGrid");
  if (!grid) return;
  grid.innerHTML = services.map(s => `
    <div class="service-item ${s.status === "UP" ? "ok" : "error"}">
      <strong>${s.name}</strong>
      <span>${s.status}</span>
      <small>${s.info}</small>
    </div>
  `).join("");
}

// ===== WS-013 Devices =====
function renderDevices() {
  $("#deviceRows").innerHTML = devices.map(d => `
    <tr>
      <td>${d.worker}</td>
      <td>${d.name}</td>
      <td>${d.os}</td>
      <td>app ${d.appVer} / agent ${d.agentVer}</td>
      <td><small>${d.sttEngine}</small></td>
      <td>${d.lastHeartbeat}${d.lastError ? `<br><small style="color:var(--danger)">${d.lastError}</small>` : ""}</td>
      <td><span class="status-pill ${d.status === "ACTIVE" ? "" : d.status === "BLOCKED" ? "error" : "offline"}">${d.status}</span></td>
      <td>
        ${d.status === "ACTIVE"
          ? `<button class="device-action danger" data-device-action="block" data-device-id="${d.id}">차단</button>`
          : `<button class="device-action" data-device-action="unblock" data-device-id="${d.id}">차단 해제</button>`}
      </td>
    </tr>
  `).join("");
}

// ===== WS-009 Sessions =====
function renderSessions() {
  const userFilter = $("#sessionUserFilter")?.value.toLowerCase() || "";
  const activeFilter = $("#sessionActiveFilter")?.value;

  const list = sessions.filter(s => {
    if (userFilter && !s.worker.toLowerCase().includes(userFilter)) return false;
    if (activeFilter === "true" && !s.active) return false;
    if (activeFilter === "false" && s.active) return false;
    return true;
  });

  $("#sessionRows").innerHTML = list.map(s => `
    <tr data-session-id="${s.id}" class="${s.id === state.selectedSessionId ? "selected" : ""}">
      <td>${s.worker}</td>
      <td>${s.device}</td>
      <td>${s.lastUsed}</td>
      <td>${s.expires}</td>
      <td><span class="status-pill ${s.active ? "" : "offline"}">${s.active ? "활성" : "만료"}</span></td>
      <td>${s.active ? `<button class="device-action danger" data-revoke="${s.id}">강제 만료</button>` : "—"}</td>
    </tr>
  `).join("");

  const sel = sessions.find(s => s.id === state.selectedSessionId);
  if (sel) {
    $("#sessionDetailTitle").textContent = `${sel.worker} — ${sel.device}`;
    $("#sessionDetailBody").innerHTML = `
      <div class="data-item row"><strong>worker-Agent</strong><small>${sel.ua}</small></div>
      <div class="data-item row"><strong>IP</strong><small>${sel.ip}</small></div>
      <div class="data-item row"><strong>생성</strong><small>${sel.created}</small></div>
      <div class="data-item row"><strong>만료</strong><small>${sel.expires}</small></div>
    `;
    $("#revokeBtn").disabled = !sel.active;
  } else {
    $("#sessionDetailTitle").textContent = "선택된 세션 없음";
    $("#sessionDetailBody").innerHTML = `<p class="panel-note">왼쪽에서 세션을 선택하세요.</p>`;
    $("#revokeBtn").disabled = true;
  }
}

function renderAll() {
  renderFleetStrip();
  renderRobots();
  renderJobEditList();
  renderJobEdit();
  renderJobRun();
  renderHistory();
  renderAlerts();
  renderServices();
  renderDevices();
  renderSessions();
  renderStatusBar();
  // 부가 기능
  renderFreeDrive();
  renderPresets();
  renderSafetyLimits();
  renderJobVersions();
  renderTemplates();
  renderOperatorInputs();
  renderOperatorRunForm();
  renderModulesAndFlow();
  renderSiteMgmt();
  renderToolIo();
  renderAgent();
  renderNotifChannels();
  renderMySiteRoles();
  renderDeliveries();
  renderVoiceLogs();
  renderVoiceUI();
}

// ===== Free Drive (ROBOT-015~017) =====
function renderFreeDrive() {
  const badge = $("#freeDriveBadge");
  const meta = $("#freeDriveMeta");
  const last = $("#freeDriveLastInfo");
  const enable = $("#freeDriveEnableBtn");
  const disable = $("#freeDriveDisableBtn");
  if (!badge) return;
  const active = freeDriveState.active;
  badge.textContent = active ? "ACTIVE" : "OFF";
  badge.className = active ? "status-pill error" : "status-pill";
  meta.innerHTML = active
    ? `<span class="status-pill error"><span class="dot"></span>활성 — ${freeDriveState.startedAt} 시작 / ${freeDriveState.expiresAt} 만료 예정</span>`
    : `<span class="status-pill offline"><span class="dot"></span>비활성 (모터 락)</span>`;
  enable.disabled = active;
  disable.disabled = !active;
  last.textContent = freeDriveState.lastEnabledAt
    ? `최근 활성: ${freeDriveState.lastEnabledAt}`
    : "최근 활성: 이력 없음";
}

// ===== Preset Positions (PRESET-001~007) =====
// 편집 모드(state.presetEditMode):
//  - OFF: 카드별 ▶ 호출 버튼만 표시
//  - ON:  카드 좌상단 − 제거 버튼 + 마지막 뒤에 + 추가 카드 표시
function renderPresets() {
  const root = $("#presetList");
  if (!root) return;
  const focusId = state.focusRobotId;
  const list = presets.filter(p => p.robotId === focusId);
  const editMode = !!state.presetEditMode;

  // 편집 모드 토글 버튼 라벨 동기화
  const toggleBtn = $("#presetEditToggleBtn");
  if (toggleBtn) {
    toggleBtn.textContent = editMode ? "✓ 완료" : "✎ 프리셋 변경";
    toggleBtn.classList.toggle("is-editing", editMode);
  }

  let html = "";
  if (list.length === 0 && !editMode) {
    html = `<small class="panel-note">이 로봇에 등록된 프리셋이 없습니다. ✎ 프리셋 변경 후 추가하세요.</small>`;
  } else {
    html = list.map(p => `
      <div class="preset-item${p.isHome ? " is-home" : ""}${editMode ? " editing" : ""}" data-preset-id="${p.id}">
        ${editMode ? `<button class="preset-remove-btn" type="button" data-remove-preset="${p.id}" aria-label="프리셋 제거">−</button>` : ""}
        <div class="preset-info">
          <strong>${p.isHome ? "🏠 " : ""}${p.name}</strong>
          <small>${p.description || ""}</small>
        </div>
        ${!editMode ? `
          <div class="preset-actions">
            <button class="ghost-btn small" data-recall-preset="${p.id}">▶ 호출</button>
          </div>` : ""}
      </div>
    `).join("");
    if (editMode) {
      html += `
        <button type="button" class="preset-add-card" id="presetAddCardBtn">
          <span class="preset-add-icon">+</span>
          <strong>프리셋 추가</strong>
          <small>현재 TCP/조인트 위치 저장</small>
        </button>
      `;
    }
  }
  root.innerHTML = html;
}

// ===== Safety Limits (SAFETY-001~007) =====
function renderSafetyLimits() {
  const root = $("#safetyList");
  if (!root) return;
  const focusId = state.focusRobotId;
  const list = safetyLimits.filter(s => s.robotId === focusId);
  const summary = $("#safetyVizSummary");
  if (summary) summary.textContent = `활성 한계 ${list.filter(s => s.enabled).length}건 / 전체 ${list.length}건`;
  if (list.length === 0) {
    root.innerHTML = `<small class="panel-note">설정된 안전 한계가 없습니다.</small>`;
    return;
  }
  root.innerHTML = list.map(s => `
    <div class="safety-item ${s.enabled ? "" : "disabled"}" data-safety-id="${s.id}">
      <div class="safety-info">
        <strong>${s.name}</strong>
        <small>${s.limitType} · ${s.enforcement} · ${s.summary}</small>
      </div>
      <span class="status-pill ${s.enabled ? "" : "offline"}">${s.enabled ? "ON" : "OFF"}</span>
    </div>
  `).join("");
}

// ===== Job Versions =====
function renderJobVersions() {
  const root = $("#versionList");
  if (!root) return;
  const list = versionsByJob[state.selectedJobId] || [];
  root.innerHTML = list.length
    ? list.map(v => `
        <div class="version-item">
          <div>
            <strong>v${v.versionNumber}</strong>
            <small>${v.message} · ${v.createdBy} · ${v.createdAt}</small>
          </div>
          <button class="ghost-btn small" data-restore-version="${v.id}">복구</button>
        </div>
      `).join("")
    : `<small class="panel-note">버전 이력 없음.</small>`;
}

// ===== Templates =====
function renderTemplates() {
  const root = $("#templateList");
  if (!root) return;
  root.innerHTML = templates.map(t => `
    <div class="template-item" data-template-id="${t.id}">
      <strong>${t.templateName}</strong>
      <small>${t.templateType} · ${t.description}</small>
    </div>
  `).join("");
}

// ===== Operator Inputs (정의) =====
function renderOperatorInputs() {
  const root = $("#operatorInputList");
  if (!root) return;
  const list = operatorInputsByJob[state.selectedJobId] || [];
  root.innerHTML = list.length
    ? list.map(o => `
        <div class="operator-input-item">
          <strong>${o.label} <small>(${o.inputName})</small></strong>
          <small>${o.dataType} · 기본값: ${JSON.stringify(o.default)} ${o.required ? "· 필수" : ""}</small>
        </div>
      `).join("")
    : `<small class="panel-note">정의된 작업자 입력 없음.</small>`;
}

// ===== Operator 입력 폼 (실행 시) =====
function renderOperatorRunForm() {
  const root = $("#runOperatorForm");
  if (!root) return;
  const list = operatorInputsByJob[state.selectedJobId] || [];
  if (list.length === 0) {
    root.innerHTML = `<small class="panel-note">이 작업은 작업자 입력이 없습니다.</small>`;
    return;
  }
  root.innerHTML = list.map(o => {
    if (o.dataType === "BOOLEAN") {
      return `<label class="row-check"><input type="checkbox" ${o.default ? "checked" : ""}> ${o.label}</label>`;
    }
    if (o.dataType === "NUMBER") {
      return `<label>${o.label}<input type="number" value="${o.default}"></label>`;
    }
    return `<label>${o.label}<input type="text" value="${o.default || ""}"></label>`;
  }).join("");
}

// ===== Modules & Flow =====
function renderModulesAndFlow() {
  const root = $("#moduleTree");
  if (!root) return;
  const list = modulesByJob[state.selectedJobId] || [];
  root.innerHTML = list.length
    ? list.map(m => `
        <div class="module-node">
          <strong>📦 ${m.moduleName}</strong>
          ${m.functions.map(f => `<small>↳ ${f.functionName}()</small>`).join("")}
        </div>
      `).join("")
    : `<small class="panel-note">모듈 없음.</small>`;
}

// ===== Site Management =====
function renderSiteMgmt() {
  const rows = $("#siteMemberRows");
  const actionList = $("#siteMemberActionList");
  const groupList = $("#siteGroupList");
  if (!rows) return;
  const filter = $("#siteMemberStatusFilter")?.value || "";
  const members = filter ? siteInfo.members.filter(m => m.status === filter) : siteInfo.members;
  $("#siteName").textContent = siteInfo.siteName;
  $("#siteCode").textContent = siteInfo.siteCode;
  $("#siteStatus").textContent = siteInfo.status;
  $("#siteAddress").textContent = siteInfo.address;
  $("#siteMemberCount").textContent = `${siteInfo.members.filter(m => m.status === "ACTIVE").length}명`;
  $("#siteGroupCount").textContent = `${siteInfo.groups.length}개`;
  // 매니저 직접 추가 폼의 그룹 셀렉트 — siteInfo.groups 변경 시 동기화 (선택값 보존)
  const addGroupSel = $("#siteAddMemberGroup");
  if (addGroupSel) {
    const prev = addGroupSel.value;
    addGroupSel.innerHTML = siteInfo.groups.length
      ? siteInfo.groups.map(g => `<option value="${g.id}">${g.name}</option>`).join("")
      : `<option value="">(그룹 없음 — 먼저 그룹 추가)</option>`;
    if (siteInfo.groups.some(g => g.id === prev)) addGroupSel.value = prev;
  }
  if (groupList) {
    // 사이트의 모든 manager 후보 (그룹 미연결 또는 다른 그룹 소속)
    const allManagers = siteInfo.members.filter(m => m.siteRole === "manager" && m.status === "ACTIVE");
    groupList.innerHTML = siteInfo.groups.map(g => {
      const linkedManagers  = allManagers.filter(m => m.groupId === g.id);
      const linkedOperatorCnt = siteInfo.members.filter(m => m.siteRole === "operator" && m.status === "ACTIVE" && m.groupId === g.id).length;
      // 이 그룹에 추가 가능한 manager: 다른 그룹 소속이거나 그룹 미배정 상태
      const availableManagers = allManagers.filter(m => m.groupId !== g.id);
      const canDelete = linkedManagers.length === 0 && linkedOperatorCnt === 0;
      return `
        <div class="group-card" data-group="${g.id}">
          <div class="group-card-head">
            <div>
              <strong>${g.name}</strong>
              ${g.description ? `<small class="group-desc">${g.description}</small>` : ""}
            </div>
            <button class="device-action danger" data-delete-group="${g.id}"
                    ${canDelete ? "" : "disabled"}
                    title="${canDelete ? "이 그룹 삭제" : "연결된 멤버가 없을 때만 삭제 가능"}">삭제</button>
          </div>
          <div class="group-stats">
            <span>manager <strong>${linkedManagers.length}</strong>명</span>
            <span>operator <strong>${linkedOperatorCnt}</strong>명</span>
          </div>
          <div class="group-managers">
            <span class="eyebrow small">연결된 manager · user_group</span>
            <div class="group-manager-chips">
              ${linkedManagers.length
                ? linkedManagers.map(m => `
                    <span class="manager-chip">
                      <span>${m.username}</span>
                      <button class="chip-remove" data-unlink-manager="${m.id}" title="${m.username} 그룹 연결 해제" aria-label="해제">×</button>
                    </span>`).join("")
                : `<small class="panel-note">아직 연결된 manager가 없습니다.</small>`}
            </div>
            ${availableManagers.length ? `
              <div class="group-manager-add">
                <select class="group-add-manager-sel" data-group="${g.id}" aria-label="${g.name}에 연동할 manager 선택">
                  ${availableManagers.map(m => `<option value="${m.id}">${m.username}${m.groupId ? ` (현재 ${m.groupName})` : ""}</option>`).join("")}
                </select>
                <button class="ghost-btn small" data-add-manager-to="${g.id}" type="button">+ 매니저 연동</button>
              </div>
            ` : `<small class="panel-note">추가 가능한 manager가 없습니다.</small>`}
          </div>
        </div>
      `;
    }).join("");
  }
  rows.innerHTML = members.map(m => `
    <tr>
      <td>${m.username}</td>
      <td><span class="status-pill ${m.siteRole === "admin" ? "" : "offline"}">${m.siteRole}</span></td>
      <td>${m.groupName || "—"}</td>
      <td>${m.status}</td>
      <td>${m.approvedBy}</td>
      <td>
        ${m.siteRole === "admin"
          ? `<span class="panel-note">위임으로만 변경</span>`
          : `<button class="device-action" data-site-role="manager" data-site-member="${m.id}">manager</button>
             <button class="device-action" data-site-role="operator" data-site-member="${m.id}">operator</button>
             <button class="device-action" data-site-transfer="${m.id}">위임</button>
             <button class="device-action danger" data-site-remove="${m.id}">제거</button>`}
      </td>
    </tr>
  `).join("");
  if (actionList) actionList.innerHTML = [
    ["SITE-018", "POST /api/v1/sites/{siteId}/members", "admin이 manager/worker를 직접 추가"],
    ["SITE-012", "PATCH /api/v1/sites/{siteId}/members/{memberId}/role", "admin 임명은 거부, manager/worker만 변경"],
    ["SITE-020", "POST /api/v1/sites/{siteId}/admin-transfer", "TRANSFER_ADMIN 확인 후 admin 위임"],
    ["SITE-019", "DELETE /api/v1/sites/{siteId}/members/{memberId}", "사업장 멤버 제거"],
  ].map(([code, api, desc]) => `
    <div class="data-item">
      <strong>${code}</strong><br>
      <small>${api} · ${desc}</small>
    </div>
  `).join("");
}

// ===== Tool & I/O =====
function renderToolIo() {
  const tlRoot = $("#toolList");
  const ioRows = $("#ioMappingRows");
  if (!tlRoot) return;
  tlRoot.innerHTML = tools.map(t => `
    <div class="tool-item" data-tool-id="${t.id}">
      <strong>${t.toolName} ${t.cfg.isDefault ? "<span class=\"status-pill\">기본</span>" : ""}</strong>
      <small>${t.toolType} · ${t.manufacturer} · ${t.robotModelName}</small>
    </div>
  `).join("");
  if (ioRows) ioRows.innerHTML = ioMappings.map(m => `
    <tr>
      <td><strong>${m.robotSignal}</strong></td>
      <td><small>${m.direction}</small></td>
      <td>${m.externalDevice}</td>
      <td>${m.externalSignal}</td>
      <td><button class="device-action danger" data-io-delete="${m.id}">삭제</button></td>
    </tr>
  `).join("");
}

// ===== Agent =====
function renderAgent() {
  const convRoot = $("#agentConvList");
  if (!convRoot) return;
  if (!state.selectedAgentConvId) state.selectedAgentConvId = agentConvs[0]?.id;
  convRoot.innerHTML = agentConvs.map(c => `
    <div class="agent-conv-item${c.id === state.selectedAgentConvId ? " selected" : ""}" data-agent-conv="${c.id}">
      <strong>${c.title}</strong>
      <small>${c.status} · ${c.updatedAt}</small>
    </div>
  `).join("");
  const sel = agentConvs.find(c => c.id === state.selectedAgentConvId);
  $("#agentChatTitle").textContent = sel ? sel.title : "대화 선택";
  const msgRoot = $("#agentMsgList");
  if (sel) {
    msgRoot.innerHTML = sel.messages.map(m => `
      <div class="agent-msg ${m.role}">
        <small>${m.role}</small>
        <p>${m.content}</p>
      </div>
    `).join("");
  } else {
    msgRoot.innerHTML = `<small class="panel-note">대화를 선택하세요.</small>`;
  }
  const sgRoot = $("#agentSuggestionList");
  const allSuggestions = agentConvs.flatMap(c => c.suggestions || []);
  sgRoot.innerHTML = allSuggestions.map(s => `
    <div class="suggestion-item">
      <strong>${s.title}</strong>
      <small>${s.suggestionType} · ${s.summary}</small>
      <div class="button-row">
        <button class="primary-btn small" data-suggestion-accept="${s.id}">수락</button>
        <button class="ghost-btn small" data-suggestion-reject="${s.id}">거절</button>
      </div>
    </div>
  `).join("");
}

// ===== Notification Channels =====
function renderNotifChannels() {
  const root = $("#channelList");
  if (!root) return;
  root.innerHTML = notificationChannels.map(c => `
    <div class="channel-item ${c.enabled ? "" : "disabled"}">
      <div>
        <strong>${c.channelType}</strong> · ${c.displayName || "—"}
        <br><small>${c.channelTarget} · minSeverity ${c.minSeverity} · ${c.typeFilter.join(",")}</small>
      </div>
      <span class="status-pill ${c.verifiedAt ? "" : "warning"}">${c.verifiedAt ? "verified" : "미인증"}</span>
      <div class="button-row">
        <button class="ghost-btn small" data-channel-toggle="${c.id}">${c.enabled ? "비활성" : "활성"}</button>
        <button class="ghost-btn small danger" data-channel-delete="${c.id}">삭제</button>
      </div>
    </div>
  `).join("");
}

// ===== My Site Roles =====
function renderMySiteRoles() {
  const root = $("#mySiteRoleList");
  if (!root) return;
  const myMembership = siteInfo.members.find(m => m.username === state.currentUser.username);
  const rows = myMembership
    ? [{ siteName: siteInfo.siteName, siteCode: siteInfo.siteCode, siteRole: myMembership.siteRole, status: myMembership.status }]
    : [];
  root.innerHTML = rows.length ? rows.map(r => `
    <div class="data-item row">
      <div>
        <strong>${r.siteName}</strong><br>
        <small>${r.siteCode} · ${r.siteRole}</small>
      </div>
      <span class="status-pill ${r.status === "ACTIVE" ? "" : "warning"}">${r.status}</span>
    </div>
  `).join("") : `<small class="panel-note">현재 계정에 연결된 사업장이 없습니다.</small>`;
}

// ===== Notification Deliveries =====
function renderDeliveries() {
  const rows = $("#deliveryRows");
  if (!rows) return;
  const filter = $("#deliveryStatusFilter")?.value || "";
  const list = filter ? deliveries.filter(d => d.status === filter) : deliveries;
  rows.innerHTML = list.map(d => `
    <tr>
      <td>${d.alertTitle}</td>
      <td><strong>${d.channelType}</strong></td>
      <td><small>${d.target}</small></td>
      <td><span class="status-pill ${d.status === "SENT" ? "" : d.status === "FAILED" ? "error" : "warning"}">${d.status}</span></td>
      <td>${d.attempt}</td>
      <td>${d.lastAttemptAt}</td>
    </tr>
  `).join("");
}

// ===== Voice Logs =====
function renderVoiceLogs() {
  const root = $("#voiceLogList");
  if (!root) return;
  root.innerHTML = voiceLogs.map(v => `
    <div class="data-item row">
      <div>
        <strong>${v.recognizedText}</strong><br>
        <small>${v.mappedCommand || "(매핑 실패)"}</small>
      </div>
      <span class="status-pill ${v.executed ? "" : "error"}">${v.executed ? "실행" : "미실행"}</span>
      <small>${v.createdAt}</small>
    </div>
  `).join("");
}

// ===== Voice / STT — PTT + 상시 청취 =====
function pickRandomUtterance() {
  return voiceMockUtterances[Math.floor(Math.random() * voiceMockUtterances.length)];
}

function nowStamp() { return new Date().toISOString().slice(0, 16).replace("T", " "); }

// 인식된 텍스트 처리: 명령 매핑 → 분기 실행 → voiceCommandLogs 추가 → 토스트
function handleRecognizedUtterance(text) {
  const cmd = mapVoiceToCommand(text);
  voiceLogs.unshift({
    id: `vc-${Date.now()}`,
    recognizedText: text,
    mappedCommand: cmd,
    executed: cmd !== null,
    createdAt: nowStamp(),
  });
  voiceState.lastText = text;
  renderVoiceLogs();
  renderVoiceUI();

  // 명령별 분기 (mock — 실제는 백엔드 라우팅)
  if (cmd === "EMERGENCY_STOP") { stopJob(); showToast(`🚨 음성 → ${cmd} (fleet 전체 E-Stop)`); }
  else if (cmd && cmd.startsWith("ROBOT_STOP")) { stopJob(); showToast(`🎙 음성 → ${cmd}`); }
  else if (cmd && cmd.startsWith("JOB_EXECUTE")) { showToast(`🎙 음성 → ${cmd}`); }
  else if (cmd && cmd.startsWith("PRESET_RECALL")) { showToast(`🎙 음성 → ${cmd}`); }
  else if (cmd && cmd.startsWith("GRIPPER_COMMAND")) { showToast(`🎙 음성 → ${cmd}`); }
  else if (cmd === "VOICE_MUTE_TOGGLE") {
    voiceState.muted = !voiceState.muted;
    if (voiceState.muted) stopAlwaysListenLoop();
    else startAlwaysListenLoop();
    showToast(voiceState.muted ? "🔇 음소거 ON" : "🎙 음소거 OFF — 상시 청취 활성");
  }
  else { showToast(`🎙 인식 "${text}" — 매핑 실패`); }

  showVoiceIndicator(text, { kind: cmd ? "result" : "fail" });
}

// PTT (Push-to-Talk) 토글
function toggleVoicePTT() {
  if (voiceState.recording) {
    voiceState.recording = false;
    renderVoiceUI();
    const text = pickRandomUtterance();
    setTimeout(() => handleRecognizedUtterance(text), 200);
  } else {
    voiceState.recording = true;
    renderVoiceUI();
    showVoiceIndicator("듣고 있습니다…", { kind: "recording" });
  }
}

// 상시 청취 — 음소거 토글
function toggleVoiceMute() {
  voiceState.muted = !voiceState.muted;
  if (voiceState.muted) stopAlwaysListenLoop();
  else startAlwaysListenLoop();
  renderVoiceUI();
}

// 상시 청취 모드 시뮬레이션: 25초마다 가상의 발화 자동 인식
function startAlwaysListenLoop() {
  stopAlwaysListenLoop();
  showVoiceIndicator("상시 청취 활성 — 발화를 기다리는 중", { kind: "listening", persist: true });
  voiceState.alwaysTimer = setInterval(() => {
    if (voiceState.muted) return;
    const text = pickRandomUtterance();
    handleRecognizedUtterance(text);
  }, 25000);
}
function stopAlwaysListenLoop() {
  if (voiceState.alwaysTimer) { clearInterval(voiceState.alwaysTimer); voiceState.alwaysTimer = null; }
  hideVoiceIndicator();
}

// 모드 전환
function setVoiceMode(mode) {
  // 이전 모드 정리
  voiceState.recording = false;
  stopAlwaysListenLoop();
  voiceState.mode = mode;
  voiceState.muted = true;
  renderVoiceUI();
}

// 음성 UI 갱신 (상단 voiceBtn + WS-003 패널)
function renderVoiceUI() {
  const topBtn = $("#voiceBtn");
  const panelStatus = $("#voiceStatusDisplay");
  const trigBtn = $("#voiceTriggerBtn");
  const sText = $("#voiceStatusText");
  const sLast = $("#voiceLastText");
  const sIcon = $("#voiceIcon");
  const modeSel = $("#voiceModeSelect");

  if (modeSel && modeSel.value !== voiceState.mode) modeSel.value = voiceState.mode;

  // 상단 버튼 상태
  if (topBtn) {
    topBtn.classList.remove("voice-recording", "voice-listening", "voice-muted");
    if (voiceState.mode === "PTT") {
      topBtn.textContent = voiceState.recording ? "🔴 입력 종료" : "🎙 입력 시작";
      if (voiceState.recording) topBtn.classList.add("voice-recording");
    } else {
      topBtn.textContent = voiceState.muted ? "🔇 음소거 ON" : "🎙 청취 중 (음소거 OFF)";
      if (voiceState.muted) topBtn.classList.add("voice-muted");
      else topBtn.classList.add("voice-listening");
    }
  }

  // WS-003 패널
  if (panelStatus) {
    panelStatus.classList.remove("recording", "listening", "muted");
    if (voiceState.mode === "PTT") {
      if (voiceState.recording) {
        panelStatus.classList.add("recording");
        sIcon.textContent = "🔴";
        sText.textContent = "녹음 중… 다시 누르면 종료";
      } else {
        sIcon.textContent = "🎙";
        sText.textContent = "대기 중 (PTT)";
      }
    } else {
      if (voiceState.muted) {
        panelStatus.classList.add("muted");
        sIcon.textContent = "🔇";
        sText.textContent = "음소거 ON — 마이크 차단";
      } else {
        panelStatus.classList.add("listening");
        sIcon.textContent = "🎙";
        sText.textContent = "상시 청취 활성 — 발화 시 자동 인식";
      }
    }
    if (sLast) sLast.textContent = voiceState.lastText
      ? `최근: "${voiceState.lastText}"`
      : "최근 인식 결과가 여기에 표시됩니다";
  }

  // 트리거 버튼 라벨
  if (trigBtn) {
    if (voiceState.mode === "PTT") {
      trigBtn.textContent = voiceState.recording ? "🔴 입력 종료" : "🎙 입력 시작";
    } else {
      trigBtn.textContent = voiceState.muted ? "🔇 음소거 OFF" : "🔇 음소거 ON";
    }
  }
}

// 우하단 음성 indicator
function showVoiceIndicator(text, opts = {}) {
  const ind = $("#voiceIndicator");
  if (!ind) return;
  ind.hidden = false;
  ind.classList.remove("recording", "listening");
  if (opts.kind === "recording") ind.classList.add("recording");
  else if (opts.kind === "listening") ind.classList.add("listening");
  $("#voiceIndicatorMode").textContent = voiceState.mode === "PTT" ? "PTT" : (voiceState.muted ? "MUTED" : "LISTEN");
  $("#voiceIndicatorText").textContent = text;
  clearTimeout(showVoiceIndicator._t);
  if (!opts.persist) {
    showVoiceIndicator._t = setTimeout(() => hideVoiceIndicator(), 3500);
  }
}
function hideVoiceIndicator() {
  const ind = $("#voiceIndicator");
  if (ind) ind.hidden = true;
}

// ===== 스피드 동기화 =====
// 실시간 제어(3D 패널 헤드)와 작업 실행 STEP 3에 동일한 state.speed가 표시됨.
function renderStatusBar() {
  const text = `${state.speed} %`;
  const a = $("#statusBarSpeed"); if (a) a.textContent = text;  // (구) 하단 status bar — 제거됨
  const b = $("#controlSpeed");   if (b) b.textContent = text;  // 실시간 제어
  const c = $("#runSpeed");       if (c) c.textContent = text;  // 작업 실행 STEP 3
}

// 1~100 범위 정수로 클램프 후 적용
function setSpeed(value) {
  const v = Math.round(Number(value));
  if (Number.isNaN(v)) return;
  state.speed = Math.max(1, Math.min(100, v));
  renderStatusBar();
}

// ===== Run/Stop =====
function runJob() {
  if (state.running) return;
  const errEl = $("#runError");
  const job = getSelectedJob();
  if (!job) {
    if (errEl) { errEl.hidden = false; errEl.textContent = "STEP 1에서 실행할 작업을 선택하세요."; }
    return;
  }
  // 작업 실행 화면의 단일 로봇(state.runRobotId) 우선. 점검 중·OFFLINE·DISCONNECTED는 거부.
  const r = robots.find(x => x.id === state.runRobotId);
  if (!r) {
    if (errEl) { errEl.hidden = false; errEl.textContent = "STEP 2에서 로봇을 선택하세요."; }
    return;
  }
  // 정책: 점검 모드 ON 상태에서만 실행 가능 (사전 검증된 상태 명시 후 실행 가드)
  if (!r.maintenanceMode) {
    if (errEl) { errEl.hidden = false; errEl.textContent = `${r.name} 점검 모드를 먼저 켜야 실행 가능합니다 (STEP 2의 🛠 점검 모드 전환).`; }
    return;
  }
  if (r.mqtt === "DISCONNECTED") {
    if (errEl) { errEl.hidden = false; errEl.textContent = `${r.name} 연결이 끊겨있습니다 — 통신 연결 후 실행하세요.`; }
    return;
  }
  if (errEl) errEl.hidden = true;

  // STEP 3 실행 모드 반영: count(N회) / loop(반복)
  const mode = state.runMode || "count";
  const repeatN = mode === "count"
    ? Math.max(1, parseInt($("#repeatInput")?.value, 10) || 1)
    : Infinity;
  state.running = true;
  let step = 0;
  let cycle = 1;
  const total = job.steps.length;
  const stateEl = $("#runState");
  const barEl   = $("#progressBar");
  if (stateEl) stateEl.textContent = mode === "loop"
    ? `반복 실행 중 · ${r.name} (사이클 ${cycle})`
    : `실행 중 · ${r.name} (1/${repeatN})`;
  if (barEl) barEl.style.width = "0%";

  state.progressTimer = setInterval(() => {
    if (barEl) barEl.style.width = `${Math.round(((step + 1) / total) * 100)}%`;
    step += 1;
    if (step > total) {
      // 한 사이클 종료
      if (cycle >= repeatN) {
        clearInterval(state.progressTimer);
        state.running = false;
        if (stateEl) stateEl.textContent = "완료";
        showToast(`${r.name} · '${job.name}' ${mode === "loop" ? `${cycle}회 반복 후 중단` : `${cycle}회 실행 완료`}`);
        renderJobRun();
      } else {
        cycle += 1;
        step = 0;
        if (stateEl) stateEl.textContent = mode === "loop"
          ? `반복 실행 중 · ${r.name} (사이클 ${cycle})`
          : `실행 중 · ${r.name} (${cycle}/${repeatN})`;
      }
    }
  }, 600);
  renderJobRun();
}

function stopJob() {
  clearInterval(state.progressTimer);
  state.running = false;
  $("#runState").textContent = "Stopped";
  $("#progressBar").style.width = "0%";
  renderJobRun();
}

// ===== Cooldown timers =====
function startCooldown(key, seconds, onTick) {
  state.cooldown[key] = seconds;
  const tick = () => {
    onTick(state.cooldown[key]);
    if (state.cooldown[key] <= 0) return;
    state.cooldown[key] -= 1;
    setTimeout(tick, 1000);
  };
  tick();
}

// ===== admin 권한 위임 확인 모달 =====
// 위임 대상이 결정되면 openAdminTransferModal(target, currentAdmin) 호출.
// TRANSFER_ADMIN 문구를 정확히 입력해야 위임 버튼이 활성화되고, 클릭 시 실제 권한 교환 수행.
let _pendingAdminTransfer = null;
const ADMIN_TRANSFER_CONFIRM_TEXT = "TRANSFER_ADMIN";

function openAdminTransferModal(target, currentAdmin) {
  _pendingAdminTransfer = { targetId: target.id, currentAdminId: currentAdmin.id };
  const body = $("#adminTransferBody");
  if (body) {
    body.innerHTML = `
      <div class="transfer-row">
        <span class="role-label">현재 admin</span>
        <strong>${currentAdmin.username}</strong>
        <small>${currentAdmin.groupName || "—"}</small>
      </div>
      <div class="transfer-arrow">↓</div>
      <div class="transfer-row">
        <span class="role-label">새 admin</span>
        <strong>${target.username}</strong>
        <small>${target.groupName || "—"}</small>
      </div>
    `;
  }
  const input = $("#adminTransferConfirmInput");
  if (input) input.value = "";
  const submit = $("#adminTransferSubmitBtn");
  if (submit) submit.disabled = true;
  const modal = $("#adminTransferModal");
  if (modal) modal.hidden = false;
  setTimeout(() => input?.focus(), 60);
}

function closeAdminTransferModal() {
  _pendingAdminTransfer = null;
  const modal = $("#adminTransferModal");
  if (modal) modal.hidden = true;
}

function executeAdminTransfer() {
  if (!_pendingAdminTransfer) return;
  const target = siteInfo.members.find(x => x.id === _pendingAdminTransfer.targetId);
  const currentAdmin = siteInfo.members.find(x => x.id === _pendingAdminTransfer.currentAdminId);
  if (!target || !currentAdmin) {
    closeAdminTransferModal();
    showToast("권한 위임 대상이 변경되었습니다 — 다시 시도해 주세요.");
    return;
  }
  // 실제 권한 교환 — current admin은 manager로 강등(대상의 그룹 인계), 대상은 admin으로 승격
  currentAdmin.siteRole = "manager";
  currentAdmin.groupId  = target.groupId;
  currentAdmin.groupName = target.groupName;
  target.siteRole = "admin";
  target.groupId  = "";
  target.groupName = "—";
  renderSiteMgmt();
  renderMySiteRoles();
  closeAdminTransferModal();
  showToast(`'${target.username}'에게 admin 권한 위임 완료 · TRANSFER_ADMIN 확인됨`);
}

function bindAdminTransferModal() {
  const modal = $("#adminTransferModal");
  const input = $("#adminTransferConfirmInput");
  const submit = $("#adminTransferSubmitBtn");
  if (!modal || !input || !submit) return;
  // 입력 일치 시에만 위임 버튼 활성화 (대소문자 정확 일치)
  input.addEventListener("input", () => {
    submit.disabled = input.value !== ADMIN_TRANSFER_CONFIRM_TEXT;
  });
  // Enter 키로 제출 (활성화 상태일 때만)
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !submit.disabled) { e.preventDefault(); executeAdminTransfer(); }
    else if (e.key === "Escape") { e.preventDefault(); closeAdminTransferModal(); }
  });
  $("#adminTransferCloseBtn")?.addEventListener("click", closeAdminTransferModal);
  $("#adminTransferCancelBtn")?.addEventListener("click", closeAdminTransferModal);
  submit.addEventListener("click", executeAdminTransfer);
  // 배경 클릭 시 닫기 (다이얼로그 외부)
  modal.addEventListener("click", (e) => {
    if (e.target === modal) closeAdminTransferModal();
  });
}

// ===== Events =====
function bindEvents() {
  // Auth
  $$("[data-go-auth]").forEach(b => b.addEventListener("click", () => showAuth(b.dataset.goAuth)));

  $("#loginBtn").addEventListener("click", login);
  $("#loginUsername").addEventListener("keydown", e => { if (e.key === "Enter") login(); });
  $("#loginPassword").addEventListener("keydown", e => { if (e.key === "Enter") login(); });
  $("#logoutBtn").addEventListener("click", logout);

  // Password reset
  $("#pwSendBtn").addEventListener("click", () => {
    if (state.cooldown.pwReset > 0) return;
    $("#pwSendOk").hidden = false;
    $("#pwCooldown").hidden = false;
    startCooldown("pwReset", 60, n => $("#pwCooldown").innerHTML = `발송 대기: <strong>${n}</strong>초`);
  });
  const checkPwMatch = () => {
    const a = $("#pwNew").value, b = $("#pwConfirm").value;
    const ok = a && a === b;
    $("#pwMismatch").hidden = !(a && b && a !== b);
    $("#pwChangeBtn").disabled = !ok;
  };
  $("#pwNew").addEventListener("input", checkPwMatch);
  $("#pwConfirm").addEventListener("input", checkPwMatch);
  $("#pwChangeBtn").addEventListener("click", () => {
    showToast("비밀번호가 변경되었습니다. 기존 세션 폐기됨.");
    showAuth("login");
  });

  // Role switch (demo)
  $("#roleSelect").addEventListener("change", e => {
    state.currentUser.role = e.target.value;
    renderAccount();
    applyRoleVisibility();
    // 현재 화면이 새 권한에서 접근 불가면 대시보드로 자동 이동 (강제 로그아웃 X)
    if (!canAccessView(state.view)) {
      showToast(`현재 화면(${state.view})은 ${e.target.value} 권한으로 접근 불가 → 대시보드로 이동.`);
      switchView("dashboard");
    }
    renderJobEditList();
    renderJobEdit();
    renderJobRun();
    renderMySiteRoles();
    showToast(`역할이 ${e.target.value}로 전환되었습니다.`);
  });

  // Nav
  $$(".nav-item").forEach(n => n.addEventListener("click", () => switchView(n.dataset.view)));
  $$("[data-view-link]").forEach(b => b.addEventListener("click", () => switchView(b.dataset.viewLink)));

  // 사이드바 토글 — 브랜드(로고) 클릭 시 축소/확장. 축소 상태에서는 아이콘만 노출.
  // 첫 진입 시 nav 아이템에 title을 채워, 축소 상태 호버 시 라벨 툴팁 노출.
  $$(".nav-item").forEach(btn => {
    if (btn.title) return;
    const labelSpan = btn.querySelector("span:not(.ico)");
    if (!labelSpan) return;
    // small(WS-XXX) 제외한 메인 텍스트만 추출
    const main = (labelSpan.childNodes[0]?.textContent || labelSpan.textContent || "").trim();
    if (main) btn.title = main;
  });
  $(".brand")?.addEventListener("click", () => {
    $("#appShell")?.classList.toggle("sidebar-collapsed");
  });

  // (구) 하단 status-bar 버튼들 — 제거됨. 다른 화면이 같은 ID 재사용 시 대비 옵셔널.
  $("#statusBarRunBtn")?.addEventListener("click", () => { runJob(); renderStatusBar(); });
  $("#statusBarStopBtn")?.addEventListener("click", () => {
    stopJob(); renderStatusBar();
    showToast("⛔ 중단 명령 발행");
  });
  $("#statusBarStepBtn")?.addEventListener("click", () => {
    showToast("다음 단계 진행 (단일 단계) — 실제 API: POST /jobs/{id}/steps/next");
  });
  $("#statusBarSpeedDown")?.addEventListener("click", () => setSpeed(state.speed - 1));
  $("#statusBarSpeedUp")?.addEventListener("click",   () => setSpeed(state.speed + 1));
  // 실시간 제어(3D 패널 헤드) / 작업 실행 STEP 3 — 5% 단위 증감 (state.speed 공유)
  $("#controlSpeedDown")?.addEventListener("click", () => setSpeed(state.speed - 5));
  $("#controlSpeedUp")?.addEventListener("click",   () => setSpeed(state.speed + 5));
  $("#runSpeedDown")?.addEventListener("click",     () => setSpeed(state.speed - 5));
  $("#runSpeedUp")?.addEventListener("click",       () => setSpeed(state.speed + 5));

  // ===== Free Drive =====
  $("#freeDriveEnableBtn")?.addEventListener("click", () => {
    if (!confirm("⚠ Free Drive 활성?\n실제 API: ROBOT-015 POST /robots/{id}/free-drive/enable\nIdempotency-Key + confirmText=ENABLE_FREE_DRIVE 필요")) return;
    const sec = parseInt($("#freeDriveTimeoutInput").value, 10) || 120;
    const now = new Date();
    const exp = new Date(now.getTime() + sec * 1000);
    freeDriveState.active = true;
    freeDriveState.startedAt = now.toISOString().slice(0, 16).replace("T", " ");
    freeDriveState.expiresAt = exp.toISOString().slice(0, 16).replace("T", " ");
    freeDriveState.lastEnabledAt = freeDriveState.startedAt;
    renderFreeDrive();
    showToast(`🔓 Free Drive 활성 — ${sec}초 후 자동 해제 (RB-007)`);
  });
  $("#freeDriveDisableBtn")?.addEventListener("click", () => {
    freeDriveState.active = false;
    freeDriveState.startedAt = null;
    freeDriveState.expiresAt = null;
    renderFreeDrive();
    showToast("🔒 Free Drive 비활성 — auditLogs.action=FREE_DRIVE_DISABLE");
  });

  // ===== Preset Positions =====
  $("#addPresetBtn")?.addEventListener("click", () => showToast("PRESET-002 POST /robots/{id}/presets — 모달 생성 예정"));
  // 프리셋 변경 토글
  $("#presetEditToggleBtn")?.addEventListener("click", () => {
    state.presetEditMode = !state.presetEditMode;
    renderPresets();
  });
  $("#presetList")?.addEventListener("click", e => {
    // 편집 모드: 제거(−) 버튼
    const remove = e.target.closest("[data-remove-preset]");
    if (remove) {
      const id = remove.dataset.removePreset;
      const idx = presets.findIndex(p => p.id === id);
      if (idx >= 0) {
        const removed = presets[idx];
        presets.splice(idx, 1);
        renderPresets();
        showToast(`프리셋 "${removed.name}" 제거됨`);
      }
      return;
    }
    // 편집 모드: + 추가 카드
    if (e.target.closest("#presetAddCardBtn")) {
      const focusId = state.focusRobotId;
      const focus = robots.find(r => r.id === focusId);
      if (!focus) return;
      const order = presets.filter(p => p.robotId === focusId).length;
      const newPreset = {
        id: "p-" + Date.now(),
        robotId: focusId,
        name: `새 프리셋 ${order + 1}`,
        description: `현재 TCP X${focus.tcp.x} Y${focus.tcp.y} Z${focus.tcp.z}`,
        isHome: false,
        displayOrder: order,
        iconName: "pin",
      };
      presets.push(newPreset);
      renderPresets();
      showToast(`프리셋 "${newPreset.name}" 추가됨`);
      return;
    }
    // 일반 모드: ▶ 호출
    const recall = e.target.closest("[data-recall-preset]");
    if (recall) {
      const focus = getFocus();
      if (focus && guardMaintenance(focus)) return;  // 점검 모드 OFF 시 차단
      if (focus && guardFreeDrive(focus)) return;    // 프리드라이브 활성 중 호출 차단
      const p = presets.find(x => x.id === recall.dataset.recallPreset);
      if (p) showToast(`▶ '${p.name}' 호출 — 안전 한계 검증 후 모션 명령 발행`);
    }
    // (구) 일반 모드 삭제 버튼 — 편집 모드로 전환되어 일반 흐름에선 더 이상 노출되지 않으나 호환 유지
    const del = e.target.closest("[data-delete-preset]");
    if (del) {
      if (!isAdminRole(state.currentUser.role)) { showToast("관리자 권한이 필요합니다."); return; }
      const idx = presets.findIndex(x => x.id === del.dataset.deletePreset);
      if (idx >= 0) { presets.splice(idx, 1); renderPresets(); showToast("프리셋 삭제됨."); }
    }
  });

  // ===== Safety Limits =====
  $("#addSafetyLimitBtn")?.addEventListener("click", () => {
    if (!isAdminRole(state.currentUser.role)) { showToast("admin 권한이 필요합니다."); return; }
    showToast("SAFETY-002 POST /robots/{id}/safety-limits — 모델 최대값 초과 시 SAFETY_002 거부");
  });

  // ===== Job Versions / Templates / Operator Inputs / Modules =====
  $("#addVersionBtn")?.addEventListener("click", () => showToast("작업 스냅샷 생성 — jobVersions INSERT"));
  $("#versionList")?.addEventListener("click", e => {
    const r = e.target.closest("[data-restore-version]");
    if (r) showToast(`v${r.dataset.restoreVersion} 복구 — 새 jobVersion으로 저장`);
  });
  $("#useTemplateBtn")?.addEventListener("click", () => showToast("템플릿 선택 모달 (jobTemplateParameters 입력 후 jobs INSERT)"));
  $("#addOperatorInputBtn")?.addEventListener("click", () => showToast("작업자 입력 항목 추가 모달"));
  $("#addModuleBtn")?.addEventListener("click", () => showToast("jobModules INSERT — 모듈 추가"));

  // ===== Site Management =====
  $("#siteMemberStatusFilter")?.addEventListener("change", renderSiteMgmt);
  $("#siteMemberRows")?.addEventListener("click", e => {
    const roleBtn = e.target.closest("[data-site-role]");
    const transfer = e.target.closest("[data-site-transfer]");
    const rm = e.target.closest("[data-site-remove]");
    if (roleBtn) {
      const m = siteInfo.members.find(x => x.id === roleBtn.dataset.siteMember);
      if (!m) return;
      m.siteRole = roleBtn.dataset.siteRole;
      const group = siteInfo.groups[0];
      m.groupId = group.id;
      m.groupName = group.name;
      renderSiteMgmt();
      renderMySiteRoles();
      showToast("SITE-012 PATCH /api/v1/sites/{siteId}/members/{memberId}/role");
    }
    if (transfer) {
      const target = siteInfo.members.find(x => x.id === transfer.dataset.siteTransfer);
      const currentAdmin = siteInfo.members.find(x => x.siteRole === "admin");
      if (!target || !currentAdmin) return;
      if (!target.groupId) {
        showToast("위임 대상은 기존 그룹 소속이어야 합니다.");
        return;
      }
      // 즉시 위임하지 않고 확인 모달 오픈 — TRANSFER_ADMIN 입력 일치 시에만 실행
      openAdminTransferModal(target, currentAdmin);
    }
    if (rm) {
      const idx = siteInfo.members.findIndex(x => x.id === rm.dataset.siteRemove);
      if (idx >= 0) {
        siteInfo.members.splice(idx, 1);
        renderSiteMgmt();
        renderMySiteRoles();
        showToast("SITE-019 DELETE /api/v1/sites/{siteId}/members/{memberId}");
      }
    }
  });
  $("#siteAddMemberBtn")?.addEventListener("click", () => {
    const username = $("#siteAddMemberUsername")?.value.trim();
    // 직접 추가는 manager 한정 (worker는 회원가입/초대 플로우로 추가, admin은 SITE-020 위임만)
    const siteRole = "manager";
    const groupId = $("#siteAddMemberGroup")?.value || siteInfo.groups[0]?.id || "";
    const group = siteInfo.groups.find(g => g.id === groupId);
    if (!username) {
      showToast("추가할 사용자 ID를 입력하세요.");
      return;
    }
    if (!group) {
      showToast("연동할 그룹을 선택하세요.");
      return;
    }
    if (siteInfo.members.some(m => m.username === username)) {
      showToast("이미 등록된 멤버입니다.");
      return;
    }
    siteInfo.members.push({
      id: `sm${Date.now()}`,
      username,
      siteRole,
      status: "ACTIVE",
      groupId,
      groupName: group.name,
      approvedBy: state.currentUser.username,
    });
    $("#siteAddMemberUsername").value = "";
    renderSiteMgmt();
    showToast(`매니저 '${username}' ↔ '${group.name}' 추가 — SITE-018 + INSERT user_group`);
  });

  // ===== 그룹 추가 (SITE-021 POST /api/v1/sites/{siteId}/groups) =====
  $("#addGroupBtn")?.addEventListener("click", () => {
    const nameEl = $("#newGroupName");
    const descEl = $("#newGroupDesc");
    const name = (nameEl?.value || "").trim();
    const desc = (descEl?.value || "").trim();
    if (!name) { showToast("그룹명을 입력하세요."); nameEl?.focus(); return; }
    if (siteInfo.groups.some(g => g.name === name)) {
      showToast(`'${name}' 그룹이 이미 존재합니다.`);
      return;
    }
    const newId = `grp-${Date.now()}`;
    siteInfo.groups.push({ id: newId, name, description: desc || "", managerCount: 0, workerCount: 0 });
    if (nameEl) nameEl.value = "";
    if (descEl) descEl.value = "";
    renderSiteMgmt();
    showToast(`그룹 '${name}' 추가됨 — SITE-021 POST /groups`);
  });

  // ===== 그룹 카드 내부 액션 위임: 삭제 / 매니저 연동 / 매니저 해제 =====
  $("#siteGroupList")?.addEventListener("click", (e) => {
    // 그룹 삭제
    const delBtn = e.target.closest("[data-delete-group]");
    if (delBtn && !delBtn.disabled) {
      const gid = delBtn.dataset.deleteGroup;
      const g = siteInfo.groups.find(x => x.id === gid);
      if (!g) return;
      if (!confirm(`'${g.name}' 그룹을 삭제할까요?\nSITE-024 DELETE /groups/${gid} · confirmText="DELETE_GROUP"`)) return;
      siteInfo.groups = siteInfo.groups.filter(x => x.id !== gid);
      renderSiteMgmt();
      showToast(`그룹 '${g.name}' 삭제 — SITE-024`);
      return;
    }
    // 매니저 연동 해제 (user_group DELETE)
    const unlinkBtn = e.target.closest("[data-unlink-manager]");
    if (unlinkBtn) {
      const memberId = unlinkBtn.dataset.unlinkManager;
      const m = siteInfo.members.find(x => x.id === memberId);
      if (!m) return;
      const groupName = m.groupName;
      m.groupId = "";
      m.groupName = "—";
      renderSiteMgmt();
      renderMySiteRoles();
      showToast(`${m.username} ↔ '${groupName}' 연동 해제 — DELETE user_group`);
      return;
    }
    // 매니저 연동 추가 (user_group INSERT) — + 매니저 연동 버튼
    const addBtn = e.target.closest("[data-add-manager-to]");
    if (addBtn) {
      const gid = addBtn.dataset.addManagerTo;
      const g = siteInfo.groups.find(x => x.id === gid);
      const sel = $("#siteGroupList").querySelector(`select.group-add-manager-sel[data-group="${gid}"]`);
      const memberId = sel?.value;
      const m = siteInfo.members.find(x => x.id === memberId);
      if (!g || !m) return;
      m.groupId = g.id;
      m.groupName = g.name;
      renderSiteMgmt();
      renderMySiteRoles();
      showToast(`${m.username} ↔ '${g.name}' 연동 — INSERT user_group`);
      return;
    }
  });

  // ===== admin 권한 위임 확인 모달 (SITE-020 TRANSFER_ADMIN) =====
  bindAdminTransferModal();

  // ===== Tool & I/O =====
  $("#addToolBtn")?.addEventListener("click", () => showToast("TOOL-002 POST /admin/robot-tools"));
  $("#saveToolCfgBtn")?.addEventListener("click", () => showToast("Tool Configuration 저장 — toolConfigurations"));
  $("#addIoMappingBtn")?.addEventListener("click", () => showToast("IO-003 POST /admin/io-mappings"));

  // ===== Agent =====
  $("#newAgentConvBtn")?.addEventListener("click", () => showToast("AGENT-002 POST /agent/conversations"));
  $("#agentConvList")?.addEventListener("click", e => {
    const c = e.target.closest("[data-agent-conv]");
    if (c) { state.selectedAgentConvId = c.dataset.agentConv; renderAgent(); }
  });
  $("#agentSendBtn")?.addEventListener("click", () => {
    const txt = $("#agentInputBox").value.trim();
    if (!txt) return;
    const conv = agentConvs.find(c => c.id === state.selectedAgentConvId);
    if (conv) {
      conv.messages.push({ role: "operator", content: txt });
      conv.messages.push({ role: "ASSISTANT", content: "(에이전트 응답 mock — 실제 API: AGENT-005 POST /agent/conversations/{id}/messages)" });
      $("#agentInputBox").value = "";
      renderAgent();
    }
  });
  $("#agentSuggestionList")?.addEventListener("click", e => {
    const a = e.target.closest("[data-suggestion-accept]");
    const r = e.target.closest("[data-suggestion-reject]");
    if (a) showToast("AGENT-009 PATCH /agent/suggestions/{id}/accept — Idempotency=AGENT_ACCEPT, generatedJobId 연결");
    if (r) showToast("AGENT-008 PATCH /agent/suggestions/{id}/reject");
  });

  // ===== Notification Channels =====
  $("#addChannelBtn")?.addEventListener("click", () => showToast("NOTIF-002 POST /me/notification-channels — EMAIL은 검증 메일 발송"));
  $("#channelList")?.addEventListener("click", e => {
    const t = e.target.closest("[data-channel-toggle]");
    const d = e.target.closest("[data-channel-delete]");
    if (t) { const c = notificationChannels.find(x => x.id === t.dataset.channelToggle); if (c) { c.enabled = !c.enabled; renderNotifChannels(); showToast(`채널 ${c.enabled ? "활성" : "비활성"}`); } }
    if (d) { const idx = notificationChannels.findIndex(x => x.id === d.dataset.channelDelete); if (idx >= 0) { notificationChannels.splice(idx, 1); renderNotifChannels(); showToast("채널 삭제"); } }
  });

  // ===== Deliveries =====
  $("#deliveryStatusFilter")?.addEventListener("change", renderDeliveries);

  // Speed 직접 입력 모드 — 디스플레이 클릭 → input 표시 → blur/Enter 시 적용
  // 상단(top) + 하단(statusBar) 두 위젯 공통 흐름 + 소수점/지수 키 차단(정수만)
  const blockNonInteger = (e) => {
    if (e.key === "." || e.key === "," || e.key === "e" || e.key === "E" || e.key === "+" || e.key === "-") {
      e.preventDefault();
    }
  };
  const bindSpeedEditor = (displayId, inputId) => {
    const display = $("#" + displayId);
    const input = $("#" + inputId);
    if (!display || !input) return;
    const enter = () => {
      input.value = state.speed;
      display.hidden = true;
      input.hidden = false;
      input.focus();
      input.select();
    };
    const commit = (apply) => {
      if (apply) {
        // 입력값에서 소수점/+- 등 정수 외 문자 제거 후 정수 변환
        const sanitized = String(input.value).replace(/[^\d]/g, "");
        const v = parseInt(sanitized, 10);
        if (!Number.isNaN(v)) setSpeed(v);
      }
      input.hidden = true;
      display.hidden = false;
    };
    display.addEventListener("click", enter);
    input.addEventListener("blur", () => commit(true));
    input.addEventListener("keydown", (e) => {
      if (e.key === "Enter")       { e.preventDefault(); commit(true); }
      else if (e.key === "Escape") { e.preventDefault(); commit(false); }
      else { blockNonInteger(e); }
    });
    // 붙여넣기 시 소수점 등 정수 외 문자 제거
    input.addEventListener("input", () => {
      const cleaned = String(input.value).replace(/[^\d]/g, "");
      if (cleaned !== input.value) input.value = cleaned;
    });
  };
  bindSpeedEditor("statusBarSpeedDisplay", "statusBarSpeedInput");
  bindSpeedEditor("controlSpeedDisplay",   "controlSpeedInput");
  bindSpeedEditor("runSpeedDisplay",       "runSpeedInput");

  // Focus selection — focusRobotSelect는 상단에서 제거됨. 다른 화면이 같은 ID 재사용 시 대비 옵셔널.
  $("#focusRobotSelect")?.addEventListener("change", e => {
    state.focusRobotId = e.target.value;
    renderRobots();
    renderFleetStrip();
  });
  $("#fleetStrip")?.addEventListener("click", e => {
    const btn = e.target.closest("[data-fleet]");
    if (!btn) return;
    state.focusRobotId = btn.dataset.fleet;
    renderRobots();
    renderFleetStrip();
  });
  // 대시보드 로봇 카드 그리드 — 카드 클릭으로 선택 토글 / → 버튼은 실시간 제어로 이동 / ■ 버튼은 단일 로봇 정지
  $("#robotCardGrid").addEventListener("click", e => {
    const stopBtn = e.target.closest("[data-stop-robot]");
    if (stopBtn) {
      e.stopPropagation();
      if (stopBtn.disabled) return;
      const r = robots.find(x => x.id === stopBtn.dataset.stopRobot);
      if (!r) return;
      // 단일 로봇 정지: 작업 중인 로봇만 IDLE로 전환 (mqtt는 유지)
      r.status = "IDLE";
      r.job = "준비 완료";
      renderRobots();
      renderFleetStrip();
      showToast(`${r.name} 정지 명령 전송`);
      return;
    }
    const gotoBtn = e.target.closest("[data-goto-robot]");
    if (gotoBtn) {
      e.stopPropagation();
      state.focusRobotId = gotoBtn.dataset.gotoRobot;  // 도착 시 해당 로봇이 포커스되도록
      switchView("control");
      return;
    }
    const card = e.target.closest("[data-robot-card]");
    if (!card) return;
    // 카드 본문 어느 곳을 클릭해도 일괄 정지 대상 선택 토글 (정지/상세 버튼은 위에서 stopPropagation 처리)
    const id = card.dataset.robotCard;
    const willBeChecked = !state.selectedRobotIds.includes(id);
    state.selectedRobotIds = willBeChecked
      ? [...new Set([...state.selectedRobotIds, id])]
      : state.selectedRobotIds.filter(x => x !== id);
    // 대시보드 로봇 선택은 작업 실행 STEP 2의 로봇 선택과 분리 — renderJobRun 호출하지 않음
    renderRobots(); renderFleetStrip();
  });

  // 대시보드 카드 그리드 — 전체 선택 / 선택 해제 버튼 (오프라인 포함 모두 선택)
  $("#fleetSelectAllBtn")?.addEventListener("click", () => {
    state.selectedRobotIds = getVisibleRobots().map(r => r.id);
    renderRobots(); renderFleetStrip();
    showToast(`전체 ${state.selectedRobotIds.length}대 일괄 선택.`);
  });
  $("#fleetClearBtn")?.addEventListener("click", () => {
    state.selectedRobotIds = [];
    renderRobots(); renderFleetStrip();
  });
  // (구) controlRobotRail — 실시간 제어 화면에서 제거됨. 다른 화면이 동일 ID 재사용 시 대비 옵셔널.
  $("#controlRobotRail")?.addEventListener("click", e => {
    const f = e.target.closest("[data-focus-robot]")?.dataset.focusRobot;
    if (!f) return;
    state.focusRobotId = f;
    renderRobots();
    renderFleetStrip();
  });
  // 상단 topbar 좌측 — 실시간 제어 화면 전용 포커스 로봇 셀렉트
  $("#topFocusRobotSelect")?.addEventListener("change", e => {
    state.focusRobotId = e.target.value;
    renderRobots();
    renderFleetStrip();
  });

  // (구) Fleet bar 버튼 — 대시보드에서 제거됨. 다른 화면에서 동일 ID 사용 시 대비해 옵셔널 체이닝 유지
  $("#selectAllOnlineBtn")?.addEventListener("click", () => {
    state.selectedRobotIds = robots.filter(r => r.mqtt === "CONNECTED").map(r => r.id);
    renderRobots(); renderFleetStrip();
    showToast(`온라인 ${state.selectedRobotIds.length}대 일괄 선택.`);
  });
  $("#clearSelectionBtn")?.addEventListener("click", () => {
    state.selectedRobotIds = [];
    renderRobots(); renderFleetStrip();
  });

  // Batch buttons
  $$('[data-batch]').forEach(b => b.addEventListener("click", () => {
    const action = b.dataset.batch;
    if (action === "stop") stopJob();
    if (action === "run") runJob();
    showToast(`${state.selectedRobotIds.length}대에 ${action.toUpperCase()} 명령 전송`);
  }));

  // (구) Manual jog [data-jog] / [data-action] 패널 제거됨. 다른 화면 재사용 시 대비 옵셔널.
  $$("[data-jog]").forEach(b => b.addEventListener("click", () => {
    showToast(`${getFocus().name} · ${b.dataset.jog} jog command`);
  }));
  // 실시간 제어 우측 패널 탭 전환 (TCP / 조인트 / 빠른실행)
  $$(".control-tab").forEach(tab => tab.addEventListener("click", () => {
    const target = tab.dataset.controlTab;
    $$(".control-tab").forEach(t => t.classList.toggle("active", t === tab));
    $$(".control-tab-pane").forEach(p => p.classList.toggle("active", p.dataset.tabPane === target));
  }));

  // TCP 탭 — 기준 좌표계 셀렉트 (BASE / TOOL)
  const tcpFrameSel = $("#tcpFrameSelect");
  if (tcpFrameSel) {
    tcpFrameSel.value = state.tcpFrame || "base";
    tcpFrameSel.addEventListener("change", e => {
      state.tcpFrame = e.target.value;
      const label = state.tcpFrame === "tool" ? "툴 (TOOL)" : "베이스 (BASE)";
      showToast(`TCP 기준 좌표계: ${label}`);
    });
  }

  // 조인트 탭 J1~J6 ±0.1° — 누르고 있으면 연속 조정 (홀딩 시 빠른 변화)
  bindHoldRepeat("[data-joint-jog]", (btn, { isFirst }) => {
    const focus = getFocus();
    if (!focus) return;
    if (guardMaintenance(focus)) return;      // 점검 모드 OFF 시 차단
    if (guardFreeDrive(focus)) return;        // 프리드라이브 활성 중 차단
    const code = btn.dataset.jointJog;        // "0+", "3-" 등
    const idx  = parseInt(code, 10);
    const sign = code.endsWith("+") ? 1 : -1;
    const STEP = 0.1;                          // 0.1° 단위 미세 조정
    if (!Array.isArray(focus.joints)) return;
    // 부동소수 누적 오차 제거: 0.1 단위로 라운딩
    focus.joints[idx] = Math.round(((focus.joints[idx] || 0) + sign * STEP) * 10) / 10;
    renderRobots();
    if (isFirst) showToast(`${focus.name} J${idx + 1} ${sign > 0 ? "+" : "−"}${STEP}° (홀딩 시 연속)`);
  });

  // 빠른 실행 탭 — 카드 클릭 위임 (카드 동적 렌더되므로 그리드에 위임)
  // 프리드라이브 토글은 가드 제외 (꺼야 다시 동작 가능). − 제거 / + 추가는 별도 분기.
  $("#quickActionGrid")?.addEventListener("click", e => {
    // 편집 모드: 카드의 − 제거 버튼
    const removeBtn = e.target.closest("[data-remove-quick]");
    if (removeBtn) {
      e.stopPropagation();
      const id = removeBtn.dataset.removeQuick;
      const removed = state.quickActions.find(qa => qa.id === id);
      state.quickActions = state.quickActions.filter(qa => qa.id !== id);
      renderRobots();
      showToast(`'${removed?.title || id}' 카드 제거됨`);
      return;
    }
    // 편집 모드: + 추가 카드 (현재 TCP/조인트 캡처)
    if (e.target.closest("#quickActionAddBtn")) {
      const focus = getFocus();
      if (!focus) return;
      const customCount = state.quickActions.filter(qa => qa.kind === "recall-pose").length;
      state.quickActions.push({
        id: "qa-recall-" + Date.now(),
        kind: "recall-pose",
        icon: "📍",
        title: `사용자 프리셋 ${customCount + 1}`,
        desc: `TCP X${focus.tcp.x} Y${focus.tcp.y} Z${focus.tcp.z}`,
        pose: { tcp: { ...focus.tcp }, joints: [...focus.joints] },
      });
      renderRobots();
      showToast("현재 위치를 새 프리셋으로 저장했습니다");
      return;
    }
    // 일반 모드: 카드 액션 실행
    const card = e.target.closest("[data-quick]");
    if (!card) return;
    const focus = getFocus();
    if (!focus) return;
    const action = card.dataset.quick;
    // 점검 모드 OFF 시 차단. save-pose(이동 없는 캡처)만 예외 허용.
    if (action !== "save-pose" && guardMaintenance(focus)) return;
    // 프리드라이브 ON 시 동작 차단. 단 토글(off로 복귀)과 save-pose(현재 위치 캡처는 이동 없음)는 허용.
    if (action !== "freedrive-toggle" && action !== "save-pose" && guardFreeDrive(focus)) return;

    if (action === "gripper-open") {
      focus.gripper = { ...focus.gripper, state: "OPEN", angle: 30 };
      renderRobots();
      showToast(`${focus.name} · 그리퍼 열기`);
    } else if (action === "gripper-close") {
      focus.gripper = { ...focus.gripper, state: "CLOSE", angle: 0 };
      renderRobots();
      showToast(`${focus.name} · 그리퍼 닫기`);
    } else if (action === "home") {
      focus.tcp = { x: 0, y: 0, z: 340, rx: 0, ry: 0, rz: 0 };
      focus.joints = [0, -90, 90, 0, 0, 0];
      renderRobots();
      showToast(`${focus.name} · 홈 위치 이동`);
    } else if (action === "ready") {
      focus.tcp = { x: 200, y: 0, z: 250, rx: 0, ry: 90, rz: 0 };
      focus.joints = [0, -45, 90, -45, 0, 0];
      renderRobots();
      showToast(`${focus.name} · 준비 자세 이동`);
    } else if (action === "freedrive-toggle") {
      focus.freeDriveOn = !focus.freeDriveOn;
      renderRobots();
      showToast(`${focus.name} · 프리드라이브 ${focus.freeDriveOn ? "활성 (모터 락 해제)" : "비활성 (모터 락)"}`);
    } else if (action === "save-pose") {
      // 현재 TCP/조인트를 새 recall-pose 카드로 추가 (편집 모드 + 카드와 동일 동작)
      const customCount = state.quickActions.filter(qa => qa.kind === "recall-pose").length;
      state.quickActions.push({
        id: "qa-recall-" + Date.now(),
        kind: "recall-pose",
        icon: "📍",
        title: `사용자 프리셋 ${customCount + 1}`,
        desc: `TCP X${focus.tcp.x} Y${focus.tcp.y} Z${focus.tcp.z}`,
        pose: { tcp: { ...focus.tcp }, joints: [...focus.joints] },
      });
      renderRobots();
      showToast(`${focus.name} · 현재 위치를 새 프리셋으로 저장`);
    } else if (action === "recall-pose") {
      // 사용자 정의 프리셋 카드 — 저장된 TCP/조인트로 이동
      const id = card.dataset.quickId;
      const qa = state.quickActions.find(x => x.id === id);
      if (!qa?.pose) return;
      focus.tcp = { ...qa.pose.tcp };
      focus.joints = [...qa.pose.joints];
      renderRobots();
      showToast(`${focus.name} · '${qa.title}' 위치로 이동`);
    }
  });

  // 빠른실행 카드 편집 모드 토글
  $("#quickActionEditToggleBtn")?.addEventListener("click", () => {
    state.quickActionEditMode = !state.quickActionEditMode;
    renderRobots();
  });

  // 단일 로봇 축 미세 조정 — 원형 ± 버튼 (누르고 있으면 연속 조정)
  // 위치(X/Y/Z): ±10mm / 회전(RX/RY/RZ): ±5°
  bindHoldRepeat("[data-axis-jog]", (btn, { isFirst }) => {
    const focus = getFocus();
    if (!focus) return;
    if (guardMaintenance(focus)) return;        // 점검 모드 OFF 시 차단
    if (guardFreeDrive(focus)) return;          // 프리드라이브 활성 중 차단
    const code = btn.dataset.axisJog;          // 예: "X+", "RY-", "Z+"
    const sign = code.endsWith("+") ? 1 : -1;
    const isRot = code.startsWith("R");        // 회전축 여부
    const key = isRot ? code.slice(0, 2).toLowerCase() : code[0].toLowerCase();
    const STEP = isRot ? 5 : 10;
    const unit = isRot ? "°" : "mm";
    focus.tcp[key] = (focus.tcp[key] || 0) + sign * STEP;
    renderRobots();
    if (isFirst) {
      const axisLabel = isRot ? code.slice(0, 2) : code[0];
      showToast(`${focus.name} TCP ${axisLabel} ${sign > 0 ? "+" : "−"}${STEP}${unit} (홀딩 시 연속)`);
    }
  });
  $$("[data-action]").forEach(b => b.addEventListener("click", () => {
    const action = b.dataset.action;
    if (action === "stt") return; // 음성 트리거는 별도 핸들러가 처리
    if (action === "stop") stopJob();
    showToast(`${getFocus().name} · ${b.textContent.trim()}`);
  }));

  // Voice + emergency
  // ===== Voice / STT =====
  const handleVoiceTrigger = () => {
    if (voiceState.mode === "PTT") toggleVoicePTT();
    else toggleVoiceMute();
  };
  $("#voiceBtn").addEventListener("click", handleVoiceTrigger);
  $("#voiceTriggerBtn")?.addEventListener("click", handleVoiceTrigger);
  $("#voiceModeSelect")?.addEventListener("change", (e) => {
    setVoiceMode(e.target.value);
    showToast(`🎙 모드 전환: ${e.target.value === "PTT" ? "PTT (입력 시작/종료)" : "상시 청취 (음소거 ON/OFF)"}`);
  });
  $("#voiceSimulateBtn")?.addEventListener("click", () => {
    const text = pickRandomUtterance();
    handleRecognizedUtterance(text);
  });
  // WS-003 Manual control 패널의 🎙 버튼도 동일 동작
  $$('[data-action="stt"]').forEach(b => b.addEventListener("click", handleVoiceTrigger));
  $("#emergencyBtn").addEventListener("click", () => {
    stopJob();
    showToast(`■ 정지 명령을 fleet 전체(${robots.length}대)에 발행`);
  });
  // 상단 power 버튼 — 선택 로봇 통신 연결/해제 토글
  $("#powerBtn")?.addEventListener("click", togglePowerForSelected);

  // WS-004 Job edit — 단계 선택
  $("#jobStepList").addEventListener("click", e => {
    const item = e.target.closest("[data-step-id]");
    if (!item) return;
    state.selectedStepId = +item.dataset.stepId;
    renderJobEdit();
  });

  // WS-004 Job edit — 드래그앤드롭으로 단계 순서 변경 (HTML5 native DnD)
  // ERD: jobSteps.stepOrder를 1부터 재할당 + (jobId, stepOrder) UNIQUE 유지
  let dragSourceIndex = null;
  $("#jobStepList").addEventListener("dragstart", e => {
    const item = e.target.closest("[data-step-index]");
    if (!item) return;
    dragSourceIndex = parseInt(item.dataset.stepIndex, 10);
    item.classList.add("dragging");
    e.dataTransfer.effectAllowed = "move";
    // Firefox 호환을 위해 빈 데이터라도 set 필요
    try { e.dataTransfer.setData("text/plain", String(dragSourceIndex)); } catch (_) {}
  });
  $("#jobStepList").addEventListener("dragend", e => {
    const item = e.target.closest("[data-step-index]");
    if (item) item.classList.remove("dragging");
    $$("#jobStepList .step-item.drag-over-top, #jobStepList .step-item.drag-over-bottom")
      .forEach(el => el.classList.remove("drag-over-top", "drag-over-bottom"));
    dragSourceIndex = null;
  });
  $("#jobStepList").addEventListener("dragover", e => {
    e.preventDefault();
    e.dataTransfer.dropEffect = "move";
    const item = e.target.closest("[data-step-index]");
    if (!item || dragSourceIndex === null) return;
    // 마우스 위치 기준으로 drop이 항목 위/아래 어디에 들어갈지 표시
    const rect = item.getBoundingClientRect();
    const before = (e.clientY - rect.top) < rect.height / 2;
    $$("#jobStepList .step-item")
      .forEach(el => el.classList.remove("drag-over-top", "drag-over-bottom"));
    item.classList.add(before ? "drag-over-top" : "drag-over-bottom");
  });
  $("#jobStepList").addEventListener("dragleave", e => {
    // 컨테이너 밖으로 빠진 경우만 해제
    if (e.target === e.currentTarget) {
      $$("#jobStepList .step-item.drag-over-top, #jobStepList .step-item.drag-over-bottom")
        .forEach(el => el.classList.remove("drag-over-top", "drag-over-bottom"));
    }
  });
  $("#jobStepList").addEventListener("drop", e => {
    e.preventDefault();
    const target = e.target.closest("[data-step-index]");
    if (!target || dragSourceIndex === null) return;
    const targetIdx = parseInt(target.dataset.stepIndex, 10);
    const rect = target.getBoundingClientRect();
    const before = (e.clientY - rect.top) < rect.height / 2;
    let insertAt = before ? targetIdx : targetIdx + 1;
    // 같은 위치로 드롭이면 무시
    if (insertAt === dragSourceIndex || insertAt === dragSourceIndex + 1) return;
    reorderJobSteps(dragSourceIndex, insertAt);
  });

  $("#stepCommandGrid").addEventListener("click", e => {
    const card = e.target.closest("[data-add-step-type]");
    if (!card) return;
    addJobStep(card.dataset.addStepType);
  });

  $("#closeStepPaletteBtn").addEventListener("click", () => {
    state.stepPaletteOpen = false;
    renderStepCommandPalette();
  });
  $("#stepCommandPalette").addEventListener("click", e => {
    if (e.target !== e.currentTarget) return;
    state.stepPaletteOpen = false;
    renderStepCommandPalette();
  });
  $("#saveStepBtn").addEventListener("click", saveSelectedStep);

  // 작업 목록 — 선택 / admin 삭제
  $("#jobEditList").addEventListener("click", e => {
    const delBtn = e.target.closest("[data-admin-delete-job]");
    if (delBtn) {
      e.stopPropagation();
      if (!isAdminRole(state.currentUser.role)) {
        showToast("admin 권한이 필요합니다.");
        return;
      }
      const id = delBtn.dataset.adminDeleteJob;
      const job = jobs.find(j => j.id === id);
      if (!job) return;
      const ok = confirm(`'${job.name}' (소유자 ${job.ownerUsername}) 작업을 삭제할까요?\n실제 API: DELETE /jobs/${id} · confirmText="DELETE_JOB"`);
      if (!ok) return;
      const idx = jobs.findIndex(j => j.id === id);
      jobs.splice(idx, 1);
      if (state.selectedJobId === id) state.selectedJobId = null;
      renderJobEditList();
      renderJobEdit();
      renderJobRun();
      showToast(`작업 '${job.name}' 삭제됨 (admin, 소유자 ${job.ownerUsername}).`);
      return;
    }
    const card = e.target.closest("[data-edit-job]");
    if (!card) return;
    state.selectedJobId = card.dataset.editJob;
    state.selectedStepId = 1;
    renderJobEditList();
    renderJobEdit();
  });

  // (구) 사용자 필터 — 셀렉트 자체가 사라졌지만 다른 화면에서 동일 ID 재사용 시 대비 옵셔널
  $("#jobOwnerFilter")?.addEventListener("change", renderJobEditList);
  // 신규: 그룹·로봇 2 셀렉트 필터 — 작업은 로봇에 연결됨
  $("#jobGroupFilter")?.addEventListener("change", e => {
    state.jobGroupFilter = e.target.value;
    state.jobRobotFilter = ""; // 그룹 바뀌면 로봇 초기화
    renderJobEditList();
  });
  $("#jobRobotFilter")?.addEventListener("change", e => {
    state.jobRobotFilter = e.target.value;
    renderJobEditList();
  });

  $("#newJobBtn").addEventListener("click", () => {
    const me = state.currentUser.username;
    const newId = `job-${Date.now()}`;
    const now = new Date().toISOString().slice(0, 16).replace("T", " ");
    // 작업은 로봇에 연결되어야 함 — 현재 필터 또는 포커스 로봇 또는 첫 번째 로봇
    const defaultRobot = state.jobRobotFilter
      || state.focusRobotId
      || (robots[0]?.id);
    jobs.push({
      id: newId,
      robotId: defaultRobot,
      ownerUsername: me,
      updatedAt: now,
      name: "새 작업",
      desc: "",
      steps: [{ id: 1, type: "HOME", posX: 0, posY: 0, posZ: 340, rotX: 0, rotY: 0, rotZ: 0, gripAction: "OPEN", joints: [0,-90,90,0,0,0] }],
    });
    state.selectedJobId = newId;
    state.selectedStepId = 1;
    renderJobEditList();
    renderJobEdit();
    renderJobRun();
    const r = robots.find(x => x.id === defaultRobot);
    showToast(`새 작업이 추가되었습니다 (${r?.name ?? "—"} · 소유자 ${me})`);
  });

  $("#jobSaveBtn").addEventListener("click", () => {
    const job = getSelectedJob();
    if (!job) { showToast("저장할 작업이 없습니다."); return; }
    const name = $("#jobName").value.trim();
    if (!name) {
      $("#jobValidationError").hidden = false;
      $("#jobValidationError").textContent = "작업명은 필수입니다.";
      return;
    }
    $("#jobValidationError").hidden = true;
    job.name = name;
    job.desc = $("#jobDesc").value;
    job.updatedAt = new Date().toISOString().slice(0, 16).replace("T", " ");
    renderJobEditList();
    renderJobRun();
    showToast("작업이 저장되었습니다 (서버는 좌표·조인트 양쪽 NOT NULL 저장).");
  });
  $("#jobUpdateBtn").addEventListener("click", () => {
    const job = getSelectedJob();
    if (!job) { showToast("수정할 작업이 없습니다."); return; }
    job.name = $("#jobName").value.trim() || job.name;
    job.desc = $("#jobDesc").value;
    job.updatedAt = new Date().toISOString().slice(0, 16).replace("T", " ");
    renderJobEditList();
    renderJobRun();
    showToast("작업이 수정되었습니다.");
  });
  $("#jobDeleteBtn").addEventListener("click", () => {
    const job = getSelectedJob();
    if (!job) { showToast("삭제할 작업이 없습니다."); return; }
    if (!isAdminRole(state.currentUser.role) && job.ownerUsername !== state.currentUser.username) {
      showToast("본인이 만든 작업만 삭제할 수 있습니다.");
      return;
    }
    if (!confirm(`'${job.name}' 작업을 삭제할까요?\nDELETE /jobs/${job.id} · confirmText="DELETE_JOB"`)) return;
    const idx = jobs.findIndex(j => j.id === job.id);
    jobs.splice(idx, 1);
    state.selectedJobId = null;
    renderJobEditList();
    renderJobEdit();
    renderJobRun();
    showToast(`작업 '${job.name}' 삭제됨.`);
  });
  $("#addStepBtn").addEventListener("click", () => {
    const job = getSelectedJob();
    if (!job) { showToast("작업을 먼저 선택하세요."); return; }
    state.stepPaletteOpen = !state.stepPaletteOpen;
    renderStepCommandPalette();
  });

  // WS-005 Job run — 3단계 플로우 (STEP 1 작업 선택 / STEP 2 로봇 / STEP 3 모드)
  // STEP 2: 그룹 셀렉트 변경 → 로봇 후보 좁힘. 작업/로봇 선택은 유지 (renderJobRun이 후보 외이면 자동 재선정)
  $("#runGroupSelect")?.addEventListener("change", e => {
    state.runGroupFilter = e.target.value;
    // 그룹이 바뀌었으니 로봇 후보가 달라짐 → 현재 로봇 그대로 두고 renderJobRun이 검증·재선정
    renderJobRun();
  });
  // STEP 2: 로봇 셀렉트 변경 → 사용자가 명시적으로 로봇 변경. (로봇 선택) placeholder 선택 시 빈 상태로 복원.
  $("#runRobotSelect")?.addEventListener("change", e => {
    state.runRobotId = e.target.value;  // "" 이면 선택 해제 상태
    renderJobRun();
  });
  // STEP 1: 점검 모드 토글 (실행 화면)
  $("#runMaintenanceBtn")?.addEventListener("click", () => {
    const r = robots.find(x => x.id === state.runRobotId);
    if (!r) return;
    toggleRobotMaintenance(r);
  });
  // 실시간 제어 — 3D 패널 헤더의 점검 모드 토글 (현재 포커스 로봇 대상)
  $("#controlMaintenanceBtn")?.addEventListener("click", () => {
    const focus = getFocus();
    if (!focus) return;
    toggleRobotMaintenance(focus);
  });
  // 작업 저장/편집의 점검 모드 버튼 — 현재 선택된 작업의 로봇 대상
  $("#jobEditMaintenanceBtn")?.addEventListener("click", () => {
    const job = getSelectedJob();
    const robotId = job?.robotId || state.jobRobotFilter || state.focusRobotId;
    const r = robots.find(x => x.id === robotId);
    if (!r) {
      showToast("점검 대상 로봇을 선택하세요 (작업·필터·포커스 중 하나).");
      return;
    }
    toggleRobotMaintenance(r);
  });
  // STEP 2: 작업 추가 — 현재 선택 로봇 기준 새 작업 생성 + 작업 저장/편집 화면으로 이동
  $("#runAddJobBtn")?.addEventListener("click", () => {
    const r = robots.find(x => x.id === state.runRobotId);
    if (!r) {
      showToast("STEP 2에서 로봇을 먼저 선택하세요.");
      return;
    }
    const me = state.currentUser.username;
    const newId = `job-${Date.now()}`;
    const now = new Date().toISOString().slice(0, 16).replace("T", " ");
    jobs.push({
      id: newId,
      robotId: r.id,
      ownerUsername: me,
      updatedAt: now,
      name: "새 작업",
      desc: "",
      steps: [{ id: 1, type: "HOME", posX: 0, posY: 0, posZ: 340, rotX: 0, rotY: 0, rotZ: 0, gripAction: "OPEN", joints: [0, -90, 90, 0, 0, 0] }],
    });
    state.selectedJobId = newId;
    state.selectedStepId = 1;
    showToast(`${r.name}에 새 작업 추가됨 — 작업 저장/편집 화면으로 이동`);
    switchView("job-edit");
  });

  // STEP 1: 작업 카드 선택 — 로봇은 자동 매칭하지 않음 (사용자가 STEP 2에서 직접 선택)
  $("#jobRunList")?.addEventListener("click", e => {
    const item = e.target.closest("[data-run-job]");
    if (!item) return;
    state.selectedJobId = item.dataset.runJob;
    renderJobRun();
  });
  // STEP 3: 실행 모드 토글 (N회 / 반복)
  $$(".run-mode-btn").forEach(b => b.addEventListener("click", () => {
    state.runMode = b.dataset.runMode;
    renderJobRun();
  }));
  // STEP 3: 실행 / 중단
  $("#runBtn")?.addEventListener("click", runJob);
  $("#stopBtn")?.addEventListener("click", stopJob);

  // WS-006 History
  ["#histStart", "#histEnd", "#histStatus", "#histSearch"].forEach(s =>
    $(s)?.addEventListener("input", renderHistory)
  );
  // 그룹/로봇 셀렉트 — 변경 시 재렌더 (그룹 변경 시 로봇 후보가 좁혀짐)
  $("#histGroup")?.addEventListener("change", renderHistory);
  $("#histRobot")?.addEventListener("change", renderHistory);
  // 기간 초기화 — 시작/종료일 비우고 다시 렌더
  $("#histResetBtn")?.addEventListener("click", () => {
    const s = $("#histStart"); if (s) s.value = "";
    const e = $("#histEnd");   if (e) e.value = "";
    renderHistory();
  });
  $("#historyRows").addEventListener("click", e => {
    const tr = e.target.closest("[data-history-id]");
    if (!tr) return;
    state.selectedHistoryId = tr.dataset.historyId;
    renderHistory();
  });

  // WS-007 Alerts
  ["#alertSeverity", "#alertType", "#alertAck"].forEach(s =>
    $(s).addEventListener("change", renderAlerts)
  );
  $("#alertList").addEventListener("click", e => {
    const item = e.target.closest("[data-alert-id]");
    if (!item) return;
    state.selectedAlertId = item.dataset.alertId;
    renderAlerts();
  });
  $("#ackBtn").addEventListener("click", () => {
    const sel = alerts.find(a => a.id === state.selectedAlertId);
    if (!sel) return;
    sel.acknowledged = true;
    renderAlerts();
    showToast("알림을 확인 처리했습니다.");
  });

  // WS-012 Profile
  $("#profileSaveBtn").addEventListener("click", () => {
    if (!$("#profileName").value.trim()) {
      showToast("이름은 필수입니다.");
      return;
    }
    showToast("회원정보가 저장되었습니다.");
  });
  $("#profileClearAddressBtn").addEventListener("click", () => {
    const a = $("#profileAddress");       if (a) a.value = "";
    const d = $("#profileAddressDetail"); if (d) d.value = "";
    showToast("주소를 비웠습니다.");
  });

  // WS-013 Devices
  $("#deviceRows").addEventListener("click", e => {
    const btn = e.target.closest("[data-device-action]");
    if (!btn) return;
    const dev = devices.find(d => d.id === btn.dataset.deviceId);
    if (!dev) return;
    if (btn.dataset.deviceAction === "block") { dev.status = "BLOCKED"; showToast(`${dev.name} 차단됨.`); }
    else { dev.status = "ACTIVE"; showToast(`${dev.name} 차단 해제됨.`); }
    renderDevices();
  });

  // WS-014 MFA
  $("#mfaVerifyBtn").addEventListener("click", () => {
    const code = $("#mfaTotpCode").value;
    if (!/^\d{6}$/.test(code)) { showToast("6자리 숫자 코드를 입력하세요."); return; }
    showToast("TOTP 검증 완료. 새 인증 수단이 등록되었습니다.");
  });
  $("#mfaRotateBtn").addEventListener("click", () => showToast("복구 코드 10개 재발급 (이전 코드 무효화)."));
  $("#mfaRemoveBtn").addEventListener("click", () => showToast("마지막 MFA 수단 제거는 정책에 의해 차단되었습니다."));

  // WS-009 Sessions
  ["#sessionUserFilter", "#sessionActiveFilter"].forEach(s =>
    $(s).addEventListener("input", renderSessions)
  );
  $("#sessionRows").addEventListener("click", e => {
    const tr = e.target.closest("[data-session-id]");
    if (!tr) return;
    state.selectedSessionId = tr.dataset.sessionId;
    renderSessions();
  });
  $("#sessionRows").addEventListener("click", e => {
    const id = e.target.dataset.revoke;
    if (!id) return;
    e.stopPropagation();
    const s = sessions.find(x => x.id === id);
    if (!s) return;
    s.active = false;
    renderSessions();
    showToast(`${s.worker} 세션 강제 만료. 사유: ${$("#revokeReason").value || "(없음)"}`);
  });
  $("#revokeBtn").addEventListener("click", () => {
    const sel = sessions.find(s => s.id === state.selectedSessionId);
    if (!sel) return;
    sel.active = false;
    renderSessions();
    showToast(`${sel.worker} 세션 강제 만료.`);
  });
}

// ===== Init =====
showAuth("login");
bindEvents();
