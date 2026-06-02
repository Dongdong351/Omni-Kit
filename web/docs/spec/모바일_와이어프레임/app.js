// Omni-Kit Mobile Wireframe — 역할별 정지 + 작업 시작 + 알림

const state = {
  loggedIn: false,
  authView: "login",
  currentUser: { username: "manager01", email: "manager01@example.com", siteRole: "manager" },
  alertFilter: "all",
  cooldown: { verify: 0, pwReset: 0 },
  estopCount: 0,
  lastEstopAt: null,
  lastJobStartAt: null,
  jobStartCount: 0,
  micEnabled: false,
  lastBroadcastAt: null,
  broadcastCount: 0,
  selectedRobotIds: ["ur5e-01"],
  selectedJobId: "job-1",
};

const robots = [
  { id: "ur5e-01",     name: "포장 1호기",   status: "RUNNING", groupId: "wg-packing" },
  { id: "ur5e-02",     name: "포장 2호기",   status: "IDLE", groupId: "wg-packing" },
  { id: "sim-ur5e-01", name: "시뮬레이션",    status: "IDLE", groupId: "wg-lab" },
  { id: "ur5e-03",     name: "검수 3호기",   status: "OFFLINE", groupId: "wg-inspection" },
];

const alerts = [
  { id: "a1", severity: "MEDIUM", type: "WARNING",     title: "그리퍼 유지보수 필요",
    content: "포장 1호기 그리퍼의 누적 사용 시간이 정비 기준에 도달했습니다.",
    code: "MAINT-001", robotId: "ur5e-01", time: "2026-04-27 14:30",
    acknowledged: false, expanded: false },
  { id: "a2", severity: "HIGH",   type: "ERROR",       title: "Inspection 파지 실패",
    content: "검수 3호기가 대상 물체를 파지하지 못했습니다 (errorCode=GR-003).",
    code: "GR-003",    robotId: "ur5e-03", time: "2026-04-27 11:24",
    acknowledged: false, expanded: false },
  { id: "a3", severity: "LOW",    type: "MAINTENANCE", title: "MQTT 응답 지연",
    content: "포장 2호기 MQTT 응답 시간 기준치 일시 초과.",
    code: "MQ-004",    robotId: "ur5e-02", time: "2026-04-27 09:18",
    acknowledged: true, expanded: false },
  { id: "msg-seed-1", severity: "LOW", type: "ANNOUNCEMENT", title: "오늘 17:00 회식 안내",
    content: "퇴근 후 1층 로비에서 모입니다. 가능한 분만 참여 부탁드려요.",
    code: "ANNOUNCE", robotId: null, time: "2026-04-27 09:00",
    senderName: "김사장", senderRole: "admin", target: "ALL",
    acknowledged: false, expanded: false },
];

const managerGroupId = "wg-packing";
const workerRobotIds = ["ur5e-01"];

const jobs = [
  { id: "job-1", name: "Box Palletizing", description: "포장 라인 기본 적재 작업", targetGroupId: "wg-packing", robotIds: ["ur5e-01", "ur5e-02"], status: "READY" },
  { id: "job-2", name: "Conveyor Pick", description: "컨베이어 감지 후 Pick 작업", targetGroupId: "wg-packing", robotIds: ["ur5e-01"], status: "READY" },
  { id: "job-3", name: "Inspection Flow", description: "검수 라인 비전 확인 작업", targetGroupId: "wg-inspection", robotIds: ["ur5e-03"], status: "READY" },
  { id: "job-4", name: "Simulation Dry Run", description: "실험실 시뮬레이션 점검", targetGroupId: "wg-lab", robotIds: ["sim-ur5e-01"], status: "READY" },
];

const $  = (s) => document.querySelector(s);
const $$ = (s) => [...document.querySelectorAll(s)];

function showToast(msg) {
  const t = $("#toast");
  t.textContent = msg;
  t.classList.add("show");
  clearTimeout(showToast._t);
  showToast._t = setTimeout(() => t.classList.remove("show"), 2400);
}

