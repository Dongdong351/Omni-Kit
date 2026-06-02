import { useEffect, useRef, useState, type ChangeEvent, type FormEvent } from 'react';
import { useLocation, useNavigate } from 'react-router';
import { useAuth } from '../lib/auth/AuthContext';
import { isDeviceUsable, type AuthState, type MfaChallenge } from '../lib/auth/types';
import { requestDeviceReapproval } from '../lib/api/clientDevice';
import { isLinuxDesktopClient } from '../lib/auth/tokenStore';
import { formatDate } from './pageData';

export function LoginPage() {
  const navigate = useNavigate();
  const location = useLocation();
  const { login, verifyLoginMfa, completeWebAuthn } = useAuth();
  const [form, setForm] = useState({ siteCode: '', employeeNumber: '', password: '' });
  const [challenge, setChallenge] = useState<MfaChallenge | null>(null);
  const [code, setCode] = useState('');
  const [passwordState, setPasswordState] = useState<AuthState | null>(null);
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  // 단일 세션 takeover 안내 — http interceptor 가 ?takeover=1 로 리다이렉트.
  useEffect(() => {
    const params = new URLSearchParams(location.search);
    if (params.get('takeover') === '1') {
      setError('다른 기기에서 로그인되어 이 세션이 종료되었습니다. 다시 로그인해 주세요.');
      try { sessionStorage.removeItem('omni-kit.takeover'); } catch { /* ignore */ }
    }
  }, [location.search]);

  async function handlePassword(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const payload = {
      siteCode: form.siteCode.trim(),
      employeeNumber: form.employeeNumber.trim(),
      password: form.password,
    };
    if (!challenge && (!payload.siteCode || !payload.employeeNumber || !payload.password)) {
      setError('사이트 코드, 사원번호, 비밀번호를 모두 입력하세요.');
      return;
    }
    setSubmitting(true);
    setError('');
    try {
      const next = challenge
        ? await verifyLoginMfa(challenge.challengeId, code)
        : await login(payload);
      if ('mfaRequired' in next) {
        setChallenge(next);
        setForm((current) => ({ ...current, password: '' }));
        return;
      }
      setPasswordState(next);
      // 로컬 개발 시 WebAuthn 장치 등록 절차를 건너뛰기 위해 VITE_SKIP_DEVICE_CHECK=true 옵션 제공.
      const skipDeviceCheck = import.meta.env.VITE_SKIP_DEVICE_CHECK === 'true';
      // ⚠ 시현용 우회 — Linux 데스크톱은 OS platform authenticator 부재로 WebAuthn 동작 X.
      // 실 서비스에서는 우분투 사용자도 USB 보안키 필수. 시현 종료 후 제거 권장.
      const linuxDemo = isLinuxDesktopClient();
      // 정책 2026-05-20 — 모든 role(admin/manager/operator) device 게이트 + WebAuthn 통과 필요.
      if (!skipDeviceCheck && !linuxDemo && !isDeviceUsable(next.device)) {
        navigate('/pending-approval', { replace: true });
        return;
      }
      finish(next);
    } catch (err) {
      setError(err instanceof Error ? err.message : '로그인에 실패했습니다.');
    } finally {
      setSubmitting(false);
    }
  }

  async function handleWebAuthn() {
    setSubmitting(true);
    setError('');
    try {
      finish(await completeWebAuthn());
    } catch (err) {
      setError(err instanceof Error ? err.message : 'WebAuthn 인증에 실패했습니다.');
    } finally {
      setSubmitting(false);
    }
  }

  function finish(next: AuthState) {
    const from = (location.state as { from?: string } | null)?.from;
    navigate(from ?? (next.user?.authority === 'operator' ? '/mobile' : '/dashboard'), { replace: true });
  }

  return (
    <section className="auth-card view-auth active" data-auth="login">
      <div className="brand-mark">PX</div>
      <h1>Omni-Kit</h1>
      <p className="auth-sub">로컬 STT 기반 협동로봇 제어 플랫폼</p>
      <h2>로그인</h2>
      <form className="stack" onSubmit={handlePassword}>
        {challenge ? (
          <label className="form-field">MFA 코드<input id="loginMfaCode" placeholder="123456" inputMode="numeric" value={code} onChange={(event: ChangeEvent<HTMLInputElement>) => setCode(event.target.value.replace(/\D/g, '').slice(0, 6))} /></label>
        ) : (
          <>
            <label className="form-field">사이트 코드<input id="loginSiteCode" name="siteCode" placeholder="SITE-SIM" autoComplete="organization" value={form.siteCode} onChange={(event: ChangeEvent<HTMLInputElement>) => setForm({ ...form, siteCode: event.target.value })} required /></label>
            <label className="form-field">사원번호<input id="loginEmployeeNumber" name="employeeNumber" placeholder="A-1001" autoComplete="username" value={form.employeeNumber} onChange={(event: ChangeEvent<HTMLInputElement>) => setForm({ ...form, employeeNumber: event.target.value })} required /></label>
            <label className="form-field">비밀번호<input id="loginPassword" name="password" type="password" placeholder="••••••••" autoComplete="current-password" value={form.password} onChange={(event: ChangeEvent<HTMLInputElement>) => setForm({ ...form, password: event.target.value })} required /></label>
          </>
        )}
        <div className="auth-error" id="loginError" hidden={!error}>{error}</div>
        <button className="primary-btn" id="loginBtn" type="submit" disabled={submitting}>{challenge ? 'MFA 확인' : '로그인'}</button>
      </form>
      {passwordState?.user && <button className="ghost-btn" type="button" disabled={submitting} onClick={handleWebAuthn}>WebAuthn 장치 인증</button>}
      <div className="auth-links">
        <button className="link" data-go-auth="pw-reset" type="button" onClick={() => navigate('/auth/password/reset')}>비밀번호 찾기</button>
      </div>
      <p className="auth-help">PC · 태블릿은 admin / manager 전용. 작업자(operator)는 모바일 앱에서만 접속 가능합니다.</p>
    </section>
  );
}

