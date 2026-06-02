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
  cooldown: { verify: 0, pwReset: 0 },
  stepPaletteOpen: false,
  speed: 100,
  selectedAgentConvId: null,
};

// ===== Mock data =====
const robots = [
  { id: "ur5e-01", name: "포장 로봇 1호기", model: "UR5e", status: "RUNNING", job: "Box Palletizing", mqtt: "CONNECTED", mode: "REAL",
    tcp: { x: 320, y: -180, z: 110, rx: 0, ry: 90, rz: 0 }, joints: [12, -45, 90, -45, 12, 0],
    gripper: { state: "OPEN", angle: 34, force: 42 } },
  { id: "ur5e-02", name: "포장 로봇 2호기", model: "UR5e", status: "IDLE", job: "Ready", mqtt: "CONNECTED", mode: "REAL",
    tcp: { x: 210, y: 60, z: 180, rx: 0, ry: 60, rz: 0 }, joints: [0, -40, 88, -40, 0, 0],
    gripper: { state: "CLOSE", angle: 0, force: 0 } },
  { id: "sim-ur5e-01", name: "시뮬레이션 로봇", model: "UR5e (sim)", status: "IDLE", job: "Preview Ready", mqtt: "SIMULATED", mode: "SIMULATED",
    tcp: { x: 260, y: 0, z: 150, rx: 0, ry: 75, rz: 0 }, joints: [0, -45, 90, -45, 0, 0],
    gripper: { state: "OPEN", angle: 30, force: 0 } },
  { id: "ur5e-03", name: "검수 로봇 3호기", model: "UR5e", status: "OFFLINE", job: "Disconnected", mqtt: "DISCONNECTED", mode: "REAL",
    tcp: { x: 0, y: 0, z: 0, rx: 0, ry: 0, rz: 0 }, joints: [0, 0, 0, 0, 0, 0],
    gripper: { state: "—", angle: 0, force: 0 } },
];

const jobs = [
  { id: "job-1", ownerUsername: "user01", updatedAt: "2026-04-27 11:02", name: "Box Palletizing", desc: "박스 적재 표준", steps: [
    { id: 1, type: "HOME",   posX: 0,   posY: 0,    posZ: 340, rotX: 0, rotY: 0,  rotZ: 0, gripAction: "OPEN",  joints: [0, -90, 90, 0, 0, 0] },
    { id: 2, type: "PICK",   posX: 320, posY: -180, posZ: 110, rotX: 0, rotY: 90, rotZ: 0, gripAction: "CLOSE", joints: [12, -45, 90, -45, 12, 0] },
    { id: 3, type: "MOVE",   posX: 460, posY: 0,    posZ: 250, rotX: 0, rotY: 90, rotZ: 0, gripAction: "HOLD",  joints: [30, -55, 75, -30, 0, 0] },
    { id: 4, type: "PLACE",  posX: 610, posY: 120,  posZ: 92,  rotX: 0, rotY: 90, rotZ: 0, gripAction: "OPEN",  joints: [50, -50, 80, -45, 0, 0] },
    { id: 5, type: "HOME",   posX: 0,   posY: 0,    posZ: 340, rotX: 0, rotY: 0,  rotZ: 0, gripAction: "NONE",  joints: [0, -90, 90, 0, 0, 0] },
  ]},
  { id: "job-2", ownerUsername: "user01", updatedAt: "2026-04-26 17:48", name: "Conveyor Pick", desc: "컨베이어 동기화", steps: [
    { id: 1, type: "HOME", posX: 0, posY: 0, posZ: 340, rotX: 0, rotY: 0, rotZ: 0, gripAction: "OPEN", joints: [0,-90,90,0,0,0] },
    { id: 2, type: "PICK", posX: 200, posY: -100, posZ: 60, rotX: 0, rotY: 80, rotZ: 0, gripAction: "CLOSE", joints: [10,-50,85,-40,10,0] },
  ]},
  { id: "job-3", ownerUsername: "user02", updatedAt: "2026-04-25 09:12", name: "Inspection Flow", desc: "비전 검사", steps: [
    { id: 1, type: "MOVE", posX: 100, posY: 0, posZ: 200, rotX: 0, rotY: 90, rotZ: 0, gripAction: "NONE", joints: [0,-60,60,-30,0,0] },
  ]},
  { id: "job-4", ownerUsername: "user02", updatedAt: "2026-04-24 16:30", name: "Vision Sort A", desc: "비전 분류 A라인", steps: [
    { id: 1, type: "HOME", posX: 0, posY: 0, posZ: 340, rotX: 0, rotY: 0, rotZ: 0, gripAction: "OPEN", joints: [0,-90,90,0,0,0] },
    { id: 2, type: "PICK", posX: 280, posY: -120, posZ: 90, rotX: 0, rotY: 85, rotZ: 0, gripAction: "CLOSE", joints: [8,-48,86,-42,8,0] },
    { id: 3, type: "PLACE", posX: 540, posY: 80, posZ: 95, rotX: 0, rotY: 85, rotZ: 0, gripAction: "OPEN", joints: [40,-50,82,-44,0,0] },
  ]},
  { id: "job-5", ownerUsername: "step01", updatedAt: "2026-04-22 13:05", name: "Maintenance Routine", desc: "정기 점검 루틴", steps: [
    { id: 1, type: "HOME", posX: 0, posY: 0, posZ: 340, rotX: 0, rotY: 0, rotZ: 0, gripAction: "OPEN", joints: [0,-90,90,0,0,0] },
    { id: 2, type: "MOVE", posX: 150, posY: 0, posZ: 280, rotX: 0, rotY: 60, rotZ: 0, gripAction: "NONE", joints: [0,-60,60,-30,0,0] },
  ]},
  { id: "job-6", ownerUsername: "user01", updatedAt: "2026-04-20 10:14", name: "Tray Loading", desc: "트레이 로딩 시나리오", steps: [
    { id: 1, type: "HOME", posX: 0, posY: 0, posZ: 340, rotX: 0, rotY: 0, rotZ: 0, gripAction: "OPEN", joints: [0,-90,90,0,0,0] },
    { id: 2, type: "PICK", posX: 240, posY: -150, posZ: 80, rotX: 0, rotY: 88, rotZ: 0, gripAction: "CLOSE", joints: [10,-50,85,-40,10,0] },
    { id: 3, type: "PLACE", posX: 480, posY: 100, posZ: 90, rotX: 0, rotY: 88, rotZ: 0, gripAction: "OPEN", joints: [38,-50,80,-44,0,0] },
  ]},
];