// ===== Auth =====
function showAuth(view) {
  state.authView = view;
  $$("[data-auth]").forEach(el => el.classList.toggle("active", el.dataset.auth === view));
}

function login() {
  state.currentUser.username = $("#loginUsername").value || "manager01";
  state.currentUser.siteRole = $("#loginRoleSelect")?.value || "manager";
  state.loggedIn = true;
  $("#loginError").hidden = true;
  $("#authShell").hidden = true;
  $("#appShell").hidden = false;
  document.body.dataset.screen = "app";
  $("#accountName").textContent = state.currentUser.username;
  applyRoleVisibility();
  renderRobotSelection();
  renderEmergency();
  renderJobSelection();
  renderMicToggle();
  renderBroadcastCard();
  renderAlerts();
  showToast(`${state.currentUser.username}님 로그인 (${state.currentUser.siteRole})`);
}

function applyRoleVisibility() {
  const role = state.currentUser.siteRole;
  const robotCard = $("#robotSelectCard");
  const card = $("#broadcastCard");
  const chip = $("#accountRoleChip");
  if (robotCard) robotCard.hidden = !["admin", "manager"].includes(role);
  if (card) card.hidden = !["admin", "manager"].includes(role);
  if (chip) {
    chip.hidden = !role;
    chip.textContent = role;
  }
}

// ===== Robot Selection =====
function visibleRobots() {
  if (state.currentUser.siteRole === "admin") return robots;
  if (state.currentUser.siteRole === "worker") return robots.filter(r => workerRobotIds.includes(r.id));
  return robots.filter(r => r.groupId === managerGroupId);
}

function renderRobotSelection() {
  const root = $("#robotSelectList");
  if (!root) return;
  const list = visibleRobots();
  state.selectedRobotIds = state.selectedRobotIds.filter(id => list.some(r => r.id === id));
  if (state.selectedRobotIds.length === 0 && list.length > 0) state.selectedRobotIds = [list[0].id];
  $("#selectedRobotCount").textContent = `${state.selectedRobotIds.length}대 선택`;
  $("#robotScopeNote").textContent = state.currentUser.siteRole === "admin"
    ? "admin은 사이트 전체 로봇을 선택할 수 있습니다."
    : "manager는 본인 그룹 로봇만 선택할 수 있습니다.";
  root.innerHTML = list.map(r => `
    <label class="robot-select-item ${state.selectedRobotIds.includes(r.id) ? "selected" : ""}">
      <input type="checkbox" value="${r.id}" ${state.selectedRobotIds.includes(r.id) ? "checked" : ""} ${r.status === "OFFLINE" ? "disabled" : ""}>
      <span>
        <strong>${r.name}</strong>
        <small>${r.id} · ${r.status}</small>
      </span>
    </label>
  `).join("");
}

function logout() {
  state.loggedIn = false;
  $("#authShell").hidden = false;
  $("#appShell").hidden = true;
  document.body.dataset.screen = "login";
  showAuth("login");
}

// ===== Emergency =====
function renderEmergency() {
  const scopedRobots = visibleRobots();
  const online = scopedRobots.filter(r => r.status !== "OFFLINE").length;
  const offline = scopedRobots.length - online;
  $("#emergencyTitle").textContent = state.currentUser.siteRole === "worker" ? "할당 로봇 정지" : "선택 로봇 정지";
  $("#emergencyHelp").textContent = state.currentUser.siteRole === "worker"
    ? "내게 할당된 로봇에 정지 명령 발행"
    : "선택한 로봇에 정지 명령 발행";
  $("#onlineCount").textContent = online;
  $("#offlineCount").textContent = offline;
  $("#lastEstopText").textContent = state.lastEstopAt
    ? `최근 E-Stop: ${state.lastEstopAt} · 누적 ${state.estopCount}회`
    : "최근 E-Stop: 발행 이력 없음";
}

