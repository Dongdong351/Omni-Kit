import { useEffect, useState, type FormEvent } from 'react';
import { useNavigate, useSearchParams } from 'react-router';
import { useAuth } from '../lib/auth/AuthContext';

// 와이어프레임 와 동일한 시각 — 로그인 카드 1개만 노출.
// 입력 3필드(siteCode + employeeNumber + password) — backend /auth/login 호출.
export function LoginPage() {
  const { login } = useAuth();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const [siteCode, setSiteCode] = useState('');
  const [employeeNumber, setEmployeeNumber] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  // 단일 세션 takeover 안내 — http interceptor 가 ?takeover=1 로 보냄.
  useEffect(() => {
    if (searchParams.get('takeover') === '1') {
      setError('다른 기기에서 로그인되어 이 세션이 종료되었습니다. 다시 로그인해 주세요.');
      try { sessionStorage.removeItem('omni-kit-mobile.takeover'); } catch { /* ignore */ }
    }
  }, [searchParams]);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submitting) return;
    setError(null);
    setSubmitting(true);
    try {
      await login({ siteCode: siteCode.trim(), employeeNumber: employeeNumber.trim(), password });
      navigate('/', { replace: true });
    } catch (err) {
      setError(err instanceof Error ? err.message : '로그인에 실패했습니다.');
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="auth-shell">
      <form className="auth-card view-auth active" data-auth="login" onSubmit={onSubmit}>
        <div className="brand-mark">PX</div>
        <h1>Omni-Kit</h1>
        <p className="auth-sub">모바일 — 로봇 정지 · 작업 시작 · 알림</p>
        <h2>로그인</h2>
        <label>사이트 코드
          <input
            value={siteCode}
            onChange={(event) => setSiteCode(event.target.value)}
            placeholder="FACTORY01"
            autoComplete="organization"
            required
          />
        </label>
        <label>사번
          <input
            value={employeeNumber}
            onChange={(event) => setEmployeeNumber(event.target.value)}
            placeholder="manager01"
            autoComplete="username"
            required
          />
        </label>
        <label>비밀번호
          <input
            type="password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            placeholder="••••••••"
            autoComplete="current-password"
            required
          />
        </label>
        {error && <div className="auth-error">{error}</div>}
        <button className="primary-btn" type="submit" disabled={submitting}>
          {submitting ? '로그인 중...' : '로그인'}
        </button>
        <p className="auth-help">operator(작업자) 전용 모바일 화면입니다. admin/manager 도 동일 로그인으로 진입할 수 있습니다.</p>
      </form>
    </div>
  );
}
