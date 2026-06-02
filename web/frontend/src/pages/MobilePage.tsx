import { useState } from 'react';
import { useNavigate } from 'react-router';
import { Bell, CheckCircle2, LogOut, Play, Radio, ShieldAlert } from 'lucide-react';
import { Button } from '../components/ui/Button';
import { StatusPill } from '../components/ui/StatusPill';
import { ActionDialog } from '../components/ui/ActionDialog';
import { useAuth } from '../lib/auth/AuthContext';
import { acknowledgeAlert } from '../lib/api/alert';
import { stopRobot } from '../lib/api/robot';
import { formatDate, idempotencyKey } from './pageData';
import type { Alert as AlertItem } from '../lib/auth/types';
import type { JobRecipe, RobotSummary } from '../lib/api/domain';

export function MobilePage() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const [alerts, setAlerts] = useState<AlertItem[]>([]);
  const [robots] = useState<RobotSummary[]>([]);
  const [jobs] = useState<JobRecipe[]>([]);
  const [stopOpen, setStopOpen] = useState(false);
  const targetRobot = robots[0];

  async function confirmStop(reason?: string) {
    await stopRobot(targetRobot.robotId, reason || 'Mobile emergency stop', idempotencyKey()).catch(() => undefined);
    setStopOpen(false);
  }

  return (
    <>
      <header className="mobile-header">
        <div>
          <p className="eyebrow">MOBILE</p>
          <h1>Omni-Kit</h1>
          <span className="auth-sub">{user?.siteName ?? '서울 본사 1공장'} · {user?.name ?? '현장 작업자'}</span>
        </div>
        <Button
          variant="ghost"
          className="mobile-logout-btn"
          aria-label="로그아웃"
          title="로그아웃"
          onClick={() => {
            void logout().finally(() => navigate('/login', { replace: true }));
          }}
        >
          <LogOut size={15} aria-hidden="true" />
          로그아웃
        </Button>
      </header>
      <section className="mobile-grid">
        <article className="mobile-card">
          <div className="panel-header"><div><p className="eyebrow">로봇 선택</p><h2>대상 로봇 정지</h2></div><Radio size={18} /></div>
          <div className="list">
            {robots.map((robot) => <article className="list-item" key={robot.robotId}><div><strong>{robot.name}</strong><br /><small>{robot.modelName} · {robot.operationStatus}</small></div><StatusPill>{robot.connectionMode}</StatusPill></article>)}
          </div>
          <Button variant="danger" className="full" onClick={() => setStopOpen(true)}><ShieldAlert size={16} />선택한 로봇에 정지 명령 발행</Button>
        </article>
        <article className="mobile-card">
          <div className="panel-header"><div><p className="eyebrow">작업</p><h2>작업 선택 및 시작</h2></div><Play size={18} /></div>
          <div className="list">{jobs.map((job) => <article className="list-item" key={job.recipeId}><div><strong>{job.name}</strong><br /><small>{job.description}</small></div><Button variant="ghost"><Play size={14} />선택 작업 시작</Button></article>)}</div>
          <small className="panel-note">최근 작업 시작: 발행 이력 없음</small>
        </article>
        <article className="mobile-card">
          <div className="panel-header"><div><p className="eyebrow">알림</p><h2>알림 확인</h2></div><Bell size={18} /></div>
          <div className="list">{alerts.map((alert) => <article className="list-item" key={alert.alertId}><div><strong>{alert.title}</strong><br /><small>{formatDate(alert.createdAt)}</small></div>{alert.isRead ? <StatusPill variant="success">확인</StatusPill> : <Button variant="ghost" onClick={() => acknowledgeAlert(alert.alertId).catch(() => alert).then(() => setAlerts(alerts.map((item) => item.alertId === alert.alertId ? { ...item, isRead: true, readAt: new Date().toISOString() } : item)))}><CheckCircle2 size={14} />확인</Button>}</article>)}</div>
        </article>
      </section>
      <ActionDialog open={stopOpen} title="STOP_ROBOT" description="선택한 로봇에 정지 명령을 발행합니다." confirmText="STOP_ROBOT" confirmLabel="정지" reasonLabel="사유" danger onCancel={() => setStopOpen(false)} onConfirm={(values) => confirmStop(values.reason)} />
    </>
  );
}