function fireEStop() {
  const selected = visibleRobots().filter(r => state.selectedRobotIds.includes(r.id));
  if (selected.length === 0) {
    showToast("정지할 로봇을 선택하세요.");
    return;
  }
  const scopeText = state.currentUser.siteRole === "admin" ? "사이트" : state.currentUser.siteRole === "manager" ? "본인 그룹" : "할당";
  const ok = confirm(`⛔ ${scopeText} 선택 로봇 ${selected.length}대를 즉시 중단하시겠습니까?\n실제 API: POST /robots/stop · confirmText=\"ROBOT_STOP\"`);
  if (!ok) return;
  state.estopCount += 1;
  state.lastEstopAt = new Date().toISOString().slice(0, 16).replace("T", " ");
  renderEmergency();
  showToast(`🚨 ${selected.length}대에 정지 명령 발행`);
}

// ===== Job selection / start =====
function visibleJobs() {
  if (state.currentUser.siteRole === "admin") return jobs;
  if (state.currentUser.siteRole === "worker") return jobs.filter(job => job.robotIds.some(robotId => workerRobotIds.includes(robotId)));
  return jobs.filter(job => job.targetGroupId === managerGroupId);
}

function renderJobSelection() {
  const root = $("#jobSelectList");
  if (!root) return;

  const list = visibleJobs();
  if (!list.some(job => job.id === state.selectedJobId) && list.length > 0) {
    state.selectedJobId = list[0].id;
  }

  const selectedJob = list.find(job => job.id === state.selectedJobId);
  $("#selectedJobBadge").textContent = selectedJob ? "작업 1개" : "작업 없음";
  $("#jobStartScopeHelp").textContent = state.currentUser.siteRole === "admin"
    ? "admin은 사이트 전체 작업 중 선택해 시작할 수 있습니다."
    : state.currentUser.siteRole === "manager"
      ? "manager는 본인 그룹에 예약된 작업만 시작할 수 있습니다."
      : "worker는 본인에게 할당된 로봇의 예약 작업만 시작할 수 있습니다.";
  $("#jobStartTargetText").textContent = selectedJob
    ? `선택 로봇 ${state.selectedRobotIds.length}대에 시작 명령 발행`
    : "시작할 작업이 없습니다";
  $("#lastJobStartText").textContent = state.lastJobStartAt
    ? `최근 작업 시작: ${state.lastJobStartAt} · 누적 ${state.jobStartCount}회`
    : "최근 작업 시작: 발행 이력 없음";
  $("#jobStartBtn").disabled = !selectedJob || state.selectedRobotIds.length === 0;

  if (list.length === 0) {
    root.innerHTML = `<div class="job-empty">시작 가능한 작업이 없습니다.</div>`;
    return;
  }

  root.innerHTML = list.map(job => {
    const availableRobots = visibleRobots().filter(robot => job.robotIds.includes(robot.id));
    return `
      <label class="job-select-item ${state.selectedJobId === job.id ? "selected" : ""}">
        <input type="radio" name="mobileJob" value="${job.id}" ${state.selectedJobId === job.id ? "checked" : ""}>
        <span>
          <strong>${job.name}</strong>
          <small>${job.description}</small>
          <em>${availableRobots.length}대 대상 · ${job.status}</em>
        </span>
      </label>
    `;
  }).join("");
}

function startSelectedJob() {
  const job = visibleJobs().find(item => item.id === state.selectedJobId);
  const selected = visibleRobots().filter(robot => state.selectedRobotIds.includes(robot.id));
  if (!job) {
    showToast("시작할 작업을 선택하세요.");
    return;
  }
  if (selected.length === 0) {
    showToast("작업을 시작할 로봇을 선택하세요.");
    return;
  }
  const unavailable = selected.filter(robot => !job.robotIds.includes(robot.id));
  if (unavailable.length > 0) {
    showToast("선택 작업 대상에 포함된 로봇만 시작할 수 있습니다.");
    return;
  }
  const ok = confirm(`▶ '${job.name}' 작업을 선택 로봇 ${selected.length}대에서 시작하시겠습니까?\n실제 API: POST /jobs/{jobId}/execute`);
  if (!ok) return;
  state.jobStartCount += 1;
  state.lastJobStartAt = new Date().toISOString().slice(0, 16).replace("T", " ");
  renderJobSelection();
  showToast(`▶ ${job.name} 시작 명령 발행`);
}

