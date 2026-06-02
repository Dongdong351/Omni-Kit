import { useEffect, useState } from 'react';
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router';
import { BellRing, Bot, Briefcase, ChevronLeft, ChevronRight, Gauge, HardDrive, History, KeyRound, LayoutGrid, LogOut, MapPin, Settings2, ShieldCheck, Sliders, UserRound, UsersRound } from 'lucide-react';
import { useAuth, userDisplay } from '../../lib/auth/AuthContext';
import { isAdmin, type Alert } from '../../lib/auth/types';
import { acknowledgeAlert, getAlerts } from '../../lib/api/alert';
import { alertFromWsPayload, createRobotWs } from '../../lib/ws';
import { http } from '../../lib/http';

const SIDEBAR_COLLAPSED_KEY = 'omnikit:sidebar-collapsed';

const nav = [
  { to: '/dashboard', label: '대시보드', code: 'WS-002', icon: Gauge },
  { to: '/robots/control', label: '실시간 제어', code: 'WS-003', icon: Sliders },
  { to: '/robots', label: '로봇 관리', code: 'WS-W02', icon: Bot },
  { to: '/recipes/workspace', label: '작업 운영', code: 'WS-W01', icon: LayoutGrid },
  { to: '/waypoints', label: '웨이포인트', code: 'WS-W03', icon: MapPin },
  { to: '/executions', label: '작업 이력', code: 'WS-006', icon: History },
  { to: '/admin/tool-io', label: '그리퍼', code: 'WS-019', icon: Settings2 },
  { to: '/alerts', label: '알림', code: 'WS-007', icon: BellRing },
  { to: '/profile', label: '회원정보', code: 'WS-012', icon: UserRound },
];

const adminNav = [
  { to: '/admin/site', label: '사업장 관리', code: 'WS-016', icon: UsersRound },
  { to: '/admin/client-devices', label: '하드웨어 관리', code: 'WS-013', icon: HardDrive },
  // 관리자 MFA — 모바일 MFA 미구현 상태(2026-05-18) 라 사이드바에서만 일시 숨김.
  // 라우트/페이지/API/엔티티 코드는 모두 유지되며 /admin/mfa 직접 접근은 가능.
  // { to: '/admin/mfa', label: '관리자 MFA', code: 'WS-014', icon: KeyRound },
  { to: '/admin/sessions', label: '세션 관리', code: 'WS-009', icon: ShieldCheck },
];

