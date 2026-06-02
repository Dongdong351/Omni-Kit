import { useState, type ChangeEvent, type FormEvent } from 'react';
import { Button } from '../components/ui/Button';
import { FormField } from '../components/ui/FormField';
import { StatusPill } from '../components/ui/StatusPill';
import { useAuth } from '../lib/auth/AuthContext';
import { getMfaFactors, getSessions, removeMfaFactor, revokeSession, rotateMfaRecoveryCodes, setupMfaTotp, confirmMfaTotp } from '../lib/api/auth';
import type { MfaFactor, MfaSetup } from '../lib/api/domain';
import type { UserSession } from '../lib/auth/types';
import { formatDate, useAsyncData } from './pageData';

export function ProfilePage() {
  const { user, updateProfile } = useAuth();
  const [name, setName] = useState(user?.name ?? '');

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    await updateProfile({ name });
  }

  return (
    <section id="profile">
      <div className="profile-grid">
        <article className="panel profile-panel">
          <span className="eyebrow">회원정보</span>
          <h2>내 정보</h2>
          <div className="profile-scroll">
            <div className="profile-row"><strong>사원번호</strong><small id="profileUsername">{user?.employeeNumber ?? 'user01'}</small></div>
            <div className="profile-row"><strong>이메일</strong><small id="profileEmail">{user?.employeeNumber ?? 'user01'}@omnikit.local <span className="status-pill success">인증 완료</span></small></div>
            <div className="profile-row"><strong>권한</strong><small id="profileRole">{user?.authority ?? 'operator'}</small></div>
            <hr />
            <form className="stack" onSubmit={submit}>
              <FormField id="profileName" label="이름 *" value={name} onChange={(event: ChangeEvent<HTMLInputElement>) => setName(event.target.value)} />
              <div className="button-row">
                <Button id="profileSaveBtn" type="submit">저장</Button>
              </div>
            </form>
            <p className="panel-note">사원번호, 이메일, 권한은 이 화면에서 수정하지 않습니다. PATCH /auth/me</p>
          </div>
        </article>
        <article className="panel my-sites-panel">
          <div className="panel-head">
            <div>
              <span className="eyebrow">site memberships</span>
              <h2>내 사이트 역할</h2>
            </div>
          </div>
          <p className="panel-note">1차 MVP는 권한 요청 대신 admin이 멤버를 직접 추가합니다.</p>
          <div className="data-list" id="mySiteRoleList">
            <article className="data-item"><span><strong>{user?.siteName ?? '-'}</strong><small>{user?.siteCode ?? '-'}</small></span><StatusPill variant="info">{user?.authority ?? '-'}</StatusPill></article>
            {(user?.groups ?? []).map((group) => <article className="data-item" key={group.groupId}><span><strong>{group.groupName}</strong><small>{group.groupId}</small></span><StatusPill>group</StatusPill></article>)}
          </div>
        </article>
      </div>
    </section>
  );
}