// ===== 마이크 음소거/해제 (작업 시작 후 STT 음성 명령 토글) =====
function renderMicToggle() {
  const btn = $("#micToggleBtn");
  if (!btn) return;
  const enabled = state.micEnabled;
  btn.classList.toggle("active", enabled);
  btn.setAttribute("aria-pressed", String(enabled));
  $("#micToggleIcon").textContent = enabled ? "🎤" : "🔇";
  $("#micToggleTitle").textContent = enabled ? "마이크 켜짐" : "마이크 음소거";
  $("#micToggleHint").textContent = enabled
    ? "탭하여 마이크를 음소거합니다."
    : "탭하여 음성 명령 마이크를 켭니다.";
}

function toggleMicrophone() {
  state.micEnabled = !state.micEnabled;
  renderMicToggle();
  showToast(state.micEnabled ? "🎤 마이크 켜짐" : "🔇 마이크 음소거");
}

// ===== Broadcast (admin / manager → 직원에게 알림 발송) =====
function renderBroadcastCard() {
  const sub = $("#broadcastLastSent");
  if (!sub) return;
  const isSiteAdmin = state.currentUser.siteRole === "admin";
  $("#broadcastScopeLabel").textContent = isSiteAdmin ? "📢 admin" : "📢 manager";
  $("#broadcastScopeHelp").textContent = isSiteAdmin
    ? "사이트 전체 또는 특정 직원에게 공지를 보낼 수 있습니다"
    : "본인 그룹 직원에게만 알림을 보낼 수 있습니다";
  $("#broadcastOpenHelp").textContent = isSiteAdmin
    ? "제목 + 본문 → 전체 직원 또는 특정 직원"
    : "제목 + 본문 → 본인 그룹 직원";
  sub.textContent = state.lastBroadcastAt
    ? `최근 알림: ${state.lastBroadcastAt} · 누적 ${state.broadcastCount}회`
    : "최근 알림: 아직 없음";
}

function openBroadcastModal() {
  $("#broadcastTitle").value = "";
  $("#broadcastContent").value = "";
  const targetSelect = $("#broadcastTargetSelect");
  const isSiteAdmin = state.currentUser.siteRole === "admin";
  [...targetSelect.options].forEach(opt => {
    opt.hidden = !isSiteAdmin && opt.value !== "GROUP";
  });
  targetSelect.value = isSiteAdmin ? "ALL" : "GROUP";
  $("#broadcastSeverity").value = "LOW";
  $("#broadcastError").hidden = true;
  $("#broadcastModal").hidden = false;
  setTimeout(() => $("#broadcastTitle").focus(), 50);
}

function closeBroadcastModal() {
  $("#broadcastModal").hidden = true;
}