export function AppShell() {
  const { accessToken, user, logout } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  // 긴 경로 우선 매칭 — 상세 하위 경로가 상위 메뉴보다 먼저 잡혀야 한다.
  const sortedNav = [...nav, ...adminNav].sort((a, b) => b.to.length - a.to.length);
  const title = sortedNav.find((item) => location.pathname === item.to || location.pathname.startsWith(`${item.to}/`)) ?? nav[0];
  const [collapsed, setCollapsed] = useState(() => {
    if (typeof window === 'undefined') return false;
    return window.localStorage.getItem(SIDEBAR_COLLAPSED_KEY) === '1';
  });
  const [globalAlerts, setGlobalAlerts] = useState<Alert[]>([]);
  const [selectedGlobalAlert, setSelectedGlobalAlert] = useState<Alert | null>(null);
  const [ackPending, setAckPending] = useState(false);

  useEffect(() => {
    if (typeof window === 'undefined') return;
    window.localStorage.setItem(SIDEBAR_COLLAPSED_KEY, collapsed ? '1' : '0');
  }, [collapsed]);

  // 단일 세션 takeover 감지. /auth/me 응답이 AUTH_031 이면 http.ts 인터셉터가
  // 자동으로 /login?takeover=1 로 보낸다.
  //   - 마운트 직후 1회: 다른 기기에서 takeover 된 직후 dashboard 진입 시 즉시 감지
  //   - 30s interval: 유휴 탭 안전망
  //   - visibilitychange: 탭 복귀 즉시 검사
  useEffect(() => {
    if (!accessToken || !user) return undefined;
    const probe = () => { void http.get('/auth/me').catch(() => undefined); };
    probe();
    const interval = window.setInterval(probe, 30_000);
    const onVisible = () => { if (document.visibilityState === 'visible') probe(); };
    document.addEventListener('visibilitychange', onVisible);
    return () => {
      window.clearInterval(interval);
      document.removeEventListener('visibilitychange', onVisible);
    };
  }, [accessToken, user?.userId]);

  useEffect(() => {
    if (!accessToken || !user) {
      setGlobalAlerts([]);
      return undefined;
    }
    let cancelled = false;
    getAlerts({ limit: 5 })
      .then((items) => {
        if (cancelled) return;
        setGlobalAlerts(items.filter((alert) => !alert.isRead).slice(0, 3));
      })
      .catch(() => undefined);
    const ws = createRobotWs('/ws/alerts', accessToken, (eventType, data) => {
      if (eventType !== 'alert.created') return;
      const next = alertFromWsPayload(data);
      if (!next) return;
      setGlobalAlerts((items) => [next, ...items.filter((item) => item.alertId !== next.alertId)].slice(0, 3));
    });
    return () => {
      cancelled = true;
      ws.close();
    };
  }, [accessToken, user?.userId]);

  async function confirmGlobalAlert() {
    if (!selectedGlobalAlert) return;
    const targetId = selectedGlobalAlert.alertId;
    const shouldOpenPendingDevices = selectedGlobalAlert.alertType === 'DEVICE_REGISTRATION';
    const employeeNumber = extractEmployeeNumberFromAlert(selectedGlobalAlert.content);
    setAckPending(true);
    try {
      await acknowledgeAlert(targetId);
    } catch {
      // 서버 ack 실패 시에도 현재 화면에서는 닫는다. 이후 목록 조회/WS 이벤트와 자연 수렴.
    } finally {
      setGlobalAlerts((items) => items.filter((item) => item.alertId !== targetId));
      setSelectedGlobalAlert(null);
      setAckPending(false);
      if (shouldOpenPendingDevices) {
        const query = employeeNumber ? `?employee=${encodeURIComponent(employeeNumber)}` : '';
        navigate(`/admin/client-devices${query}`);
      }
    }
  }

  // AlertService 가 "이름(사원번호)님이..." 패턴으로 본문을 만든다. 사원번호 추출해 device 필터 prefill 에 사용.
  function extractEmployeeNumberFromAlert(content?: string): string | null {
    if (!content) return null;
    const match = /\(([^)]+)\)님이/.exec(content);
    return match ? match[1] : null;
  }

  return (
    <main className={`app-shell${collapsed ? ' is-collapsed' : ''}`}>
      <aside className={`sidebar${collapsed ? ' is-collapsed' : ''}`}>
        <div className="brand">
          <div className="brand-mark">OK</div>
          <div className="brand-text">
            <strong>Omni-Kit</strong>
          </div>
          <button
            className="sidebar-toggle"
            type="button"
            aria-label={collapsed ? '사이드바 펼치기' : '사이드바 접기'}
            aria-pressed={collapsed}
            title={collapsed ? '사이드바 펼치기' : '사이드바 접기'}
            onClick={() => setCollapsed((value) => !value)}
          >
            {collapsed ? <ChevronRight size={18} aria-hidden="true" /> : <ChevronLeft size={18} aria-hidden="true" />}
          </button>
        </div>
        <section className="account-card">
          <strong>{userDisplay(user)}</strong>
          <small>{user?.siteName ?? '사이트 미지정'} · {user?.authority ?? '-'}</small>
        </section>
        <nav className="nav-list" aria-label="주요 메뉴">
          {nav.map((item) => <NavEntry item={item} key={item.to} collapsed={collapsed} />)}
          {isAdmin(user) && <div className="nav-divider">관리자</div>}
          {isAdmin(user) && adminNav.map((item) => <NavEntry item={item} key={item.to} collapsed={collapsed} />)}
        </nav>
        <button
          className="ghost-btn sidebar-logout"
          type="button"
          aria-label="로그아웃"
          title="로그아웃"
          onClick={() => {
            void logout().finally(() => navigate('/login', { replace: true }));
          }}
        >
          <LogOut size={16} aria-hidden="true" />
          <span>로그아웃</span>
        </button>
      </aside>
      <section className="main">
        <header className="topbar">
          <div>
            <p className="eyebrow">{title.code}</p>
            <h1>{title.label}</h1>
          </div>
          <span className="status-pill success">{user?.authority ?? 'guest'}</span>
        </header>
        <div className="content">
          <Outlet />
        </div>
      </section>
      {/* 중요 알림은 화면 정중앙 모달로 — 토스트보다 강한 인지 필요.
          현재 분기: ROBOT(로봇 이상) + DEVICE_REGISTRATION(기기 등록 요청). 그 외는 우하단 스택.
          같은 alertId 는 어느 쪽에서 dismiss 해도 양쪽에서 사라진다. */}
      <PriorityAlertModal
        alerts={globalAlerts.filter((alert) =>
          alert.alertType === 'ROBOT' || alert.alertType === 'DEVICE_REGISTRATION')}
        onConfirm={(alert) => {
          setGlobalAlerts((items) => items.filter((item) => item.alertId !== alert.alertId));
          // 서버 ack 실패해도 UI는 이미 닫힘 — 다음 폴링/WS 이벤트로 자연 수렴.
          acknowledgeAlert(alert.alertId).catch(() => undefined);
          if (alert.alertType === 'DEVICE_REGISTRATION') {
            const empNumber = extractEmployeeNumberFromAlert(alert.content);
            const query = empNumber ? `?employee=${encodeURIComponent(empNumber)}` : '';
            navigate(`/admin/client-devices${query}`);
          }
        }}
      />
      <GlobalAlertStack
        alerts={globalAlerts.filter((alert) =>
          alert.alertType !== 'ROBOT' && alert.alertType !== 'DEVICE_REGISTRATION')}
        onDismiss={(alertId) => setGlobalAlerts((items) => items.filter((item) => item.alertId !== alertId))}
        onOpen={(alert) => setSelectedGlobalAlert(alert)}
      />
      <GlobalAlertConfirmDialog
        alert={selectedGlobalAlert}
        pending={ackPending}
        onClose={() => setSelectedGlobalAlert(null)}
        onConfirm={() => { void confirmGlobalAlert(); }}
      />
    </main>
  );
}

