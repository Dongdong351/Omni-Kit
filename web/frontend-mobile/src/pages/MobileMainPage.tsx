import { useEffect, useMemo, useState, type FormEvent } from 'react';
import { useAuth } from '../lib/auth/AuthContext';
import { getRobots, stopRobot, type RobotSummary } from '../lib/api/robot';
import { getJobs, runJob, type JobRecipe } from '../lib/api/job';
import { acknowledgeAlert, getAlerts, sendAnnouncement, type Alert, type AnnouncementPayload, type AnnouncementSeverity } from '../lib/api/alert';
import { getSiteGroups, getSiteMembers, type SiteGroup, type SiteMember } from '../lib/api/site';
import { idempotencyKey } from '../lib/http';
import type { SiteRole, UserGroupSummary } from '../lib/auth/types';

// 와이어프레임 #1~#4 섹션을 React 로 구현.
// 모든 역할(admin/manager/operator)이 로봇을 선택해 조작할 수 있다 — operator 도 본인 그룹 로봇 권한 있음.
// 정책: 한 번에 1대만 선택 가능. backend GET /robots 가 역할별 스코프(전체/본인 그룹)를 자동 제한.
type AlertFilter = 'all' | 'unack' | 'HIGH' | 'ANNOUNCEMENT';

export function MobileMainPage() {
  const { user, logout } = useAuth();
  const [robots, setRobots] = useState<RobotSummary[]>([]);
  const [jobs, setJobs] = useState<JobRecipe[]>([]);
  const [alerts, setAlerts] = useState<Alert[]>([]);
  const [selectedRobotId, setSelectedRobotId] = useState<string | null>(null);
  const [selectedJobId, setSelectedJobId] = useState<string | null>(null);
  const [alertFilter, setAlertFilter] = useState<AlertFilter>('all');
  const [lastEstop, setLastEstop] = useState<string | null>(null);
  const [lastJobStart, setLastJobStart] = useState<string | null>(null);
  const [micOn, setMicOn] = useState(false);
  const [toast, setToast] = useState<string | null>(null);
  // admin/manager 전용 — 알림 발송 모달 / 마지막 발송 시각.
  const [broadcastOpen, setBroadcastOpen] = useState(false);
  const [lastBroadcastAt, setLastBroadcastAt] = useState<string | null>(null);

  const isPrivileged = user?.authority === 'admin' || user?.authority === 'manager';

  useEffect(() => {
    let cancelled = false;
    Promise.allSettled([getRobots(), getJobs(), getAlerts({ limit: 30 })]).then(([r, j, a]) => {
      if (cancelled) return;
      if (r.status === 'fulfilled') {
        setRobots(r.value);
        // 첫 로봇을 기본 선택 — 사용자가 굳이 탭하지 않아도 정지/시작이 동작.
        if (r.value[0]) setSelectedRobotId(r.value[0].robotId);
      }
      if (j.status === 'fulfilled') {
        setJobs(j.value);
        if (j.value[0]) setSelectedJobId(j.value[0].recipeId);
      }
      if (a.status === 'fulfilled') setAlerts(a.value);
    });
    return () => { cancelled = true; };
  }, []);

  const onlineCount = useMemo(() => robots.filter((r) => r.mqttStatus === 'ONLINE').length, [robots]);
  const offlineCount = useMemo(() => robots.filter((r) => r.mqttStatus === 'OFFLINE').length, [robots]);

  const filteredAlerts = useMemo(() => {
    return alerts.filter((alert) => {
      if (alertFilter === 'all') return true;
      if (alertFilter === 'unack') return !alert.isRead;
      if (alertFilter === 'HIGH') return alert.severity === 'ERROR' || alert.severity === 'CRITICAL';
      if (alertFilter === 'ANNOUNCEMENT') return alert.alertType === 'ANNOUNCEMENT';
      return true;
    });
  }, [alerts, alertFilter]);

  const selectedRobot = useMemo(
    () => robots.find((r) => r.robotId === selectedRobotId) ?? null,
    [robots, selectedRobotId],
  );

  async function handleStop() {
    if (!selectedRobotId) {
      setToast('정지할 로봇을 선택하세요.');
      return;
    }
    try {
      await stopRobot(selectedRobotId, 'Mobile emergency stop', idempotencyKey());
      setLastEstop(new Date().toLocaleTimeString('ko-KR'));
      setToast(`${selectedRobot?.name ?? '선택 로봇'} 정지 명령 발행됨`);
    } catch (err) {
      setToast(err instanceof Error ? err.message : '정지 명령 실패');
    }
  }

  async function handleStartJob() {
    if (!selectedJobId) {
      setToast('시작할 작업을 선택하세요.');
      return;
    }
    if (!selectedRobotId) {
      setToast('대상 로봇을 선택하세요.');
      return;
    }
    try {
      await runJob({ recipeId: selectedJobId, robotId: selectedRobotId }, idempotencyKey());
      setLastJobStart(new Date().toLocaleTimeString('ko-KR'));
      const job = jobs.find((j) => j.recipeId === selectedJobId);
      setToast(`작업 시작: ${job?.name ?? selectedJobId}`);
    } catch (err) {
      setToast(err instanceof Error ? err.message : '작업 시작 실패');
    }
  }

  async function handleAcknowledge(alertId: string) {
    try {
      await acknowledgeAlert(alertId);
      setAlerts((current) => current.map((a) => a.alertId === alertId ? { ...a, isRead: true, readAt: new Date().toISOString() } : a));
    } catch (err) {
      setToast(err instanceof Error ? err.message : '확인 실패');
    }
  }

  return (
    <div className="app-shell">
      <header className="mobile-header">
        <div className="brand">
          <div className="brand-mark">PX</div>
          <strong>Omni-Kit</strong>
        </div>
        <div className="mobile-account">
          <span className="role-chip">{user?.authority ?? 'operator'}</span>
          <span>{user?.name ?? user?.employeeNumber ?? ''}</span>
          <button className="logout-btn" aria-label="로그아웃" title="로그아웃" onClick={() => { void logout(); }}>⏻</button>
        </div>
      </header>

      <main className="main">
        {/* 1. 로봇 선택 — 모든 역할 노출. 한 번에 1대만 선택 가능 (라디오 선택 패턴). */}
        <section className="robot-select-card">
          <div className="robot-select-head">
            <h2>로봇 선택</h2>
            <span className="count-badge">{selectedRobot ? '1대 선택' : '미선택'}</span>
          </div>
          <p className="robot-select-note">
            {user?.authority === 'admin'
              ? 'admin은 사이트 전체 로봇 중 1대를 선택해 조작합니다.'
              : '본인 그룹 로봇 중 1대를 선택해 조작합니다.'}
          </p>
          <div className="robot-select-list" role="radiogroup" aria-label="조작 대상 로봇">
            {robots.map((robot) => {
              const isSelected = selectedRobotId === robot.robotId;
              return (
                <button
                  key={robot.robotId}
                  type="button"
                  role="radio"
                  aria-checked={isSelected}
                  className={`robot-select-item${isSelected ? ' selected' : ''}`}
                  onClick={() => setSelectedRobotId(robot.robotId)}
                >
                  <span>
                    <strong>{robot.name}</strong>
                    <small>{robot.modelName} · {robot.operationStatus}</small>
                  </span>
                  <span className={`status-pill ${robot.mqttStatus === 'ONLINE' ? 'online' : 'offline'}`}>
                    <span className="dot" />{robot.mqttStatus ?? 'UNKNOWN'}
                  </span>
                </button>
              );
            })}
            {!robots.length && <p className="auth-help">표시할 로봇이 없습니다.</p>}
          </div>
        </section>


        {/* 2. 정지 */}
        <section className="emergency-card">
          <div className="emergency-meta">
            <span className="status-pill online"><span className="dot" />{onlineCount}대 가동</span>
            <span className="status-pill offline"><span className="dot" />{offlineCount}대 오프라인</span>
          </div>
          <button className="emergency-btn" type="button" onClick={() => { void handleStop(); }} disabled={!selectedRobotId}>
            <span className="emergency-icon">⛔</span>
            <span className="emergency-label">
              <strong>선택 로봇 정지</strong>
              <small>{selectedRobot ? `${selectedRobot.name} 에 정지 명령 발행` : '대상 로봇을 선택하세요'}</small>
            </span>
          </button>
          <small className="emergency-sub">최근 E-Stop: {lastEstop ?? '발행 이력 없음'}</small>
        </section>

        {/* 3. 작업 선택 및 시작 */}
        <section className="job-start-card">
          <div className="job-start-head">
            <div>
              <h2>작업 선택 및 시작</h2>
              <small>선택한 로봇에 작업을 시작합니다.</small>
            </div>
            <span className="count-badge">작업 {jobs.length}개</span>
          </div>
          <div className="job-select-list">
            {jobs.map((job) => (
              <button
                key={job.recipeId}
                type="button"
                className={`job-select-item${selectedJobId === job.recipeId ? ' selected' : ''}`}
                onClick={() => setSelectedJobId(job.recipeId)}
              >
                <span>
                  <strong>{job.name}</strong>
                  {job.description && <small>{job.description}</small>}
                </span>
                <span className="status-pill">{job.status}</span>
              </button>
            ))}
            {!jobs.length && <p className="auth-help">시작할 수 있는 작업이 없습니다.</p>}
          </div>
          <button className="job-start-btn" type="button" onClick={() => { void handleStartJob(); }} disabled={!selectedRobotId || !selectedJobId}>
            <span className="job-start-icon">▶</span>
            <span className="job-start-label">
              <strong>선택 작업 시작</strong>
              <small>{selectedRobot ? `${selectedRobot.name} 에 시작 명령 발행` : '대상 로봇을 선택하세요'}</small>
            </span>
          </button>
          <button
            className="mic-toggle-btn"
            type="button"
            aria-pressed={micOn}
            onClick={() => setMicOn((v) => !v)}
          >
            <span className="mic-toggle-icon">{micOn ? '🎙️' : '🔇'}</span>
            <span className="mic-toggle-label">
              <strong>{micOn ? '마이크 켜짐' : '마이크 음소거'}</strong>
              <small>{micOn ? '음성 명령 수신 중' : '탭하여 음성 명령 마이크를 켭니다.'}</small>
            </span>
          </button>
          <small className="job-start-sub">최근 작업 시작: {lastJobStart ?? '발행 이력 없음'}</small>
        </section>

        {/* 4. 알림 확인 */}
        <section className="alerts-section">
          <div className="alerts-section-head">
            <h2>알림 확인</h2>
            <span className="count-badge">{filteredAlerts.length}건</span>
          </div>
          <div className="alert-filter" role="tablist">
            {(['all', 'unack', 'HIGH', 'ANNOUNCEMENT'] as const).map((value) => (
              <button
                key={value}
                type="button"
                className={`chip-filter${alertFilter === value ? ' active' : ''}`}
                onClick={() => setAlertFilter(value)}
              >
                {value === 'all' ? '전체' : value === 'unack' ? '미확인' : value === 'HIGH' ? '긴급' : '공지'}
              </button>
            ))}
          </div>
          <div className="alert-list">
            {filteredAlerts.map((alert) => (
              <article key={alert.alertId} className={`alert-item severity-${alert.severity.toLowerCase()}${alert.isRead ? ' acked' : ''}`}>
                <div>
                  <strong>{alert.title}</strong>
                  <small>{new Date(alert.createdAt).toLocaleString('ko-KR')}</small>
                  {alert.content && <p>{alert.content}</p>}
                </div>
                {alert.isRead
                  ? <span className="status-pill success">확인</span>
                  : <button className="ghost-btn" type="button" onClick={() => { void handleAcknowledge(alert.alertId); }}>확인</button>}
              </article>
            ))}
            {!filteredAlerts.length && <p className="auth-help">표시할 알림이 없습니다.</p>}
          </div>
        </section>

        {/* 5. 알림 전송 (admin / manager 전용) */}
        {isPrivileged && (
          <section className="broadcast-card">
            <div className="broadcast-head">
              <span className="broadcast-eyebrow">📢 {user?.authority === 'admin' ? '사이트 관리자' : '그룹 매니저'}</span>
              <h2>알림 전송</h2>
              <small>
                {user?.authority === 'admin'
                  ? 'admin은 사이트 전체 직원에게 발송합니다.'
                  : 'manager는 본인 그룹 직원에게 발송합니다.'}
              </small>
            </div>
            <button className="broadcast-open-btn" type="button" onClick={() => setBroadcastOpen(true)}>
              <span className="broadcast-open-icon">✉</span>
              <span className="broadcast-open-label">
                <strong>새 알림 작성</strong>
                <small>제목 + 본문 → 권한 범위 내 대상</small>
              </span>
            </button>
            <small className="broadcast-sub">최근 알림: {lastBroadcastAt ?? '아직 없음'}</small>
          </section>
        )}
      </main>

      {isPrivileged && broadcastOpen && user && (
        <BroadcastModal
          siteId={user.siteId}
          authority={user.authority}
          userGroups={user.groups}
          onClose={() => setBroadcastOpen(false)}
          onSend={async (payload) => {
            await sendAnnouncement(user.siteId, payload, idempotencyKey());
            setLastBroadcastAt(new Date().toLocaleTimeString('ko-KR'));
            setToast('알림 발송 완료');
            setBroadcastOpen(false);
            // 발송 직후 목록 갱신 (본인도 수신 대상이면 즉시 노출).
            getAlerts({ limit: 30 }).then(setAlerts).catch(() => undefined);
          }}
        />
      )}

      {toast && (
        <div className="toast" role="status" aria-live="polite" onClick={() => setToast(null)}>{toast}</div>
      )}
    </div>
  );
}

