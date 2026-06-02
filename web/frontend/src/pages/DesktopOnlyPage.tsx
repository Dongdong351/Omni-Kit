import { useAuth } from '../lib/auth/AuthContext';

/**
 * manager/admin 이 모바일 폰으로 접근했을 때 보여주는 안내 화면.
 * (manager/admin 전용 모바일 UI 는 없음 — 폰에서는 데스크톱 레이아웃 대신 본 안내.
 *  태블릿/PC 는 정상 데스크톱, operator 는 역할 기반으로 /mobile.)
 */
export function DesktopOnlyPage() {
  const { user, logout } = useAuth();
  return (
    <main className="auth-layout">
      <section className="auth-card" role="alert">
        <h1>PC · 태블릿에서 이용해 주세요</h1>
        <p>
          관리자/매니저 화면은 모바일 폰에 최적화되어 있지 않습니다.
          PC 또는 태블릿에서 접속해 주세요.
        </p>
        <p className="auth-help">
          현장 작업자(operator)는 모바일로 로그인하면 모바일 화면으로 이동합니다.
        </p>
        <button
          type="button"
          className="ghost-btn"
          onClick={() => { void logout(); }}
        >
          {user ? '로그아웃' : '로그인 화면으로'}
        </button>
      </section>
    </main>
  );
}
