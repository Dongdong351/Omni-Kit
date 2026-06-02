import { useEffect, useMemo, useState, type ChangeEvent, type FormEvent } from 'react';
import { StatusPill } from '../components/ui/StatusPill';
import { useAuth } from '../lib/auth/AuthContext';
import { canManage, type Alert, type AlertSeverity } from '../lib/auth/types';
import { acknowledgeAlert, getAlerts, sendAnnouncement } from '../lib/api/alert';
import { getSiteGroups, getSiteMembers } from '../lib/api/site';
import { alertFromWsPayload, createRobotWs } from '../lib/ws';
import { formatDate, idempotencyKey, shouldUseLocalSeedData, useAsyncData } from './pageData';
import type { AnnouncementPayload, SiteGroup, SiteMember } from '../lib/api/domain';

type AckFilter = '전체' | '미확인만' | '확인 완료';
type SeverityFilter = AlertSeverity | '전체';
type TargetMode = 'ALL' | 'GROUPS' | 'USERS';
type DialogState = { kind: 'NEW' } | { kind: 'RELAY'; source: Alert } | null;

export function AlertsPage() {
  const { accessToken, user } = useAuth();
  const alerts = useAsyncData(() => getAlerts({ limit: 50 }), [] as Alert[], []);
  const [selectedId, setSelectedId] = useState('');
  const [severityFilter, setSeverityFilter] = useState<SeverityFilter>('전체');
  const [typeFilter, setTypeFilter] = useState('전체');
  const [ackFilter, setAckFilter] = useState<AckFilter>('전체');
  const [dialog, setDialog] = useState<DialogState>(null);
  const filtered = alerts.data.filter((alert) => {
    const severityMatches = severityFilter === '전체' || alert.severity === severityFilter;
    const typeMatches = typeFilter === '전체' || alert.alertType === typeFilter;
    const ackMatches = ackFilter === '전체' || (ackFilter === '미확인만' ? !alert.isRead : alert.isRead);
    return severityMatches && typeMatches && ackMatches;
  });
  const selected = filtered.find((alert) => alert.alertId === selectedId) ?? filtered[0];

  useEffect(() => {
    if (!accessToken || !user?.siteId || shouldUseLocalSeedData()) return undefined;
    const ws = createRobotWs('/ws/alerts', accessToken, (eventType, data) => {
      if (eventType !== 'alert.created') return;
      const next = alertFromWsPayload(data);
      if (!next) return;
      alerts.setData((items) => [next, ...items.filter((item) => item.alertId !== next.alertId)]);
      setSelectedId(next.alertId);
    });
    return () => {
      ws.close();
    };
  }, [accessToken, user?.siteId]);

  async function ack(alert: Alert) {
    const next = await acknowledgeAlert(alert.alertId).catch(() => ({ ...alert, isRead: true, readAt: new Date().toISOString() }));
    alerts.setData((items) => items.map((item) => item.alertId === alert.alertId ? next : item));
  }

  return (
    <section id="alerts">
      <div className="alerts-grid">
        <article className="panel alerts-list-panel">
          <div className="panel-head">
            <div>
              <span className="eyebrow">알림 리스트</span>
              <h2 id="alertCount">알림 {filtered.length}건</h2>
            </div>
            {canManage(user) && (
              <button
                className="primary-btn small"
                type="button"
                title="근거 없이 임의 공지 발송"
                onClick={() => setDialog({ kind: 'NEW' })}
              >
                + 공지 발송
              </button>
            )}
          </div>
          <div className="filter-row alerts-filter-row">
            <label>심각도
              <select id="alertSeverity" value={severityFilter} onChange={(event) => setSeverityFilter(event.target.value as SeverityFilter)}>
                <option>전체</option><option>CRITICAL</option><option>ERROR</option><option>WARN</option><option>INFO</option>
              </select>
            </label>
            <label>유형
              <select id="alertType" value={typeFilter} onChange={(event) => setTypeFilter(event.target.value)}>
                <option>전체</option><option>ERROR</option><option>WARNING</option><option>MAINTENANCE</option><option>ANNOUNCEMENT</option><option>ROBOT</option>
              </select>
            </label>
            <label>확인 여부
              <select id="alertAck" value={ackFilter} onChange={(event) => setAckFilter(event.target.value as AckFilter)}>
                <option>전체</option><option>미확인만</option><option>확인 완료</option>
              </select>
            </label>
          </div>
          <div className="alert-list" id="alertList">
            {filtered.map((alert) => (
              <button className={`alert-item ${alert.alertId === selected?.alertId ? 'is-active' : ''}`} key={alert.alertId} type="button" onClick={() => setSelectedId(alert.alertId)}>
                <span><strong>{alert.title}</strong><small>{alert.alertType} · {alert.severity} · {formatDate(alert.createdAt)}</small></span>
                <StatusPill variant={alert.isRead ? 'success' : severityVariant(alert.severity)}>{alert.isRead ? '확인 완료' : alert.severity}</StatusPill>
              </button>
            ))}
          </div>
        </article>
        <article className="panel alerts-detail-panel">
          <span className="eyebrow">알림 상세</span>
          <h2 id="alertDetailTitle">{selected?.title ?? '선택된 알림 없음'}</h2>
          <div id="alertDetailBody">
            {selected ? (
              <div className="status-list">
                <Info label="내용" value={selected.content} />
                <div className="status-row">
                  <strong>심각도</strong>
                  <small><StatusPill variant={severityVariant(selected.severity)}>{selected.severity}</StatusPill></small>
                </div>
                <Info label="유형" value={selected.alertType} />
                <Info label="발신" value={selected.senderName ?? selected.senderId} />
                <Info label="생성" value={formatDate(selected.createdAt)} />
              </div>
            ) : <p className="panel-note">왼쪽에서 알림을 선택하세요.</p>}
          </div>
          {selected && selected.isRead && canManage(user) ? (
            <button
              className="primary-btn"
              id="ackBtn"
              type="button"
              title="이 알림을 근거로 새 공지 발송"
              onClick={() => setDialog({ kind: 'RELAY', source: selected })}
            >
              + 공지 발송 (이 알림 근거)
            </button>
          ) : (
            <button
              className="primary-btn"
              id="ackBtn"
              type="button"
              disabled={!selected || selected.isRead}
              onClick={() => selected && ack(selected)}
            >
              확인 처리
            </button>
          )}
        </article>
      </div>
      {dialog && (
        <AnnouncementDialog
          key={dialog.kind === 'RELAY' ? `relay-${dialog.source.alertId}` : 'new'}
          siteId={user?.siteId ?? '1'}
          authority={user?.authority ?? 'admin'}
          myGroupIds={(user?.groups ?? []).map((group) => group.groupId)}
          sourceAlert={dialog.kind === 'RELAY' ? dialog.source : undefined}
          onClose={() => setDialog(null)}
          onSent={(alert) => {
            alerts.setData((items) => [alert, ...items]);
            setSelectedId(alert.alertId);
            setDialog(null);
          }}
        />
      )}
    </section>
  );
}

