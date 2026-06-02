import { createContext, useContext, useEffect, useMemo, useState } from 'react';
import type { ReactNode } from 'react';
import {
  authenticateWithWebAuthn,
  getMe,
  login as loginRequest,
  logout as logoutRequest,
  refresh,
  registerWebAuthnDevice,
  updateMe,
  verifyMfaChallenge,
} from '../api/auth';
import { getMyDevice } from '../api/clientDevice';
import { getAccessToken, onAccessTokenChange, setAccessToken } from './tokenStore';
import type { AuthState, CurrentUser, MfaChallenge } from './types';
// 시드 데이터 의존 제거됨 (2026-05-19).

interface AuthContextValue extends AuthState {
  booting: boolean;
  isAuthenticated: boolean;
  login: (payload: { siteCode: string; employeeNumber: string; password: string }) => Promise<AuthState | MfaChallenge>;
  verifyLoginMfa: (challengeId: string, code: string) => Promise<AuthState>;
  completeWebAuthn: () => Promise<AuthState>;
  registerCurrentDevice: (message?: string) => Promise<{ clientDeviceId: string; siteId: string; siteCode: string; status: string; deviceName: string; deviceType: string }>;
  refreshMe: () => Promise<void>;
  updateProfile: (payload: { name: string }) => Promise<void>;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<AuthState>({ accessToken: getAccessToken(), user: null, device: null });
  const [booting, setBooting] = useState(true);

  useEffect(() => {
    let cancelled = false;
    async function bootstrap() {
      const token = getAccessToken();
      if (!token) {
        setBooting(false);
        return;
      }
      try {
        const user = await getMe();
        const device = await getMyDevice().catch(() => null);
        if (!cancelled) {
          setState({ accessToken: token, user, device });
        }
      } catch {
        const next = await refresh().catch(() => null);
        if (!cancelled) {
          setState({ accessToken: next, user: null, device: null });
        }
      } finally {
        if (!cancelled) {
          setBooting(false);
        }
      }
    }
    void bootstrap();
    return () => {
      cancelled = true;
    };
  }, []);

  // http interceptor 가 /auth/refresh 로 새 token 을 받아 setAccessToken 했을 때
  // React state 도 동기화 — accessToken 의존 effect (WS 연결 등) 가 재실행되도록.
  useEffect(() => {
    const unsubscribe = onAccessTokenChange((next) => {
      setState((current) => (current.accessToken === next ? current : { ...current, accessToken: next }));
    });
    return unsubscribe;
  }, []);

  const value = useMemo<AuthContextValue>(() => ({
    ...state,
    booting,
    isAuthenticated: Boolean(state.accessToken && state.user),
    async login(payload) {
      const next = await loginRequest(payload);
      if ('mfaRequired' in next) {
        return next;
      }
      setState(next);
      return next;
    },
    async verifyLoginMfa(challengeId, code) {
      const next = await verifyMfaChallenge(challengeId, code);
      setState(next);
      return next;
    },
    async completeWebAuthn() {
      if (!state.user) {
        throw new Error('로그인 정보가 없습니다.');
      }
      const next = await authenticateWithWebAuthn(state.user);
      setState(next);
      return next;
    },
    async registerCurrentDevice(message) {
      if (!state.user) {
        throw new Error('로그인이 필요합니다.');
      }
      const result = await registerWebAuthnDevice(message);
      const device = await getMyDevice().catch(() => null);
      setState((current) => ({ ...current, device }));
      return result;
    },
    async refreshMe() {
      const user = await getMe();
      const device = await getMyDevice().catch(() => null);
      setState((current) => ({ ...current, user, device }));
    },
    async updateProfile(payload) {
      const user = await updateMe(payload);
      setState((current) => ({ ...current, user }));
    },
    async logout() {
      // 백엔드 호출 실패해도 로컬 state 는 무조건 정리해야 사용자가 로그아웃된 것처럼 보임.
      await logoutRequest().catch(() => undefined);
      setAccessToken(null);
      setState({ accessToken: null, user: null, device: null });
    },
  }), [booting, state]);

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error('useAuth must be used within AuthProvider');
  }
  return context;
}

export function userDisplay(user?: CurrentUser | null) {
  return user ? `${user.name} · ${user.employeeNumber}` : '로그인 필요';
}