interface BroadcastModalProps {
  siteId: string;
  authority: SiteRole;
  userGroups: UserGroupSummary[];
  onClose: () => void;
  onSend: (payload: AnnouncementPayload) => Promise<void>;
}

type BroadcastMode = 'ALL' | 'GROUPS' | 'USERS';

// 데스크톱 알림/이벤트 탭의 공지 발송 다이얼로그(AnnouncementDialog)와 동일 패턴:
//   - 3 모드 토글: 전체 / 그룹 / 개인 (mutually exclusive)
//   - admin 초기 모드 = ALL, manager 초기 모드 = GROUPS
//   - visibleMembers : admin 제외, manager 는 operator only + 본인 그룹 소속
//   - payload : 모드별로 targetGroupIds 또는 targetUserIds 하나만 채워 전송
function BroadcastModal({ siteId, authority, userGroups, onClose, onSend }: BroadcastModalProps) {
  const isAdmin = authority === 'admin';
  const [title, setTitle] = useState('');
  const [content, setContent] = useState('');
  const [severity, setSeverity] = useState<AnnouncementSeverity>('LOW');
  const [mode, setMode] = useState<BroadcastMode>(isAdmin ? 'ALL' : 'GROUPS');
  const [selectedGroupIds, setSelectedGroupIds] = useState<string[]>([]);
  const [selectedUserIds, setSelectedUserIds] = useState<string[]>([]);
  const [memberQuery, setMemberQuery] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [groups, setGroups] = useState<SiteGroup[]>([]);
  const [members, setMembers] = useState<SiteMember[]>([]);
  const [loadingTargets, setLoadingTargets] = useState(false);

  const ownGroupIds = useMemo(() => new Set(userGroups.map((g) => g.groupId)), [userGroups]);

  // ALL 모드는 호출 생략, GROUPS/USERS 진입 시 필요한 쪽만 lazy 로드.
  useEffect(() => {
    if (mode === 'ALL') return;
    setLoadingTargets(true);
    const tasks: Promise<unknown>[] = [];
    if (mode === 'GROUPS' && !groups.length) {
      tasks.push(getSiteGroups(siteId).then(setGroups).catch(() => setGroups([])));
    }
    if (mode === 'USERS' && !members.length) {
      tasks.push(getSiteMembers(siteId).then(setMembers).catch(() => setMembers([])));
    }
    if (!tasks.length) {
      setLoadingTargets(false);
      return;
    }
    Promise.allSettled(tasks).finally(() => setLoadingTargets(false));
  }, [mode, siteId, groups.length, members.length]);

  // 데스크톱과 동일: manager 는 본인 그룹만.
  const visibleGroups = useMemo(
    () => (isAdmin ? groups : groups.filter((g) => ownGroupIds.has(g.groupId))),
    [groups, isAdmin, ownGroupIds],
  );

  // 데스크톱과 동일: admin 직원은 제외(공지 대상에서 자기 제외). manager 는 operator only + 본인 그룹.
  const visibleMembers = useMemo(() => {
    const base = members.filter((m) => m.status === 'ACTIVE' && m.authority !== 'admin');
    const scoped = isAdmin
      ? base
      : base.filter((m) => m.authority === 'operator' && m.groupId && ownGroupIds.has(m.groupId));
    const query = memberQuery.trim().toLowerCase();
    if (!query) return scoped;
    return scoped.filter((m) =>
      m.name.toLowerCase().includes(query)
      || m.employeeNumber.toLowerCase().includes(query)
      || (m.groupName ?? '').toLowerCase().includes(query),
    );
  }, [members, isAdmin, ownGroupIds, memberQuery]);

  const targetSummary = useMemo(() => {
    if (mode === 'ALL') return isAdmin ? '사이트 전체 active 사용자' : '내 그룹들의 operator 전원';
    if (mode === 'GROUPS') return `선택 그룹 ${selectedGroupIds.length}개`;
    return `선택 인원 ${selectedUserIds.length}명`;
  }, [mode, isAdmin, selectedGroupIds.length, selectedUserIds.length]);

  function toggleId(list: string[], setList: (next: string[]) => void, id: string) {
    setList(list.includes(id) ? list.filter((item) => item !== id) : [...list, id]);
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submitting) return;
    setError(null);
    const t = title.trim();
    const c = content.trim();
    if (!t || !c) {
      setError('제목과 내용을 입력하세요.');
      return;
    }
    if (mode === 'GROUPS' && selectedGroupIds.length === 0) {
      setError('대상 그룹을 1개 이상 선택하세요.');
      return;
    }
    if (mode === 'USERS' && selectedUserIds.length === 0) {
      setError('대상 인원을 1명 이상 선택하세요.');
      return;
    }
    setSubmitting(true);
    try {
      const payload: AnnouncementPayload = {
        title: t,
        content: c,
        severity,
        ...(mode === 'GROUPS' ? { targetGroupIds: selectedGroupIds } : {}),
        ...(mode === 'USERS' ? { targetUserIds: selectedUserIds } : {}),
      };
      await onSend(payload);
    } catch (err) {
      setError(err instanceof Error ? err.message : '발송 실패');
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="broadcast-modal" onClick={onClose}>
      <div className="broadcast-dialog" role="dialog" aria-modal="true" aria-labelledby="broadcastTitle" onClick={(event) => event.stopPropagation()}>
        <header className="broadcast-dialog-head">
          <h3 id="broadcastTitle">새 알림 보내기</h3>
          <button className="broadcast-close-btn" aria-label="닫기" onClick={onClose}>×</button>
        </header>
        <form onSubmit={submit}>
          <div className="broadcast-dialog-body">
            <fieldset className="broadcast-target-mode">
              <legend>대상</legend>
              {/* 데스크톱 알림/이벤트 탭과 동일 3-모드 토글: 전체 / 그룹 / 개인. */}
              <div className="broadcast-mode-toggle" role="tablist" aria-label="알림 대상 유형">
                <button
                  type="button"
                  role="tab"
                  aria-selected={mode === 'ALL'}
                  className={`broadcast-mode-btn${mode === 'ALL' ? ' active' : ''}`}
                  onClick={() => setMode('ALL')}
                >
                  {isAdmin ? '전체 사이트' : '내 그룹 전체'}
                </button>
                <button
                  type="button"
                  role="tab"
                  aria-selected={mode === 'GROUPS'}
                  className={`broadcast-mode-btn${mode === 'GROUPS' ? ' active' : ''}`}
                  onClick={() => setMode('GROUPS')}
                >그룹</button>
                <button
                  type="button"
                  role="tab"
                  aria-selected={mode === 'USERS'}
                  className={`broadcast-mode-btn${mode === 'USERS' ? ' active' : ''}`}
                  onClick={() => setMode('USERS')}
                >개인</button>
              </div>

              {mode === 'GROUPS' && (
                <div className="broadcast-target-list broadcast-target-list--groups" role="group" aria-label="그룹 선택">
                  {loadingTargets && !visibleGroups.length && <p className="auth-help">대상 목록을 불러오는 중...</p>}
                  {!loadingTargets && visibleGroups.length === 0 && (
                    <p className="auth-help">선택 가능한 그룹이 없습니다.</p>
                  )}
                  {visibleGroups.map((group) => (
                    <label className="broadcast-target-row" key={group.groupId}>
                      <input
                        type="checkbox"
                        checked={selectedGroupIds.includes(group.groupId)}
                        onChange={() => toggleId(selectedGroupIds, setSelectedGroupIds, group.groupId)}
                      />
                      <span>
                        <strong>{group.name}</strong>
                        <small>매니저 {group.managerCount} · 작업자 {group.operatorCount}</small>
                      </span>
                    </label>
                  ))}
                </div>
              )}

              {mode === 'USERS' && (
                <div className="broadcast-target-list" role="group" aria-label="인원 선택">
                  <label className="broadcast-target-search">
                    <input
                      type="search"
                      placeholder="이름 · 사번 · 그룹명 검색"
                      value={memberQuery}
                      onChange={(event) => setMemberQuery(event.target.value)}
                    />
                  </label>
                  {loadingTargets && !visibleMembers.length && <p className="auth-help">대상 목록을 불러오는 중...</p>}
                  {!loadingTargets && visibleMembers.length === 0 && (
                    <p className="auth-help">선택 가능한 인원이 없습니다.</p>
                  )}
                  {visibleMembers.map((member) => (
                    <label className="broadcast-target-row" key={member.userId}>
                      <input
                        type="checkbox"
                        checked={selectedUserIds.includes(member.userId)}
                        onChange={() => toggleId(selectedUserIds, setSelectedUserIds, member.userId)}
                      />
                      <span>
                        <strong>{member.name}</strong>
                        <small>{member.employeeNumber} · {member.authority}{member.groupName ? ` · ${member.groupName}` : ''}</small>
                      </span>
                    </label>
                  ))}
                </div>
              )}

              <small className="broadcast-target-summary">발송 대상: {targetSummary}</small>
            </fieldset>
            <label>제목 *
              <input
                value={title}
                onChange={(event) => setTitle(event.target.value)}
                placeholder="예: 오늘 17:00 회식 안내"
                maxLength={100}
                required
                autoFocus
              />
            </label>
            <label>내용 *
              <textarea
                value={content}
                onChange={(event) => setContent(event.target.value)}
                rows={4}
                placeholder="간단한 안내 메시지를 입력하세요"
                maxLength={500}
                required
              />
            </label>
            <label>심각도
              <select value={severity} onChange={(event) => setSeverity(event.target.value as AnnouncementSeverity)}>
                <option value="LOW">LOW — 일반 안내</option>
                <option value="MEDIUM">MEDIUM — 주의 안내</option>
                <option value="HIGH">HIGH — 긴급 공지</option>
              </select>
            </label>
            {error && <div className="broadcast-error">{error}</div>}
          </div>
          <footer className="broadcast-dialog-foot">
            <button type="button" className="ghost-btn" onClick={onClose} disabled={submitting}>취소</button>
            <button type="submit" className="primary-btn" disabled={submitting}>{submitting ? '발송 중...' : '보내기'}</button>
          </footer>
        </form>
      </div>
    </div>
  );
}
