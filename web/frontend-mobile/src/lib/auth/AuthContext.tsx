import { createContext, useContext, useEffect, useMemo, useState } from 'react';
import type { ReactNode } from 'react';
import { getMe, login as loginRequest, logout as logoutRequest, refresh } from '../api/auth';
import { getAccessToken, onAccessTokenChange, setAccessToken } from './tokenStore';
import type { AuthState } from './types';

interface AuthContextValue extends AuthState {
  booting: boolean;
  isAuthenticated: boolean;
  login: (payload: { siteCode: string; employeeNumber: string; password: string }) => Promise<AuthState>;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<AuthState>({ accessToken: getAccessToken(), user: null });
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
        if (!cancelled) setState({ accessToken: token, user });
      } catch {
        const next = await refresh().catch(() => null);
        if (!cancelled) {
          if (next) {
            try {
              const user = await getMe();
              setState({ accessToken: next, user });
            } catch {
              setState({ accessToken: null, user: null });
            }
          } else {
            setState({ accessToken: null, user: null });
          }
        }
      } finally {
        if (!cancelled) setBooting(false);
      }
    }
    void bootstrap();
    return () => { cancelled = true; };
  }, []);

  useEffect(() => {
    return onAccessTokenChange((next) => {
      setState((current) => (current.accessToken === next ? current : { ...current, accessToken: next }));
    });
  }, []);

  const value = useMemo<AuthContextValue>(() => ({
    ...state,
    booting,
    isAuthenticated: Boolean(state.accessToken && state.user),
    async login(payload) {
      const next = await loginRequest(payload);
      setState(next);
      return next;
    },
    async logout() {
      await logoutRequest().catch(() => undefined);
      setAccessToken(null);
      setState({ accessToken: null, user: null });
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