function sendBroadcast() {
  const title = $("#broadcastTitle").value.trim();
  const content = $("#broadcastContent").value.trim();
  const target = $("#broadcastTargetSelect").value;
  const severity = $("#broadcastSeverity").value;
  const err = $("#broadcastError");

  if (!title) {
    err.hidden = false;
    err.textContent = "제목을 입력하세요.";
    return;
  }
  if (!content) {
    err.hidden = false;
    err.textContent = "내용을 입력하세요.";
    return;
  }
  err.hidden = true;

  const now = new Date().toISOString().slice(0, 16).replace("T", " ");
  alerts.unshift({
    id: `msg-${Date.now()}`,
    severity,
    type: "ANNOUNCEMENT",
    title,
    content,
    code: "ANNOUNCE",
    robotId: null,
    time: now,
    senderName: state.currentUser.username,
    senderRole: state.currentUser.siteRole,
    target,
    acknowledged: false,
    expanded: false,
  });

  state.broadcastCount += 1;
  state.lastBroadcastAt = now;
  renderBroadcastCard();
  renderAlerts();
  closeBroadcastModal();

  const targetLabel = target === "ALL" ? "전체 직원" : target === "GROUP" ? "본인 그룹" : target;
  const apiHint = state.currentUser.siteRole === "admin"
    ? "ALERT-003 SITE announcement"
    : "ALERT-003 manager group announcement";
  showToast(`📢 ${targetLabel}에게 알림 발송 — ${apiHint}`);
}

// ===== Alerts =====
function formatTarget(target) {
  if (target === "ALL") return "전체 직원";
  if (target === "GROUP") return "본인 그룹";
  return target;
}

function renderAlerts() {
  const filter = state.alertFilter;
  let list = [...alerts];
  if (filter === "HIGH") list = list.filter(a => a.severity === "HIGH");
  else if (filter === "unack") list = list.filter(a => !a.acknowledged);
  else if (filter === "ANNOUNCEMENT") list = list.filter(a => a.type === "ANNOUNCEMENT");

  $("#alertCount").textContent = `${list.length}건`;

  const root = $("#alertList");
  if (list.length === 0) {
    root.innerHTML = `<div class="alert-empty">표시할 알림이 없습니다.</div>`;
    return;
  }

  root.innerHTML = list.map(a => {
    const robot = robots.find(r => r.id === a.robotId);
    const isAnnounce = a.type === "ANNOUNCEMENT";
    const cardClass = isAnnounce ? "ANNOUNCEMENT" : a.severity;
    const headLine = isAnnounce
      ? `${a.time} · 보낸이 ${a.senderName || "—"} (${a.senderRole || "admin"}) · 대상 ${formatTarget(a.target)}`
      : `${a.time} · ${a.code} · ${robot?.name || a.robotId || "—"}`;
    const detailRows = isAnnounce
      ? `
          <div class="meta-row"><span>유형</span><span>공지 (관리자 발송)</span></div>
          <div class="meta-row"><span>보낸이</span><span>${a.senderName || "—"}</span></div>
          <div class="meta-row"><span>대상</span><span>${formatTarget(a.target)}</span></div>
          <div class="meta-row"><span>심각도</span><span>${a.severity}</span></div>
          <div class="meta-row"><span>확인 여부</span><span>${a.acknowledged ? "확인 완료" : "미확인"}</span></div>`
      : `
          <div class="meta-row"><span>유형</span><span>${a.type}</span></div>
          <div class="meta-row"><span>심각도</span><span>${a.severity}</span></div>
          <div class="meta-row"><span>확인 여부</span><span>${a.acknowledged ? "확인 완료" : "미확인"}</span></div>`;

    return `
      <div class="alert-item ${cardClass}${a.acknowledged ? " acknowledged" : ""}${a.expanded ? " expanded" : ""}" data-alert-id="${a.id}">
        <div class="alert-item-head">
          <strong>${a.title}</strong>
          <span class="severity-pill">${isAnnounce ? "공지" : a.severity}</span>
        </div>
        <small class="alert-meta">${headLine}</small>
        <div class="alert-item-detail">
          <p>${a.content}</p>
          ${detailRows}
          <button class="alert-ack-btn" data-ack="${a.id}" ${a.acknowledged ? "disabled" : ""}>
            ${a.acknowledged ? "확인 완료" : "확인 처리"}
          </button>
        </div>
      </div>
    `;
  }).join("");
}