const histories = [
  { id: "h1", time: "2026-04-27 14:32", robot: "포장 1호기", job: "Box Palletizing", status: "SUCCESS", duration: "02m 18s",
    steps: [{ s: "HOME", r: "ok" }, { s: "PICK", r: "ok" }, { s: "MOVE", r: "ok" }, { s: "PLACE", r: "ok" }, { s: "HOME", r: "ok" }] },
  { id: "h2", time: "2026-04-27 14:32", robot: "포장 2호기", job: "Box Palletizing", status: "SUCCESS", duration: "02m 24s",
    steps: [{ s: "HOME", r: "ok" }, { s: "PICK", r: "ok" }, { s: "PLACE", r: "ok" }] },
  { id: "h3", time: "2026-04-27 13:58", robot: "포장 1호기", job: "Conveyor Pick", status: "STOPPED", duration: "00m 44s",
    steps: [{ s: "HOME", r: "ok" }, { s: "PICK", r: "stop" }] },
  { id: "h4", time: "2026-04-27 11:21", robot: "검수 3호기", job: "Inspection Flow", status: "FAILED", duration: "01m 12s",
    steps: [{ s: "MOVE", r: "ok" }, { s: "VISION", r: "fail" }] },
];

const alerts = [
  { id: "a1", severity: "MEDIUM", type: "WARNING", title: "그리퍼 유지보수 필요", content: "포장 1호기 그리퍼의 누적 사용 시간이 정비 기준에 도달했습니다.", code: "MAINT-001", robotId: "ur5e-01", time: "2026-04-27 14:30", acknowledged: false },
  { id: "a2", severity: "HIGH", type: "ERROR", title: "Inspection 파지 실패", content: "검수 3호기가 대상 물체를 파지하지 못했습니다 (errorCode=GR-003).", code: "GR-003", robotId: "ur5e-03", time: "2026-04-27 11:24", acknowledged: false },
  { id: "a3", severity: "LOW", type: "MAINTENANCE", title: "MQTT 응답 지연", code: "MQ-004", content: "포장 2호기 MQTT 응답 시간 기준치 일시 초과.", robotId: "ur5e-02", time: "2026-04-27 09:18", acknowledged: true },
  { id: "msg-seed-1", severity: "LOW", type: "ANNOUNCEMENT", title: "오늘 17:00 회식 안내", content: "퇴근 후 1층 로비에서 모입니다. 가능한 분만 참여 부탁드려요.", code: "ANNOUNCE", robotId: null, time: "2026-04-28 09:00", senderName: "김사장", senderRole: "admin", target: "ALL", acknowledged: false },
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
    { id: "sm3", username: "user03", siteRole: "worker", status: "ACTIVE", groupId: "packing-a", groupName: "포장 A조", approvedBy: "user01" },
    { id: "sm4", username: "user04", siteRole: "worker", status: "SUSPENDED", groupId: "packing-b", groupName: "포장 B조", approvedBy: "user01" },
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
      { role: "worker",      content: "Box Palletizing 작업의 사이클 타임을 줄일 방법이 있나요?" },
      { role: "ASSISTANT", content: "현재 Pick→Move→Place 사이의 blendRadius가 2mm로 짧습니다. 5mm로 키우면 약 8% 단축 가능합니다. 안전 한계 위반은 없는지 검증 후 적용해 보세요." },
    ],
    suggestions: [
      { id: "as1", suggestionType: "JOB_OPTIMIZATION", title: "blendRadius 2 → 5mm 조정", status: "PENDING", summary: "사이클 타임 ≈ -8%" },
    ]
  },
  { id: "ac2", title: "Inspection Flow 새 시나리오", status: "ACTIVE", updatedAt: "2026-04-26 10:12",
    messages: [
      { role: "worker",      content: "검수 후 불량품을 별도 트레이로 분류하고 싶어요." },
      { role: "ASSISTANT", content: "기존 Inspection Flow에 PLACE_DEFECT 분기 노드를 추가한 새 시나리오를 제안합니다." },
    ],
    suggestions: [
      { id: "as2", suggestionType: "NEW_SCENARIO", title: "불량품 분류 분기 추가", status: "PENDING", summary: "jobFlowNodes 1개 + edge 2개" },
    ]
  },
];

const notificationChannels = [
  { id: "nc1", channelType: "WEB",      channelTarget: "in-app",                 displayName: "인앱",    enabled: true,  minSeverity: "LOW",    typeFilter: ["ERROR","WARNING","ANNOUNCEMENT"], verifiedAt: "2026-04-25 09:00" },
  { id: "nc2", channelType: "EMAIL",    channelTarget: "user01@example.com",     displayName: "업무 메일", enabled: true,  minSeverity: "MEDIUM", typeFilter: ["ERROR","WARNING"],                verifiedAt: "2026-04-25 09:05" },
  { id: "nc3", channelType: "PUSH_FCM", channelTarget: "fcm-token-abc...",       displayName: "내 안드로이드", enabled: true,  minSeverity: "LOW", typeFilter: ["ERROR","ANNOUNCEMENT"],          verifiedAt: "2026-04-28 08:30" },
];