function NavEntry({ item, collapsed }: { item: (typeof nav)[number]; collapsed: boolean }) {
  const Icon = item.icon;
  const exactActive = item.to === '/robots';
  return (
    <NavLink className="nav-item" to={item.to} end={exactActive} aria-label={collapsed ? item.label : undefined} title={collapsed ? item.label : undefined}>
      <Icon size={16} aria-hidden="true" />
      <span>{item.label}</span>
    </NavLink>
  );
}

function GlobalAlertStack({
  alerts,
  onDismiss,
  onOpen,
}: {
  alerts: Alert[];
  onDismiss: (alertId: string) => void;
  onOpen: (alert: Alert) => void;
}) {
  if (!alerts.length) return null;
  return (
    <div className="alert-popup-stack" id="globalAlertPopupStack" aria-live="polite">
      {alerts.map((alert) => (
        <article
          className={`alert-popup ${alert.severity}`}
          key={alert.alertId}
          role="button"
          tabIndex={0}
          aria-label={`${alert.title} 알림 확인`}
          onClick={() => onOpen(alert)}
          onKeyDown={(event) => {
            if (event.key === 'Enter' || event.key === ' ') {
              event.preventDefault();
              onOpen(alert);
            }
          }}
        >
          <div className="alert-popup-head">
            <strong>{alert.title}</strong>
            <button
              className="alert-popup-close"
              type="button"
              aria-label="알림 닫기"
              onClick={(event) => {
                event.stopPropagation();
                onDismiss(alert.alertId);
              }}
            >
              ×
            </button>
          </div>
          <small>{alert.content}</small>
        </article>
      ))}
    </div>
  );
}