function AnnouncementDialog({
  siteId,
  authority,
  myGroupIds,
  sourceAlert,
  onClose,
  onSent,
}: {
  siteId: string;
  authority: 'admin' | 'manager' | 'operator';
  myGroupIds: string[];
  sourceAlert?: Alert;
  onClose: () => void;
  onSent: (alert: Alert) => void;
}) {
  const isAdmin = authority === 'admin';
  const groups = useAsyncData(() => getSiteGroups(siteId), [] as SiteGroup[], [siteId]);
  const members = useAsyncData(() => getSiteMembers(siteId), [] as SiteMember[], [siteId]);
  const [title, setTitle] = useState(sourceAlert ? `[관련 공지] ${sourceAlert.title}` : '');
  const [content, setContent] = useState(sourceAlert
    ? `[근거 알림 — ${formatDate(sourceAlert.createdAt)} · ${sourceAlert.alertType} · ${sourceAlert.severity}]\n${sourceAlert.title}\n${sourceAlert.content}\n\n— 안내 사항:\n`
    : '');
  const [severity, setSeverity] = useState<AlertSeverity>(sourceAlert?.severity ?? 'INFO');
  const [mode, setMode] = useState<TargetMode>(isAdmin ? 'ALL' : 'GROUPS');
  const [selectedGroupIds, setSelectedGroupIds] = useState<string[]>([]);
  const [selectedUserIds, setSelectedUserIds] = useState<string[]>([]);
  const [memberQuery, setMemberQuery] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');

  const visibleGroups = useMemo(() => (
    isAdmin ? groups.data : groups.data.filter((group) => myGroupIds.includes(group.groupId))
  ), [groups.data, isAdmin, myGroupIds]);

  const visibleMembers = useMemo(() => {
    const myGroupSet = new Set(myGroupIds);
    const base = members.data.filter((member) => member.status === 'ACTIVE' && member.authority !== 'admin');
    const scoped = isAdmin
      ? base
      : base.filter((member) => member.authority === 'operator' && member.groupId && myGroupSet.has(member.groupId));
    const query = memberQuery.trim().toLowerCase();
    if (!query) return scoped;
    return scoped.filter((member) => (
      member.name.toLowerCase().includes(query)
      || member.employeeNumber.toLowerCase().includes(query)
      || (member.groupName ?? '').toLowerCase().includes(query)
    ));
  }, [members.data, isAdmin, myGroupIds, memberQuery]);

  const targetSummary = useMemo(() => {
    if (mode === 'ALL') return isAdmin ? '사이트 전체 active 사용자' : '내 그룹들의 operator 전원';
    if (mode === 'GROUPS') return `선택 그룹 ${selectedGroupIds.length}개`;
    return `선택 인원 ${selectedUserIds.length}명`;
  }, [mode, isAdmin, selectedGroupIds.length, selectedUserIds.length]);

  const submittable = title.trim().length > 0 && content.trim().length > 0 && (
    mode === 'ALL'
    || (mode === 'GROUPS' && selectedGroupIds.length > 0)
    || (mode === 'USERS' && selectedUserIds.length > 0)
  ) && !submitting;

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!submittable) return;
    setSubmitting(true);
    setError('');
    const payload: AnnouncementPayload = {
      title: title.trim(),
      content: content.trim(),
      severity,
      ...(mode === 'GROUPS' ? { targetGroupIds: selectedGroupIds } : {}),
      ...(mode === 'USERS' ? { targetUserIds: selectedUserIds } : {}),
    };
    try {
      const next = await sendAnnouncement(siteId, payload, idempotencyKey());
      onSent(next);
    } catch (err) {
      const fallback: Alert = {
        alertId: idempotencyKey(),
        senderId: 'me',
        senderName: '관리자',
        alertType: 'ANNOUNCEMENT',
        severity,
        title: payload.title,
        content: payload.content,
        isRead: true,
        recipientCount: mode === 'ALL'
          ? (isAdmin ? members.data.length : visibleMembers.length)
          : mode === 'GROUPS'
            ? selectedGroupIds.length
            : selectedUserIds.length,
        createdAt: new Date().toISOString(),
      };
      if (shouldUseLocalSeedData()) {
        onSent(fallback);
      } else {
        setError(err instanceof Error ? err.message : '공지 발송에 실패했습니다.');
        setSubmitting(false);
      }
    }
  }

  function toggleId(list: string[], setList: (next: string[]) => void, id: string) {
    setList(list.includes(id) ? list.filter((item) => item !== id) : [...list, id]);
  }

  return (
    <div className="dialog-backdrop" onClick={onClose}>
      <article className="dialog announcement-dialog" role="dialog" aria-modal="true" onClick={(event) => event.stopPropagation()}>
        <div className="panel-head">
          <div>
            <span className="eyebrow">ALERT-003{sourceAlert ? ' · 근거 기반' : ' · 임의 공지'}</span>
            <h3>{sourceAlert ? '근거 알림 기반 공지 발송' : '공지 발송'}</h3>
          </div>
          <button className="step-command-close" type="button" aria-label="닫기" onClick={onClose}>×</button>
        </div>
        {sourceAlert && (
          <aside className="announcement-source">
            <span className="eyebrow">근거 알림</span>
            <strong>{sourceAlert.title}</strong>
            <small>{sourceAlert.alertType} · {sourceAlert.severity} · {sourceAlert.senderName ?? sourceAlert.senderId} · {formatDate(sourceAlert.createdAt)}</small>
            <p>{sourceAlert.content}</p>
          </aside>
        )}
        <form className="stack announcement-form" onSubmit={submit}>
          <label className="form-field">제목
            <input value={title} onChange={(event: ChangeEvent<HTMLInputElement>) => setTitle(event.target.value)} placeholder="예: 점검 안내" maxLength={200} required />
          </label>
          <label className="form-field">내용
            <textarea value={content} onChange={(event: ChangeEvent<HTMLTextAreaElement>) => setContent(event.target.value)} placeholder="공지 내용" rows={4} maxLength={2000} required />
          </label>
          <label className="form-field">중요도
            <select value={severity} onChange={(event) => setSeverity(event.target.value as AlertSeverity)}>
              <option value="INFO">INFO</option>
              <option value="WARN">WARN</option>
              <option value="ERROR">ERROR</option>
              <option value="CRITICAL">CRITICAL</option>
            </select>
          </label>

          <div className="announcement-target">
            <span className="eyebrow">대상</span>
            <div className="run-mode-toggle" role="tablist" aria-label="공지 대상 유형">
              {isAdmin && (
                <button type="button" role="tab" className={`run-mode-btn ${mode === 'ALL' ? 'active' : ''}`} onClick={() => setMode('ALL')}>전체 사이트</button>
              )}
              {!isAdmin && (
                <button type="button" role="tab" className={`run-mode-btn ${mode === 'ALL' ? 'active' : ''}`} onClick={() => setMode('ALL')}>내 그룹 전체</button>
              )}
              <button type="button" role="tab" className={`run-mode-btn ${mode === 'GROUPS' ? 'active' : ''}`} onClick={() => setMode('GROUPS')}>그룹</button>
              <button type="button" role="tab" className={`run-mode-btn ${mode === 'USERS' ? 'active' : ''}`} onClick={() => setMode('USERS')}>개인</button>
            </div>

            {mode === 'GROUPS' && (
              <div className="announcement-target-list" role="group" aria-label="그룹 선택">
                {visibleGroups.length === 0 && <p className="panel-note">선택 가능한 그룹이 없습니다.</p>}
                {visibleGroups.map((group: SiteGroup) => (
                  <label className="target-row" key={group.groupId}>
                    <input
                      type="checkbox"
                      checked={selectedGroupIds.includes(group.groupId)}
                      onChange={() => toggleId(selectedGroupIds, setSelectedGroupIds, group.groupId)}
                    />
                    <span><strong>{group.name}</strong><small>manager {group.managerCount} · operator {group.operatorCount}</small></span>
                  </label>
                ))}
              </div>
            )}

            {mode === 'USERS' && (
              <div className="announcement-target-list" role="group" aria-label="인원 선택">
                <label className="form-field announcement-search">
                  <input type="search" placeholder="이름·사번·그룹명 검색" value={memberQuery} onChange={(event: ChangeEvent<HTMLInputElement>) => setMemberQuery(event.target.value)} />
                </label>
                {visibleMembers.length === 0 && <p className="panel-note">선택 가능한 인원이 없습니다.</p>}
                {visibleMembers.map((member: SiteMember) => (
                  <label className="target-row" key={member.userId}>
                    <input
                      type="checkbox"
                      checked={selectedUserIds.includes(member.userId)}
                      onChange={() => toggleId(selectedUserIds, setSelectedUserIds, member.userId)}
                    />
                    <span><strong>{member.name}</strong><small>{member.employeeNumber} · {member.authority}{member.groupName ? ` · ${member.groupName}` : ''}</small></span>
                  </label>
                ))}
              </div>
            )}

            <small className="panel-note">발송 대상: {targetSummary}</small>
          </div>

          {error && <p className="error-text">{error}</p>}

          <div className="button-row dialog-actions">
            <button className="ghost-btn small" type="button" onClick={onClose}>취소</button>
            <button className="primary-btn small" type="submit" disabled={!submittable}>{submitting ? '발송 중…' : '발송'}</button>
          </div>
        </form>
      </article>
    </div>
  );
}

function Info({ label, value }: { label: string; value?: string }) {
  return <div className="status-row"><strong>{label}</strong><small>{value ?? '-'}</small></div>;
}

function severityVariant(severity: AlertSeverity): 'success' | 'danger' | 'warn' | 'info' {
  if (severity === 'CRITICAL' || severity === 'ERROR') return 'danger';
  if (severity === 'WARN') return 'warn';
  return 'info';
}