// ===== Cooldown =====
function startCooldown(key, sec, onTick) {
  state.cooldown[key] = sec;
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
  // Auth navigation
  $$("[data-go-auth]").forEach(b => b.addEventListener("click", () => showAuth(b.dataset.goAuth)));

  // App store buttons (prototype: toast)
  $$("[data-os]").forEach(b => b.addEventListener("click", () => {
    const os = b.dataset.os;
    const label = { ios: "iOS App Store", android: "Google Play" }[os] || os;
    showToast(`${label} 페이지로 이동 (예시)`);
  }));

  // Login / logout
  $("#loginBtn").addEventListener("click", login);
  $("#loginUsername").addEventListener("keydown", e => { if (e.key === "Enter") login(); });
  $("#loginPassword").addEventListener("keydown", e => { if (e.key === "Enter") login(); });
  $("#logoutBtn").addEventListener("click", logout);

  // Email verify
  $("#resendVerifyBtn").addEventListener("click", () => {
    if (state.cooldown.verify > 0) return;
    showToast("인증 메일 재발송됨");
    startCooldown("verify", 60, n => $("#verifyCooldown").innerHTML = `재발송 대기: <strong>${n}</strong>초`);
  });

  // Password reset
  $("#pwSendBtn").addEventListener("click", () => {
    if (state.cooldown.pwReset > 0) return;
    $("#pwSendOk").hidden = false;
    $("#pwCooldown").hidden = false;
    startCooldown("pwReset", 60, n => $("#pwCooldown").innerHTML = `발송 대기: <strong>${n}</strong>초`);
  });

  // Emergency Stop
  $("#emergencyBtn").addEventListener("click", fireEStop);

  // Robot selection
  $("#robotSelectList").addEventListener("change", e => {
    const input = e.target.closest("input[type='checkbox']");
    if (!input) return;
    if (input.checked) {
      state.selectedRobotIds = [...new Set([...state.selectedRobotIds, input.value])];
    } else {
      state.selectedRobotIds = state.selectedRobotIds.filter(id => id !== input.value);
    }
    renderRobotSelection();
    renderEmergency();
    renderJobSelection();
  });

  // Job selection / start
  $("#jobSelectList").addEventListener("change", e => {
    const input = e.target.closest("input[type='radio']");
    if (!input) return;
    state.selectedJobId = input.value;
    renderJobSelection();
  });
  $("#jobStartBtn").addEventListener("click", startSelectedJob);
  $("#micToggleBtn").addEventListener("click", toggleMicrophone);

  // Broadcast (admin / manager)
  $("#broadcastOpenBtn").addEventListener("click", openBroadcastModal);
  $("#broadcastCloseBtn").addEventListener("click", closeBroadcastModal);
  $("#broadcastCancelBtn").addEventListener("click", closeBroadcastModal);
  $("#broadcastSendBtn").addEventListener("click", sendBroadcast);
  $("#broadcastModal").addEventListener("click", (e) => {
    if (e.target === e.currentTarget) closeBroadcastModal();
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !$("#broadcastModal").hidden) closeBroadcastModal();
  });

  // Alert filters
  $$("[data-alert-filter]").forEach(b => b.addEventListener("click", () => {
    state.alertFilter = b.dataset.alertFilter;
    $$("[data-alert-filter]").forEach(x => x.classList.toggle("active", x === b));
    renderAlerts();
  }));

  // Alert click — toggle expand / ack
  $("#alertList").addEventListener("click", e => {
    const ackBtn = e.target.closest("[data-ack]");
    if (ackBtn) {
      e.stopPropagation();
      const a = alerts.find(x => x.id === ackBtn.dataset.ack);
      if (a && !a.acknowledged) {
        a.acknowledged = true;
        renderAlerts();
        showToast("알림 확인 처리됨");
      }
      return;
    }
    const item = e.target.closest("[data-alert-id]");
    if (!item) return;
    const a = alerts.find(x => x.id === item.dataset.alertId);
    if (a) {
      a.expanded = !a.expanded;
      renderAlerts();
    }
  });
}

// ===== Init =====
showAuth("login");
bindEvents();