function GlobalAlertConfirmDialog({
  alert,
  pending,
  onClose,
  onConfirm,
}: {
  alert: Alert | null;
  pending: boolean;
  onClose: () => void;
  onConfirm: () => void;
}) {
  if (!alert) return null;
  return (
    <div className="dialog-backdrop" onClick={pending ? undefined : onClose}>
      <article className="dialog alert-detail-dialog" role="dialog" aria-modal="true" onClick={(event) => event.stopPropagation()}>
        <div className="panel-head">
          <div>
            <span className="eyebrow">{alert.alertType} · {alert.severity}</span>
            <h3>{alert.title}</h3>
          </div>
          <button className="step-command-close" type="button" aria-label="닫기" disabled={pending} onClick={onClose}>×</button>
        </div>
        <p className="dialog-body">{alert.content}</p>
        <div className="status-list">
          <div className="status-row"><strong>발신자</strong><small>{alert.senderName ?? alert.senderId}</small></div>
          <div className="status-row"><strong>발송 시각</strong><small>{formatAlertDate(alert.createdAt)}</small></div>
          {typeof alert.recipientCount === 'number' && (
            <div className="status-row"><strong>수신 인원</strong><small>{alert.recipientCount}명</small></div>
          )}
        </div>
        <div className="button-row dialog-actions">
          <button className="ghost-btn small" type="button" disabled={pending} onClick={onClose}>닫기</button>
          <button className="primary-btn small" type="button" disabled={pending} onClick={onConfirm}>
            {pending ? '확인 중' : alert.alertType === 'DEVICE_REGISTRATION' ? '확인 후 승인 화면' : '확인 처리'}
          </button>
        </div>
      </article>
    </div>
  );
}

function formatAlertDate(value?: string) {
  if (!value) return '-';
  return new Intl.DateTimeFormat('ko-KR', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' }).format(new Date(value));
}

/**
 * 우선순위 알림 중앙 모달 — ROBOT / DEVICE_REGISTRATION 통합.
 * 한 번에 1건만, "확인" 처리하면 다음 큐 자동 노출. 닫기 X 없음 — ack 의무.
 * 우하단 토스트보다 강한 인지(중앙 + 큰 카드 + 오버레이)가 필요한 알림용.
 */
function PriorityAlertModal({ alerts, onConfirm }: { alerts: Alert[]; onConfirm: (alert: Alert) => void }) {
  if (!alerts.length) return null;
  const current = alerts[0];
  const remaining = alerts.length - 1;
  const isDeviceRegistration = current.alertType === 'DEVICE_REGISTRATION';
  const eyebrowLabel = isDeviceRegistration ? '기기 등록 요청' : '로봇 알림';
  const confirmLabel = isDeviceRegistration ? '확인 후 승인 화면' : '알림 확인';
  return (
    <div className="robot-alert-modal-overlay" role="presentation">
      <div
        className={`robot-alert-modal-card severity-${current.severity}`}
        role="alertdialog"
        aria-modal="true"
        aria-labelledby="priorityAlertTitle"
        aria-describedby="priorityAlertBody"
      >
        <p className="robot-alert-modal-eyebrow">{eyebrowLabel} · {current.severity}</p>
        <h2 id="priorityAlertTitle" className="robot-alert-modal-title">{current.title}</h2>
        <p id="priorityAlertBody" className="robot-alert-modal-body">{current.content}</p>
        {remaining > 0 && (
          <p className="robot-alert-modal-queue">대기 중인 알림 {remaining}건</p>
        )}
        <div className="robot-alert-modal-actions">
          <button
            type="button"
            className="primary-btn"
            autoFocus
            onClick={() => onConfirm(current)}
          >
            {confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
}