export function PendingApprovalPage() {
  const { user, device, registerCurrentDevice, refreshMe, completeWebAuthn, logout } = useAuth();
  const navigate = useNavigate();
  const [error, setError] = useState('');
  const [bootstrapping, setBootstrapping] = useState(false);
  const [autoCompleteFailed, setAutoCompleteFailed] = useState(false);
  const [requestMessage, setRequestMessage] = useState('');
  const [cooldownSeconds, setCooldownSeconds] = useState(0);
  const completingApprovalRef = useRef(false);
  const refreshMeRef = useRef(refreshMe);
  const completeWebAuthnRef = useRef(completeWebAuthn);

  useEffect(() => {
    refreshMeRef.current = refreshMe;
    completeWebAuthnRef.current = completeWebAuthn;
  }, [refreshMe, completeWebAuthn]);

  // AUTH_025(409, credential 중복) 폴백 — 이미 등록된 device 가 있으면 등록이 아니라 WebAuthn 인증을 해야 함.
  // 인증이 성공하면 JWT 에 webauthnCredentialId 가 채워지고, /me/device 호출이 통과하여 device 가 상태에 들어옴.
  async function fallbackToWebAuthnAuth() {
    try {
      await completeWebAuthn();
      await refreshMe();
      setError('');
    } catch (authErr) {
      const m = authErr instanceof Error ? authErr.message : 'WebAuthn 인증 실패';
      setError(`이미 등록된 장치입니다. WebAuthn 인증을 다시 시도해주세요. (${m})`);
    }
  }

  // admin 사용자라면 device 등록 → 자기 자신 자동 승인 → WebAuthn 인증으로 token 갱신까지 한 흐름으로 처리.
  async function bootstrapAdmin() {
    if (user?.authority !== 'admin') {
      // 비-admin: 그냥 등록만 — admin 이 승인할 때까지 폴링.
      try {
        await registerCurrentDevice();
      } catch (err) {
        const msg = err instanceof Error ? err.message : '장치 등록 실패';
        if (/credential|409|이미/i.test(msg)) {
          await fallbackToWebAuthnAuth();
        } else {
          setError(msg);
        }
      }
      return;
    }
    setBootstrapping(true);
    setError('');
    try {
      const result = await registerCurrentDevice(requestMessage);
      if (result.status === 'APPROVED') {
        // 첫 admin device 는 backend 가 자동 승인한다. 승인된 경우 WebAuthn 인증으로 token 을 승격한다.
        await completeWebAuthn();
      }
      await refreshMe();
    } catch (err) {
      const msg = err instanceof Error ? err.message : '부트스트랩 실패';
      if (/credential|409|이미/i.test(msg)) {
        // 이미 등록된 device — 등록은 못 하지만 인증은 가능. WebAuthn 인증으로 JWT credentialId 채움.
        await fallbackToWebAuthnAuth();
      } else {
        setError(msg);
      }
    } finally {
      setBootstrapping(false);
    }
  }

  async function completeApprovedDevice() {
    if (completingApprovalRef.current) {
      return;
    }
    completingApprovalRef.current = true;
    setBootstrapping(true);
    setAutoCompleteFailed(false);
    setError('');
    try {
      const next = await completeWebAuthnRef.current();
      await refreshMeRef.current();
      navigate(next.user?.authority === 'operator' ? '/mobile' : '/dashboard', { replace: true });
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'WebAuthn 인증 실패';
      setAutoCompleteFailed(true);
      setError(`장치 승인은 확인됐지만 세션 갱신에 실패했습니다. 상태 새로고침 / 다시 로그인을 눌러 다시 시도해주세요. (${msg})`);
    } finally {
      completingApprovalRef.current = false;
      setBootstrapping(false);
    }
  }

  useEffect(() => {
    // mount 직후부터 짧게 폴링 — 승인 직후 새로고침 없이 자동 세션 갱신/이동한다.
    void refreshMeRef.current();
    const timer = window.setInterval(() => {
      void refreshMeRef.current();
    }, 3_000);
    return () => window.clearInterval(timer);
  }, []);

  // device 가 APPROVED 로 전환되면 즉시 WebAuthn 재인증으로 token 을 승격한 뒤 이동.
  // operator 는 /mobile, 그 외(admin/manager)는 /dashboard.
  useEffect(() => {
    if (isDeviceUsable(device) && !autoCompleteFailed) {
      void completeApprovedDevice();
    }
  }, [device, autoCompleteFailed]);

  const isRevoked = device?.status === 'REVOKED';
  const isReapprovalPending = device?.status === 'REVOKED_PENDING_REAPPROVAL';

  async function sendReapprovalRequest() {
    if (!device || cooldownSeconds > 0) return;
    setBootstrapping(true);
    setError('');
    try {
      await requestDeviceReapproval(device.clientDeviceId, requestMessage);
      await refreshMe();
      // 10초 쿨다운 시작 — 백엔드 Redis TTL 과 동일. 사용자가 button 폭주 못 하게.
      setCooldownSeconds(10);
    } catch (err) {
      const msg = err instanceof Error ? err.message : '재승인 요청 실패';
      setError(msg);
    } finally {
      setBootstrapping(false);
    }
  }

  // 쿨다운 1초마다 -1, 0 되면 멈춤.
  useEffect(() => {
    if (cooldownSeconds <= 0) return undefined;
    const timer = window.setTimeout(() => setCooldownSeconds((s) => Math.max(0, s - 1)), 1000);
    return () => window.clearTimeout(timer);
  }, [cooldownSeconds]);

  const headingText = isRevoked ? '폐기된 기기입니다'
    : isReapprovalPending ? '재승인 요청 처리 대기 중'
    : '관리자 승인 대기 중';
  const subText = isRevoked
    ? '관리자에 의해 폐기되었습니다. 다시 사용하려면 아래 버튼으로 재승인을 요청하세요.'
    : isReapprovalPending
    ? '재승인 요청이 관리자에게 전달되었습니다. 메시지를 수정해 다시 보낼 수도 있습니다.'
    : '로그인은 완료되었습니다. 아래 장치 정보를 관리자가 확인 후 사이트에 추가합니다.';

  return (
    <section className="auth-card view-auth wide" data-auth="pending-approval">
      <div className="brand-mark">PX</div>
      <h2>{headingText}</h2>
      <p className="auth-sub">{subText}</p>
      {user?.authority === 'admin' && !device && (
        <p className="auth-help">사이트에 승인된 장치가 아직 없다면 첫 admin 기기는 등록 즉시 자동 승인됩니다.</p>
      )}
      <ol className="approval-steps">
        <li className="done">1. 회원가입</li>
        <li className="done">2. 장치 등록 (CLIENT-001)</li>
        <li className="active">3. {isRevoked || isReapprovalPending ? '재승인 대기' : '관리자 승인 대기'}</li>
        <li>4. 사이트 진입</li>
      </ol>
      <div className="device-info-card">
        <h3>내 장치 정보 (관리자 화면 WS-013과 동일 — 크로스체크용)</h3>
        <dl className="device-meta">
          <dt>장치 유형</dt><dd>{device?.deviceType ?? 'PC'}</dd>
          <dt>장치명</dt><dd>{device?.deviceName ?? '-'}</dd>
          <dt>OS</dt><dd>Windows</dd>
          <dt>앱 버전</dt><dd>Desktop / Agent</dd>
          <dt>Install ID</dt><dd>{device?.installIdShort ?? '-'}</dd>
          <dt>Fingerprint</dt><dd>{device?.credentialIdShort ?? '-'}</dd>
          <dt>등록 시각</dt><dd>{formatDate(device?.registeredAt)}</dd>
          <dt>상태</dt><dd>{device?.status ?? '-'}</dd>
        </dl>
      </div>
      {!device && <p className="auth-help">장치 정보가 없으면 이 기기 등록을 먼저 수행하세요.</p>}
      {/* 메시지 textarea — 등록 / 재승인 요청 시 admin 에게 전달할 사유.
          PENDING_REAPPROVAL 에서도 표시 (메시지 수정 후 재발송 가능). APPROVED 상태에서는 표시 안 함. */}
      {!isDeviceUsable(device) && (
        <label className="form-field">
          관리자에게 전달할 메시지 (선택, 500자 이내)
          <textarea
            id="approvalRequestMessage"
            rows={3}
            maxLength={500}
            placeholder="예: 신규 입사자입니다. 포장 1라인 배치 예정."
            value={requestMessage}
            onChange={(event: ChangeEvent<HTMLTextAreaElement>) => setRequestMessage(event.target.value)}
          />
        </label>
      )}
      {error && <p className="error-text">{error}</p>}
      {isRevoked ? (
        <button className="primary-btn" type="button" disabled={bootstrapping || cooldownSeconds > 0} onClick={() => { void sendReapprovalRequest(); }}>
          {bootstrapping ? '요청 중…' : cooldownSeconds > 0 ? `${cooldownSeconds}초 후 재시도 가능` : '재승인 요청 보내기'}
        </button>
      ) : isReapprovalPending ? (
        <div className="button-row">
          <button className="primary-btn" type="button" disabled={bootstrapping || cooldownSeconds > 0} onClick={() => { void sendReapprovalRequest(); }}>
            {bootstrapping ? '요청 중…' : cooldownSeconds > 0 ? `${cooldownSeconds}초 후 재요청 가능` : '메시지 수정해서 다시 보내기'}
          </button>
          <button className="ghost-btn" type="button" disabled={bootstrapping} onClick={() => { void refreshMe(); }}>
            {bootstrapping ? '진행 중…' : '상태 새로고침'}
          </button>
        </div>
      ) : (
        <button
          className="primary-btn"
          data-go-auth="login"
          type="button"
          disabled={bootstrapping}
          onClick={() => {
            if (isDeviceUsable(device)) {
              setAutoCompleteFailed(false);
              void completeApprovedDevice();
              return;
            }
            if (!device) {
              void bootstrapAdmin();
              return;
            }
            void refreshMe();
          }}
        >
          {bootstrapping ? '진행 중…' : (device ? '상태 새로고침 / 다시 로그인' : '이 기기 등록')}
        </button>
      )}
      <button className="link" data-go-auth="login" type="button" onClick={() => logout().finally(() => navigate('/login', { replace: true }))}>로그아웃</button>
    </section>
  );
}

export function PasswordResetPage() {
  const navigate = useNavigate();
  const [form, setForm] = useState({ username: '', email: '' });
  return (
    <section className="auth-card view-auth" data-auth="pw-reset">
      <div className="brand-mark">PX</div>
      <h2>비밀번호 찾기</h2>
      <p className="auth-sub">가입된 계정 정보를 입력하면 관리자에게 초기화 요청을 전달합니다.</p>
      <label className="form-field">아이디<input id="resetUsername" placeholder="user01" value={form.username} onChange={(event: ChangeEvent<HTMLInputElement>) => setForm({ ...form, username: event.target.value })} /></label>
      <label className="form-field">이메일<input id="resetEmail" placeholder="user01@example.com" value={form.email} onChange={(event: ChangeEvent<HTMLInputElement>) => setForm({ ...form, email: event.target.value })} /></label>
      <div className="auth-error" id="resetError" hidden />
      <button className="primary-btn" id="resetBtn" type="button" disabled={!form.username || !form.email}>임시 비밀번호 요청</button>
      <div className="auth-links">
        <button className="link" data-go-auth="login" type="button" onClick={() => navigate('/login')}>로그인 화면으로 이동</button>
      </div>
    </section>
  );
}