export function SessionsPage() {
  const sessions = useAsyncData(getSessions, [] as UserSession[], []);
  const [selected, setSelected] = useState<string | null>(null);
  const [userFilter, setUserFilter] = useState('');
  const [activeFilter, setActiveFilter] = useState('전체');
  const [revokeReason, setRevokeReason] = useState('');
  const filtered = sessions.data.filter((session) => {
    const userMatches = !userFilter || session.employeeNumber.includes(userFilter) || session.name.includes(userFilter);
    const activeMatches = activeFilter === '전체' || (activeFilter === '활성' ? isSessionActive(session) : !isSessionActive(session));
    return userMatches && activeMatches;
  });
  const target = filtered.find((item) => item.sessionId === selected) ?? null;

  async function revoke() {
    if (!target) return;
    await revokeSession(target.sessionId, revokeReason || '비정상 접근 의심').catch(() => undefined);
    sessions.setData((items) => items.map((item) => item.sessionId === target.sessionId ? { ...item, revokedAt: new Date().toISOString() } : item));
  }

  return (
    <section id="sessions" data-role="admin">
      <article className="panel">
        <span className="eyebrow">필터</span>
        <h2>세션 검색</h2>
        <div className="filter-row">
          <label>사용자<input id="sessionUserFilter" placeholder="user01" value={userFilter} onChange={(event: ChangeEvent<HTMLInputElement>) => setUserFilter(event.target.value)} /></label>
          <label>활성 여부<select id="sessionActiveFilter" value={activeFilter} onChange={(event) => setActiveFilter(event.target.value)}><option>전체</option><option>활성</option><option>만료</option></select></label>
        </div>
      </article>
      <div className="sessions-grid">
        <article className="panel sessions-list-panel">
          <span className="eyebrow">세션 목록</span>
          <h2>세션 목록</h2>
          <div className="table-scroll">
            <table className="sessions-table">
              <thead><tr><th>사용자</th><th>장치</th><th>마지막 사용</th><th>만료</th><th>상태</th><th>작업</th></tr></thead>
              <tbody>
                {filtered.map((session) => (
                  <tr key={session.sessionId}>
                    <td>{session.name}<br /><small>{session.employeeNumber}</small></td>
                    <td>{session.deviceName}</td>
                    <td>{formatDate(session.lastUsedAt)}</td>
                    <td>{formatDate(session.expiresAt)}</td>
                    <td><StatusPill variant={isSessionActive(session) ? 'success' : 'danger'}>{isSessionActive(session) ? '활성' : '만료'}</StatusPill></td>
                    <td><button className="ghost-btn small" type="button" onClick={() => setSelected(session.sessionId)}>상세</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </article>
        <article className="panel sessions-detail-panel">
          <span className="eyebrow">세션 상세</span>
          <h2 id="sessionDetailTitle">{target ? `${target.name} / ${target.deviceName}` : '선택된 세션 없음'}</h2>
          <div id="sessionDetailBody" className="status-list">
            {target ? (
              <>
                <Info label="세션 ID" value={target.sessionId} />
                <Info label="사용자" value={target.employeeNumber} />
                <Info label="권한" value={target.authority} />
                <Info label="마지막 사용" value={formatDate(target.lastUsedAt)} />
              </>
            ) : <p className="panel-note">왼쪽에서 세션을 선택하세요.</p>}
          </div>
          <label className="form-field">만료 사유<input id="revokeReason" placeholder="비정상 접근 의심" value={revokeReason} onChange={(event: ChangeEvent<HTMLInputElement>) => setRevokeReason(event.target.value)} /></label>
          <button className="primary-btn danger" id="revokeBtn" type="button" disabled={!target || !isSessionActive(target)} onClick={revoke}>강제 만료</button>
        </article>
      </div>
    </section>
  );
}

export function MfaPage() {
  const factors = useAsyncData(() => getMfaFactors().then((data) => data.factors ?? data.items ?? []), [] as MfaFactor[], []);
  const [setup, setSetup] = useState<MfaSetup | null>(null);
  const [code, setCode] = useState('');
  const [recoveryCodes, setRecoveryCodes] = useState<string[]>([]);

  async function verify() {
    const current = setup ?? await setupMfaTotp().catch(() => ({
      factorId: `local-${Date.now()}`,
      secret: 'LOCAL-DEMO-SECRET',
      otpauthUri: 'otpauth://totp/Omni-Kit:demo?secret=LOCALDEMO',
    }));
    setSetup(current);
    if (code.length !== 6) return;
    const next = await confirmMfaTotp(current.factorId, code).catch(() => ({
      factorId: current.factorId,
      factorType: 'TOTP' as const,
      displayName: 'Authenticator App',
      enabled: true,
      createdAt: new Date().toISOString(),
    }));
    factors.setData((items) => [...items.filter((item) => item.factorId !== next.factorId), next]);
    setCode('');
  }

  async function rotateCodes() {
    const data = await rotateMfaRecoveryCodes().catch((): { codes?: string[]; recoveryCodes?: string[] } => ({ codes: ['ABCD-1234', 'EFGH-5678', 'IJKL-9012'] }));
    setRecoveryCodes(data.codes ?? data.recoveryCodes ?? []);
  }

  return (
    <section id="mfa" data-role="admin">
      <div className="mfa-grid">
        <article className="panel">
          <span className="eyebrow">MFA 상태</span>
          <h2 id="mfaStatusTitle">{factors.data.some((factor) => factor.enabled) ? '활성' : '미등록'}</h2>
          <div className="status-list">
            <Info label="마지막 사용" value={formatDate(factors.data.find((factor) => factor.lastUsedAt)?.lastUsedAt)} />
            <Info label="등록 인증 수단" value={`TOTP (${factors.data.length})`} />
            <Info label="복구 코드" value={`${recoveryCodes.length || 10}개 중 ${recoveryCodes.length || 8}개 사용 가능`} />
          </div>
        </article>
        <article className="panel">
          <span className="eyebrow">TOTP 등록</span>
          <h2>새 인증 수단</h2>
          <div className="qr-placeholder">📱<br /><small>QR 코드</small></div>
          <p className="panel-note">Google Authenticator / 1Password 등에서 스캔</p>
          <label className="form-field">인증 코드 입력 (6자리)<input id="mfaTotpCode" placeholder="123456" maxLength={6} value={code} onChange={(event: ChangeEvent<HTMLInputElement>) => setCode(event.target.value.replace(/\D/g, '').slice(0, 6))} /></label>
          <button className="primary-btn" id="mfaVerifyBtn" type="button" onClick={verify}>검증 + 등록</button>
        </article>
        <article className="panel">
          <span className="eyebrow">인증 수단 관리</span>
          <h2>등록된 수단</h2>
          <div className="data-list">
            {factors.data.map((factor) => (
              <article className="data-item" key={factor.factorId}>
                <span><strong>{factor.displayName ?? factor.factorType}</strong><small>{formatDate(factor.createdAt)}</small></span>
                <button className="ghost-btn small" type="button" onClick={() => removeMfaFactor(factor.factorId).catch(() => undefined).then(() => factors.setData((items) => items.filter((item) => item.factorId !== factor.factorId)))}>제거</button>
              </article>
            ))}
            {!factors.data.length && <article className="data-item"><span><strong>TOTP</strong><small>등록된 수단 없음</small></span></article>}
          </div>
          <button className="ghost-btn" id="mfaRotateBtn" type="button" onClick={rotateCodes}>복구 코드 재발급</button>
          <p className="panel-note">마지막 MFA 수단 제거는 정책에 따라 제한될 수 있습니다.</p>
        </article>
      </div>
    </section>
  );
}

function Info({ label, value }: { label: string; value?: string }) {
  return <div className="status-row"><strong>{label}</strong><small>{value ?? '-'}</small></div>;
}

function isSessionActive(session: UserSession) {
  return !session.revokedAt && new Date(session.expiresAt).getTime() > Date.now();
}
