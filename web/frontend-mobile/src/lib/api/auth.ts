import { http, unwrap } from '../http';
import { setAccessToken } from '../auth/tokenStore';
import type { AuthState, CurrentUser, LoginResponse, SiteRole, UserStatus } from '../auth/types';

const loginIdentityKey = 'omni-kit-mobile.last-login';

interface LoginPayload {
  siteCode: string;
  employeeNumber: string;
  password: string;
}

type CurrentUserWire = Partial<CurrentUser> & {
  username?: string;
};

export async function login(payload: LoginPayload): Promise<AuthState> {
  const data = await unwrap<LoginResponse>(http.post('/auth/login', {
    ...payload,
    username: payload.employeeNumber,
  }));
  rememberLoginIdentity(payload);
  setAccessToken(data.accessToken);
  const user = await getMe(payload);
  return { accessToken: data.accessToken, user };
}

export async function logout() {
  await http.post('/auth/logout').catch(() => undefined);
  setAccessToken(null);
}

export async function refresh() {
  const data = await unwrap<LoginResponse>(http.post('/auth/refresh'));
  setAccessToken(data.accessToken);
  return data.accessToken;
}

export function getMe(identity?: Partial<LoginPayload>) {
  return unwrap<CurrentUserWire>(http.get('/auth/me'))
    .then((wire) => normalizeCurrentUser(wire, identity ?? readLoginIdentity()));
}

function normalizeCurrentUser(data: CurrentUserWire, identity: Partial<LoginPayload> = {}): CurrentUser {
  return {
    userId: data.userId ?? '',
    siteId: data.siteId ?? '',
    siteCode: data.siteCode ?? identity.siteCode ?? '',
    siteName: data.siteName ?? '',
    employeeNumber: data.employeeNumber ?? data.username ?? identity.employeeNumber ?? '',
    name: data.name ?? '',
    authority: normalizeRole(data.authority),
    status: normalizeStatus(data.status),
    groups: data.groups ?? [],
  };
}

function normalizeRole(role?: string): SiteRole {
  if (role === 'admin' || role === 'manager' || role === 'operator') return role;
  if (role === 'worker') return 'operator';
  return 'operator';
}

function normalizeStatus(status?: string): UserStatus {
  return status === 'INACTIVE' || status === 'DELETED' ? status : 'ACTIVE';
}

function rememberLoginIdentity(identity: LoginPayload) {
  window.localStorage.setItem(loginIdentityKey, JSON.stringify({
    siteCode: identity.siteCode,
    employeeNumber: identity.employeeNumber,
  }));
}

function readLoginIdentity(): Partial<LoginPayload> {
  try {
    const raw = window.localStorage.getItem(loginIdentityKey);
    return raw ? JSON.parse(raw) as Partial<LoginPayload> : {};
  } catch {
    return {};
  }
}