const workerTasks = [
  { id: "wt1", siteId: "SITE-001", workerId: "user01", workerName: "user01", createdBy: "user01", title: "포장 라인 안전 점검", description: "작업 시작 전 비상정지 버튼과 로봇 주변 안전 영역을 확인합니다.", status: "PENDING", priority: "HIGH", dueAt: "2026-04-28 18:00", startedAt: null, completedAt: null },
  { id: "wt2", siteId: "SITE-001", workerId: "user02", workerName: "user02", createdBy: "user01", title: "UR5e 2호기 툴 상태 확인", description: "그리퍼 마모 상태와 TCP 설정값을 현장 기준표와 대조합니다.", status: "IN_PROGRESS", priority: "MEDIUM", dueAt: "2026-04-29 12:00", startedAt: "2026-04-28 09:30", completedAt: null },
  { id: "wt3", siteId: "SITE-001", workerId: "user03", workerName: "user03", createdBy: "user01", title: "검수 작업 이력 확인", description: "전일 실패 이력을 검토하고 이상 알림을 ACK 처리합니다.", status: "DONE", priority: "LOW", dueAt: "2026-04-27 17:00", startedAt: "2026-04-27 13:00", completedAt: "2026-04-27 14:10" },
  { id: "wt4", siteId: "SITE-001", workerId: "user02", workerName: "user02", createdBy: "user01", title: "임시 시나리오 실행 보류", description: "현장 일정 변경으로 취소된 작업입니다.", status: "CANCELED", priority: "LOW", dueAt: "2026-04-26 15:00", startedAt: null, completedAt: null },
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
function showAlertPopup(alert, opts = {}) {
  const stack = $("#alertPopupStack");
  if (!stack) return;
  const isAnnounce = alert.type === "ANNOUNCEMENT";
  const cardClass = isAnnounce ? "ANNOUNCEMENT" : alert.severity;
  const headLabel = isAnnounce ? "📢 사업장 공지" : (alert.severity === "HIGH" ? "🚨 긴급 알림" : "🔔 알림");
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

  // LOW severity 시스템 알림은 자동 닫힘, ANNOUNCEMENT/HIGH는 사용자 액션 대기
  if (!isAnnounce && alert.severity === "LOW" && !opts.persist) {
    setTimeout(() => close(false), 6000);
  }
}

// 미확인 ANNOUNCEMENT/HIGH 알림을 로그인 직후 자동 팝업
function popUpUnseenCriticalAlerts() {
  const targets = alerts.filter(a => !a.acknowledged && (a.type === "ANNOUNCEMENT" || a.severity === "HIGH"));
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
  // 로그인은 권한과 무관하게 항상 성공
  state.loggedIn = true;
  state.view = "dashboard";
  state.stepPaletteOpen = false;
  state.currentUser.username = $("#loginUsername").value || "user01";
  // 로그인 화면의 역할 선택 → 사이드바 역할 선택과 동기화
  const role = $("#loginRoleSelect").value || "admin";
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
  $$(".view").forEach(v => v.classList.toggle("active", v.id === viewId));
  $$(".nav-item").forEach(n => n.classList.toggle("active", n.dataset.view === viewId));
  const meta = {
    dashboard:  ["WS-002", "메인 대시보드"],
    control:    ["WS-003", "실시간 제어"],
    "job-edit": ["WS-004", "작업 저장 / 편집"],
    "job-run":  ["WS-005", "작업 실행"],
    history:    ["WS-006", "작업 이력"],
    alerts:     ["WS-007", "알림 / 이벤트"],
    monitoring: ["WS-008", "운영 모니터링"],
    profile:    ["WS-012", "회원정보"],
    "worker-tasks": ["WS-021", "작업자 To-do"],
    devices:    ["WS-013", "데스크톱 장치 관리"],
    mfa:        ["WS-014", "관리자 MFA"],
    sessions:   ["WS-009", "세션 관리"],
    "site-mgmt": ["WS-016", "사업장 관리"],
    "tool-io":   ["WS-019", "Tool · I/O 설정"],
    agent:      ["WS-020", "AI Agent"],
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
  $("#accountRole").textContent = state.currentUser.role;
  $("#accountAvatar").textContent = state.currentUser.username.slice(0, 2).toUpperCase();
  $("#profileUsername").textContent = state.currentUser.username;
  $("#profileEmail").firstChild.nodeValue = state.currentUser.email + " ";
  $("#profileRole").textContent = state.currentUser.role;
}

function renderFleetStrip() {
  $("#fleetStrip").innerHTML = robots.map(r => {
    const focused = r.id === state.focusRobotId ? " focused" : "";
    const selected = state.selectedRobotIds.includes(r.id) ? " selected" : "";
    const klass = r.mode === "SIMULATED" ? "simulated" :
                  r.status === "OFFLINE" ? "offline" :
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

function renderRobots() {
  const focus = getFocus();
  $("#focusRobotSelect").innerHTML = robots.map(r =>
    `<option value="${r.id}" ${r.id === state.focusRobotId ? "selected" : ""}>${r.name}</option>`
  ).join("");

  // Dashboard metrics
  $("#metricFleet").textContent = `${robots.length} devices`;
  const online = robots.filter(r => r.status !== "OFFLINE").length;
  $("#metricFleetSub").textContent = `${online} online · ${robots.length - online} offline`;
  $("#metricGripper").textContent = focus.gripper.state === "—" ? "—" : `${focus.gripper.state} ${focus.gripper.angle}mm`;
  $("#activeJobName").textContent = focus.job;
  $("#metricMqtt").textContent = focus.mqtt;
  $("#dashFocusTitle").textContent = `${focus.name} — workcell`;

  // Dashboard fleet
  $("#fleetList").innerHTML = robots.map(r => {
    const checked = state.selectedRobotIds.includes(r.id) ? "checked" : "";
    const focused = r.id === state.focusRobotId ? " focused" : "";
    const sk = r.status === "OFFLINE" ? "offline" : r.status === "RUNNING" ? "busy" : "";
    return `
      <label class="robot-tile${focused}">
        <input type="checkbox" data-robot-select="${r.id}" ${checked} ${r.status === "OFFLINE" ? "disabled" : ""}>
        <span class="info">
          <strong>${r.name}</strong>
          <small>${r.job} · MQTT ${r.mqtt}</small>
          <span class="status-pill ${sk}">${r.status}</span>
          <button type="button" class="focus-btn" data-focus-robot="${r.id}">포커스</button>
        </span>
      </label>
    `;
  }).join("");

  // Dashboard alerts
  $("#dashAlertList").innerHTML = alerts.slice(0, 3).map(a =>
    `<div class="data-item row">
       <div><strong>${a.title}</strong><br><small>${a.time} · ${a.code}</small></div>
       <span class="status-pill ${severityClass(a.severity)}">${a.severity}</span>
     </div>`
  ).join("");

  // Control - rail
  $("#controlRobotRail").innerHTML = robots.map(r => `
    <button class="rail-item${r.id === state.focusRobotId ? " active" : ""}${r.status === "OFFLINE" ? " disabled" : ""}" type="button" data-focus-robot="${r.id}">
      <strong>${r.name}</strong>
      <small>${r.status} · ${r.mqtt}</small>
    </button>
  `).join("");

  // Control - status
  $("#focusRobotTitle").textContent = focus.name;
  $("#focusModeBadge").textContent = focus.mode;
  $("#focusStatusList").innerHTML = [
    ["로봇",      focus.status],
    ["MQTT",     focus.mqtt],
    ["모드",      focus.mode],
    ["현재 작업", focus.job],
    ["TCP",      `X ${focus.tcp.x} · Y ${focus.tcp.y} · Z ${focus.tcp.z}`],
    ["회전",      `RX ${focus.tcp.rx}° · RY ${focus.tcp.ry}° · RZ ${focus.tcp.rz}°`],
    ["그리퍼",    `${focus.gripper.state} ${focus.gripper.angle}mm`],
  ].map(([t, v]) => `<div class="status-row"><strong>${t}</strong><small>${v}</small></div>`).join("");

  $("#jointGrid").innerHTML = focus.joints.map((deg, i) =>
    `<div class="joint-cell"><strong>J${i+1}</strong><span>${deg}°</span></div>`
  ).join("");

  // Control - batch summary
  $("#batchSummary").innerHTML = state.selectedRobotIds.length
    ? state.selectedRobotIds.map(id => {
        const r = robots.find(x => x.id === id);
        return r ? `<span class="batch-chip">${r.name}</span>` : "";
      }).join("")
    : `<small style="color:var(--muted)">선택된 로봇이 없습니다.</small>`;

  if (typeof renderStatusBar === "function") renderStatusBar();
}

function severityClass(s) {
  return s === "HIGH" ? "error" : s === "MEDIUM" ? "warning" : "offline";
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
  const title = $("#jobListTitle");
  const filterWrap = $("#jobOwnerFilterWrap");
  const filterSel = $("#jobOwnerFilter");
  const note = $("#jobListNote");
  const listEl = $("#jobEditList");
  if (!listEl) return;

  if (isadmin) {
    eyebrow.textContent = "admin — 전체 사용자 작업";
    title.textContent = "전체 작업 (사용자별)";
    note.textContent = "사용자별로 그룹된 전체 작업입니다. 행 우측 × 버튼으로 삭제 가능 (DELETE_JOB confirmText).";
    filterWrap.hidden = false;
    const owners = [...new Set(jobs.map(j => j.ownerUsername))].sort();
    const cur = filterSel.value || "";
    filterSel.innerHTML =
      `<option value="">전체 (${jobs.length}건)</option>` +
      owners.map(u => `<option value="${u}" ${cur === u ? "selected" : ""}>${u} · ${jobs.filter(j => j.ownerUsername === u).length}건</option>`).join("");
  } else {
    eyebrow.textContent = "내 작업 목록";
    title.textContent = `${me}님이 저장한 작업`;
    note.textContent = "본인이 저장한 작업만 조회/편집할 수 있습니다.";
    filterWrap.hidden = true;
  }

  let list = isadmin ? [...jobs] : jobs.filter(j => j.ownerUsername === me);
  if (isadmin && filterSel.value) list = list.filter(j => j.ownerUsername === filterSel.value);
  $("#jobListCount").textContent = `${list.length}건`;

  if (list.length === 0) {
    listEl.innerHTML = `<p class="panel-note empty">${isadmin ? "표시할 작업이 없습니다." : "아직 저장한 작업이 없습니다. 우측에서 새 작업을 작성하세요."}</p>`;
    return;
  }

  if (isadmin) {
    const groups = {};
    list.forEach(j => { (groups[j.ownerUsername] = groups[j.ownerUsername] || []).push(j); });
    listEl.innerHTML = Object.keys(groups).sort().map(u => `
      <div class="job-owner-group">
        <div class="job-owner-head">
          <strong>${u}</strong>
          <small>${groups[u].length}건</small>
        </div>
        <div class="job-owner-rows">
          ${groups[u].map(j => jobCardHtml(j, true)).join("")}
        </div>
      </div>
    `).join("");
  } else {
    listEl.innerHTML = `<div class="job-owner-rows">${list.map(j => jobCardHtml(j, false)).join("")}</div>`;
  }
}

function jobCardHtml(j, withDelete) {
  const sel = j.id === state.selectedJobId ? " selected" : "";
  const del = withDelete
    ? `<button class="job-card-delete" data-admin-delete-job="${j.id}" title="admin 삭제" aria-label="작업 삭제">×</button>`
    : "";
  return `
    <div class="job-edit-card${sel}" data-edit-job="${j.id}">
      <div class="job-card-info">
        <strong>${j.name}</strong>
        <small>${j.steps.length}단계 · ${j.desc} · 수정 ${j.updatedAt}</small>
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
  if (manager) {
    $("#selectedStepTitle").textContent = `단계 ${step.id} — ${step.type}`;
    $$('[data-coord]').forEach(input => {
      const key = input.dataset.coord;
      if (key in manager) input.value = step[key];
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
  if (!manager) { showToast("저장할 단계를 선택하세요."); return; }

  $$('[data-coord]').forEach(input => {
    const key = input.dataset.coord;
    if (!(key in manager)) return;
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
function renderJobRun() {
  const visible = visibleJobsForCurrentUser();
  if (!visible.find(j => j.id === state.selectedJobId)) {
    state.selectedJobId = visible[0]?.id || null;
  }
  const isadmin = isAdminRole(state.currentUser.role);
  $("#jobRunList").innerHTML = visible.length
    ? visible.map(j => `
        <div class="job-list-item${j.id === state.selectedJobId ? " selected" : ""}" data-run-job="${j.id}">
          <strong>${j.name}</strong>
          <small>${j.desc} · ${j.steps.length}단계${isadmin ? ` · ${j.ownerUsername}` : ""}</small>
        </div>
      `).join("")
    : `<p class="panel-note">실행 가능한 작업이 없습니다.</p>`;

  const job = getSelectedJob();
  $("#runJobTitle").textContent = job ? job.name : "—";

  // Run targets — exclude offline
  const targets = state.selectedRobotIds.map(id => {
    const r = robots.find(x => x.id === id);
    if (!r) return null;
    const excluded = r.status === "OFFLINE" || r.mqtt === "DISCONNECTED";
    return { r, excluded, reason: excluded ? "연결 해제" : "" };
  }).filter(Boolean);

  $("#runTargetsList").innerHTML = targets.length
    ? targets.map(t => `
        <div class="run-target${t.excluded ? " excluded" : ""}">
          <span>▶ ${t.r.name}</span>
          ${t.excluded ? `<small>${t.reason} — 제외</small>` : `<small style="color:var(--accent-2)">READY</small>`}
        </div>
      `).join("")
    : `<small style="color:var(--muted)">선택된 로봇이 없습니다.</small>`;

  // Fleet status
  $("#runFleetStatus").innerHTML = state.selectedRobotIds.map(id => {
    const r = robots.find(x => x.id === id);
    if (!r) return "";
    const status = state.running ? "RUNNING" : (r.status === "OFFLINE" ? "EXCLUDED" : "READY");
    const w = state.running ? "60%" : "0%";
    return `
      <div class="run-fleet-row">
        <span>${r.name}</span>
        <span class="progress-mini"><span style="width:${w}"></span></span>
        <small>${status}</small>
      </div>
    `;
  }).join("");

  if (typeof renderStatusBar === "function") renderStatusBar();
}

// ===== WS-006 History =====
function renderHistory() {
  const period = $("#histPeriod")?.value;
  const status = $("#histStatus")?.value;
  const search = $("#histSearch")?.value.toLowerCase() || "";

  const rows = histories.filter(h => {
    if (status && h.status !== status) return false;
    if (search && !h.job.toLowerCase().includes(search)) return false;
    return true;
  });

  $("#historyRows").innerHTML = rows.map(h => `
    <tr data-history-id="${h.id}" class="${h.id === state.selectedHistoryId ? "selected" : ""}">
      <td>${h.time}</td>
      <td>${h.robot}</td>
      <td>${h.job}</td>
      <td><span class="status-pill ${h.status === "SUCCESS" ? "" : h.status === "FAILED" ? "error" : "warning"}">${h.status}</span></td>
      <td>${h.duration}</td>
    </tr>
  `).join("");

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

// ===== WS-008 Monitoring =====
function renderServices() {
  $("#serviceGrid").innerHTML = services.map(s => `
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
  renderWorkerTasks();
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
function renderPresets() {
  const root = $("#presetList");
  if (!root) return;
  const focusId = state.focusRobotId;
  const list = presets.filter(p => p.robotId === focusId);
  if (list.length === 0) {
    root.innerHTML = `<small class="panel-note">이 로봇에 등록된 프리셋이 없습니다.</small>`;
    return;
  }
  root.innerHTML = list.map(p => `
    <div class="preset-item${p.isHome ? " is-home" : ""}" data-preset-id="${p.id}">
      <div class="preset-info">
        <strong>${p.isHome ? "🏠 " : ""}${p.name}</strong>
        <small>${p.description || ""}</small>
      </div>
      <div class="preset-actions">
        <button class="ghost-btn small" data-recall-preset="${p.id}">▶ 호출</button>
        <button class="ghost-btn small danger" data-delete-preset="${p.id}" data-role="admin">삭제</button>
      </div>
    </div>
  `).join("");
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
  if (groupList) groupList.innerHTML = siteInfo.groups.map(g => `
    <div class="data-item">
      <strong>${g.name}</strong><br>
      <small>manager ${g.managerCount} · worker ${g.workerCount} · SITE-021~024</small>
    </div>
  `).join("");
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
             <button class="device-action" data-site-role="worker" data-site-member="${m.id}">worker</button>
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

function workerTaskStatusClass(status) {
  if (status === "PENDING") return "warning";
  if (status === "IN_PROGRESS") return "busy";
  if (status === "CANCELED") return "offline";
  return "";
}

function workerTaskPriorityClass(priority) {
  if (priority === "HIGH") return "error";
  if (priority === "MEDIUM") return "warning";
  return "offline";
}

function renderWorkerTaskActions(task) {
  const canManage = isAdminRole(state.currentUser.role);
  const isWorker = task.workerId === state.currentUser.username;
  const canMutate = canManage || isWorker;
  if (!canMutate || task.status === "DONE" || task.status === "CANCELED") {
    return `<button class="ghost-btn small" data-worker-task-view="${task.id}">상세</button>`;
  }
  if (task.status === "PENDING") {
    return `
      <button class="primary-btn small" data-worker-task-start="${task.id}">시작</button>
      <button class="ghost-btn small danger" data-worker-task-cancel="${task.id}">취소</button>
    `;
  }
  return `
    <button class="primary-btn small" data-worker-task-complete="${task.id}">완료</button>
    <button class="ghost-btn small danger" data-worker-task-cancel="${task.id}">취소</button>
  `;
}

// ===== Worker Tasks =====
function renderWorkerTasks() {
  const board = $("#workerTaskBoard");
  if (!board) return;
  const workerFilter = $("#workerTaskWorkerFilter");
  const activeMembers = siteInfo.members.filter(m => m.status === "ACTIVE");
  if (workerFilter) {
    const prev = workerFilter.value;
    const workerOptions = isAdminRole(state.currentUser.role)
      ? [`<option value="">전체 작업자</option>`, ...activeMembers.map(m => `<option value="${m.username}">${m.username} · ${m.siteRole}</option>`)]
      : activeMembers
          .filter(m => m.username === state.currentUser.username)
          .map(m => `<option value="${m.username}">${m.username} · ${m.siteRole}</option>`);
    workerFilter.innerHTML = workerOptions.join("");
    const values = Array.from(workerFilter.options).map(o => o.value);
    workerFilter.value = values.includes(prev) ? prev : (isAdminRole(state.currentUser.role) ? "" : state.currentUser.username);
  }
  const selectedWorker = workerFilter?.value || "";
  const selectedStatus = $("#workerTaskStatusFilter")?.value || "";
  const visibleTasks = workerTasks.filter(t => {
    if (!isAdminRole(state.currentUser.role) && t.workerId !== state.currentUser.username) return false;
    if (selectedWorker && t.workerId !== selectedWorker) return false;
    if (selectedStatus && t.status !== selectedStatus) return false;
    return true;
  });
  const groups = ["PENDING", "IN_PROGRESS", "DONE", "CANCELED"];
  board.innerHTML = groups.map(status => {
    const list = visibleTasks.filter(t => t.status === status);
    return `
      <article class="panel">
        <div class="panel-head">
          <div>
            <span class="eyebrow">WORKER-TASK</span>
            <h2>${status}</h2>
          </div>
          <span class="status-pill ${workerTaskStatusClass(status)}">${list.length}건</span>
        </div>
        <div class="data-list">
          ${list.length ? list.map(t => `
            <div class="data-item">
              <div class="row">
                <strong>${t.title}</strong>
                <span class="status-pill ${workerTaskPriorityClass(t.priority)}">${t.priority}</span>
              </div>
              <small>${t.description}</small><br>
              <small>담당 ${t.workerName} · 생성 ${t.createdBy} · 마감 ${t.dueAt}</small>
              <div class="button-row">${renderWorkerTaskActions(t)}</div>
            </div>
          `).join("") : `<small class="panel-note">표시할 작업이 없습니다.</small>`}
        </div>
      </article>
    `;
  }).join("");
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

// ===== Bottom status bar (speed only — page title은 switchView가 .topbar 중앙을 갱신) =====
function renderStatusBar() {
  const speedEl = $("#statusBarSpeed");
  if (speedEl) speedEl.textContent = `${state.speed} %`;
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
  const job = getSelectedJob();
  if (!job) {
    $("#runError").hidden = false;
    $("#runError").textContent = "실행할 작업이 없습니다. 작업 저장/편집 화면에서 먼저 작업을 만들어주세요.";
    return;
  }
  const targets = state.selectedRobotIds.filter(id => {
    const r = robots.find(x => x.id === id);
    return r && r.status !== "OFFLINE";
  });
  if (targets.length === 0) {
    $("#runError").hidden = false;
    $("#runError").textContent = "실행 가능한 로봇이 없습니다 (선택된 로봇이 없거나 모두 OFFLINE).";
    return;
  }
  $("#runError").hidden = true;
  state.running = true;
  let step = 0;
  const total = job.steps.length;
  $("#runState").textContent = `Running · ${targets.length} robots`;
  $("#progressBar").style.width = "0%";

  state.progressTimer = setInterval(() => {
    $("#progressBar").style.width = `${Math.round(((step + 1) / total) * 100)}%`;
    step += 1;
    if (step > total) {
      clearInterval(state.progressTimer);
      state.running = false;
      $("#runState").textContent = "Completed";
      showToast(`${targets.length}대 로봇 작업 완료.`);
      renderJobRun();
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

// ===== Events =====
function bindEvents() {
  // Auth
  $$("[data-go-auth]").forEach(b => b.addEventListener("click", () => showAuth(b.dataset.goAuth)));

  // 데스크톱 앱 다운로드 (프로토타입은 토스트로 안내)
  $$("[data-os]").forEach(b => b.addEventListener("click", () => {
    const os = b.dataset.os;
    const label = { win: "Windows", mac: "macOS", linux: "Linux" }[os] || os;
    showToast(`${label} 빌드 다운로드 시작 — 실제 API: GET /downloads/latest?platform=${os}`);
  }));

  $("#loginBtn").addEventListener("click", login);
  $("#loginUsername").addEventListener("keydown", e => { if (e.key === "Enter") login(); });
  $("#loginPassword").addEventListener("keydown", e => { if (e.key === "Enter") login(); });
  $("#logoutBtn").addEventListener("click", logout);

  // Email verify
  $("#resendVerifyBtn").addEventListener("click", () => {
    if (state.cooldown.verify > 0) return;
    showToast("인증 메일을 재발송했습니다.");
    startCooldown("verify", 60, n => $("#verifyCooldown").innerHTML = `재발송 대기: <strong>${n}</strong>초`);
  });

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
    renderWorkerTasks();
    showToast(`역할이 ${e.target.value}로 전환되었습니다.`);
  });

  // Nav
  $$(".nav-item").forEach(n => n.addEventListener("click", () => switchView(n.dataset.view)));
  $$("[data-view-link]").forEach(b => b.addEventListener("click", () => switchView(b.dataset.viewLink)));

  // Speed slider
  // Status bar buttons
  $("#statusBarRunBtn").addEventListener("click", () => {
    runJob();
    renderStatusBar();
  });
  $("#statusBarStopBtn").addEventListener("click", () => {
    stopJob();
    renderStatusBar();
    showToast("⛔ 중단 명령 발행");
  });
  $("#statusBarStepBtn").addEventListener("click", () => {
    showToast("다음 단계 진행 (단일 단계) — 실제 API: POST /jobs/{id}/steps/next");
  });
  $("#statusBarSpeedDown").addEventListener("click", () => {
    setSpeed(state.speed - 1);
  });
  $("#statusBarSpeedUp").addEventListener("click", () => {
    setSpeed(state.speed + 1);
  });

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
  $("#presetList")?.addEventListener("click", e => {
    const recall = e.target.closest("[data-recall-preset]");
    if (recall) {
      const p = presets.find(x => x.id === recall.dataset.recallPreset);
      if (p) showToast(`▶ '${p.name}' 호출 — Idempotency scope=PRESET_RECALL, 안전 한계 검증 후 MQTT 발행`);
    }
    const del = e.target.closest("[data-delete-preset]");
    if (del) {
      if (!isAdminRole(state.currentUser.role)) { showToast("admin 권한이 필요합니다."); return; }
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
      renderWorkerTasks();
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
      currentAdmin.siteRole = "manager";
      currentAdmin.groupId = target.groupId;
      currentAdmin.groupName = target.groupName;
      target.siteRole = "admin";
      target.groupId = "";
      target.groupName = "—";
      renderSiteMgmt();
      renderMySiteRoles();
      renderWorkerTasks();
      showToast("SITE-020 POST /api/v1/sites/{siteId}/admin-transfer — TRANSFER_ADMIN");
    }
    if (rm) {
      const idx = siteInfo.members.findIndex(x => x.id === rm.dataset.siteRemove);
      if (idx >= 0) {
        siteInfo.members.splice(idx, 1);
        renderSiteMgmt();
        renderMySiteRoles();
        renderWorkerTasks();
        showToast("SITE-019 DELETE /api/v1/sites/{siteId}/members/{memberId}");
      }
    }
  });
  $("#siteAddMemberBtn")?.addEventListener("click", () => {
    const username = $("#siteAddMemberworker")?.value.trim();
    const siteRole = $("#siteAddMemberRole")?.value || "worker";
    const groupId = $("#siteAddMemberGroup")?.value || siteInfo.groups[0]?.id || "";
    const group = siteInfo.groups.find(g => g.id === groupId);
    if (!username) {
      showToast("추가할 사용자 ID를 입력하세요.");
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
      groupName: group?.name || "—",
      approvedBy: state.currentUser.username,
    });
    $("#siteAddMemberworker").value = "";
    renderSiteMgmt();
    renderWorkerTasks();
    showToast("SITE-018 POST /api/v1/sites/{siteId}/members");
  });

  // ===== Worker Tasks =====
  $("#workerTaskWorkerFilter")?.addEventListener("change", renderWorkerTasks);
  $("#workerTaskStatusFilter")?.addEventListener("change", renderWorkerTasks);
  $("#newWorkerTaskBtn")?.addEventListener("click", () => {
    const workerId = isAdminRole(state.currentUser.role)
      ? ($("#workerTaskWorkerFilter")?.value || siteInfo.members.find(m => m.status === "ACTIVE" && m.siteRole === "worker")?.username || state.currentUser.username)
      : state.currentUser.username;
    workerTasks.unshift({
      id: `wt${Date.now()}`,
      siteId: siteInfo.siteCode,
      workerId,
      workerName: workerId,
      createdBy: state.currentUser.username,
      title: "신규 현장 작업",
      description: "작업 상세를 입력하는 모달을 표시합니다.",
      status: "PENDING",
      priority: "MEDIUM",
      dueAt: "2026-04-30 18:00",
      startedAt: null,
      completedAt: null,
    });
    renderWorkerTasks();
    showToast("WORKER-TASK-001 POST /api/v1/sites/{siteId}/worker-tasks");
  });
  $("#workerTaskBoard")?.addEventListener("click", e => {
    const start = e.target.closest("[data-worker-task-start]");
    const done = e.target.closest("[data-worker-task-complete]");
    const cancel = e.target.closest("[data-worker-task-cancel]");
    const view = e.target.closest("[data-worker-task-view]");
    const targetId = start?.dataset.workerTaskStart || done?.dataset.workerTaskComplete || cancel?.dataset.workerTaskCancel || view?.dataset.workerTaskView;
    if (!targetId) return;
    const task = workerTasks.find(t => t.id === targetId);
    if (!task) return;
    const canMutate = isAdminRole(state.currentUser.role) || task.workerId === state.currentUser.username;
    if (!canMutate) {
      showToast("담당자 또는 admin만 변경할 수 있습니다.");
      return;
    }
    if (view) {
      showToast("WORKER-TASK-002 GET /api/v1/sites/{siteId}/worker-tasks/{taskId}");
      return;
    }
    if (start) {
      task.status = "IN_PROGRESS";
      task.startedAt = "방금 전";
      showToast("WORKER-TASK-003 PATCH status=IN_PROGRESS");
    }
    if (done) {
      task.status = "DONE";
      task.completedAt = "방금 전";
      showToast("WORKER-TASK-004 PATCH status=DONE");
    }
    if (cancel) {
      task.status = "CANCELED";
      showToast("WORKER-TASK-005 PATCH status=CANCELED");
    }
    renderWorkerTasks();
  });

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
      conv.messages.push({ role: "worker", content: txt });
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
  const speedDisplay = $("#statusBarSpeedDisplay");
  const speedInput = $("#statusBarSpeedInput");
  const enterSpeedEdit = () => {
    speedInput.value = state.speed;
    speedDisplay.hidden = true;
    speedInput.hidden = false;
    speedInput.focus();
    speedInput.select();
  };
  const commitSpeedEdit = (apply) => {
    if (apply) {
      const v = parseInt(speedInput.value, 10);
      if (!Number.isNaN(v)) setSpeed(v);
    }
    speedInput.hidden = true;
    speedDisplay.hidden = false;
  };
  speedDisplay.addEventListener("click", enterSpeedEdit);
  speedInput.addEventListener("blur", () => commitSpeedEdit(true));
  speedInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter") { e.preventDefault(); commitSpeedEdit(true); }
    else if (e.key === "Escape") { e.preventDefault(); commitSpeedEdit(false); }
  });

  // Focus selection
  $("#focusRobotSelect").addEventListener("change", e => {
    state.focusRobotId = e.target.value;
    renderRobots();
    renderFleetStrip();
  });
  $("#fleetStrip").addEventListener("click", e => {
    const btn = e.target.closest("[data-fleet]");
    if (!btn) return;
    state.focusRobotId = btn.dataset.fleet;
    renderRobots();
    renderFleetStrip();
  });
  $("#fleetList").addEventListener("click", e => {
    const f = e.target.dataset.focusRobot;
    if (f) { state.focusRobotId = f; renderRobots(); renderFleetStrip(); return; }
    const id = e.target.dataset.robotSelect;
    if (!id) return;
    state.selectedRobotIds = e.target.checked
      ? [...new Set([...state.selectedRobotIds, id])]
      : state.selectedRobotIds.filter(x => x !== id);
    renderRobots();
    renderFleetStrip();
    renderJobRun();
  });
  $("#controlRobotRail").addEventListener("click", e => {
    const f = e.target.closest("[data-focus-robot]")?.dataset.focusRobot;
    if (!f) return;
    state.focusRobotId = f;
    renderRobots();
    renderFleetStrip();
  });

  // Fleet bar
  $("#selectAllOnlineBtn").addEventListener("click", () => {
    state.selectedRobotIds = robots.filter(r => r.status !== "OFFLINE").map(r => r.id);
    renderRobots(); renderFleetStrip(); renderJobRun();
    showToast(`온라인 ${state.selectedRobotIds.length}대 일괄 선택.`);
  });
  $("#clearSelectionBtn").addEventListener("click", () => {
    state.selectedRobotIds = [];
    renderRobots(); renderFleetStrip(); renderJobRun();
  });

  // Batch buttons
  $$('[data-batch]').forEach(b => b.addEventListener("click", () => {
    const action = b.dataset.batch;
    if (action === "stop") stopJob();
    if (action === "run") runJob();
    showToast(`${state.selectedRobotIds.length}대에 ${action.toUpperCase()} 명령 전송`);
  }));

  // Manual jog
  $$("[data-jog]").forEach(b => b.addEventListener("click", () => {
    showToast(`${getFocus().name} · ${b.dataset.jog} jog command`);
  }));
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
    showToast(`🚨 E-Stop 명령을 fleet 전체(${robots.length}대)에 발행`);
  });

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

  $("#jobOwnerFilter").addEventListener("change", renderJobEditList);

  $("#newJobBtn").addEventListener("click", () => {
    const me = state.currentUser.username;
    const newId = `job-${Date.now()}`;
    const now = new Date().toISOString().slice(0, 16).replace("T", " ");
    jobs.push({
      id: newId,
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
    showToast(`새 작업이 추가되었습니다 (소유자 ${me}).`);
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

  // WS-005 Job run
  $("#jobRunList").addEventListener("click", e => {
    const item = e.target.closest("[data-run-job]");
    if (!item) return;
    state.selectedJobId = item.dataset.runJob;
    renderJobRun();
  });
  $("#runBtn").addEventListener("click", runJob);
  $("#stopBtn").addEventListener("click", stopJob);

  // WS-006 History
  ["#histPeriod", "#histStatus", "#histSearch"].forEach(s =>
    $(s).addEventListener("input", renderHistory)
  );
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
    $("#profilePostal").value = "";
    $("#profileAddress").value = "";
    $("#profileAddressDetail").value = "";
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
