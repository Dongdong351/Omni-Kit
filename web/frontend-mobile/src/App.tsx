import { Navigate, Route, Routes } from 'react-router';
import { AuthProvider, useAuth } from './lib/auth/AuthContext';
import { LoginPage } from './pages/LoginPage';
import { MobileMainPage } from './pages/MobileMainPage';
import type { ReactNode } from 'react';

function RequireAuth({ children }: { children: ReactNode }) {
  const { isAuthenticated, booting } = useAuth();
  if (booting) {
    return (
      <div className="auth-shell">
        <section className="auth-card active">
          <div className="brand-mark">PX</div>
          <h1>Omni-Kit</h1>
          <p className="auth-sub">로그인 상태 확인 중...</p>
        </section>
      </div>
    );
  }
  if (!isAuthenticated) return <Navigate to="/login" replace />;
  return <>{children}</>;
}

function PublicOnly({ children }: { children: ReactNode }) {
  const { isAuthenticated, booting } = useAuth();
  if (booting) return null;
  if (isAuthenticated) return <Navigate to="/" replace />;
  return <>{children}</>;
}

export function App() {
  return (
    <AuthProvider>
      <Routes>
        <Route path="/login" element={<PublicOnly><LoginPage /></PublicOnly>} />
        <Route path="/" element={<RequireAuth><MobileMainPage /></RequireAuth>} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </AuthProvider>
  );
}
