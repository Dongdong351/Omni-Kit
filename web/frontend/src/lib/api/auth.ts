import { startAuthentication, startRegistration } from '@simplewebauthn/browser';
import { http, unwrap } from '../http';
import { setAccessToken } from '../auth/tokenStore';
import type { AuthState, CurrentUser, LoginResponse, MfaChallenge, SiteRole, UserSession, UserStatus } from '../auth/types';
import type { MfaFactor, MfaSetup } from './domain';

const installIdKey = 'omnikit:installId';
const loginIdentityKey = 'omnikit:last-login-identity';

interface LoginPayload {
  siteCode: string;
  employeeNumber: string;
  password: string;
}

interface LegacySiteRole {
  siteId: string;
  siteName: string;
  siteCode?: string;
  siteRole: string;
  status: string;
  groupId: string | null;
  groupName: string | null;
}

type LoginResponseWire = LoginResponse & {
  username?: string;
  siteRoles?: LegacySiteRole[];
};

type CurrentUserWire = Partial<CurrentUser> & {
  username?: string;
  email?: string;
  siteRoles?: LegacySiteRole[];
};

export async function login(payload: LoginPayload): Promise<AuthState | MfaChallenge> {
  const request = {
    siteCode: payload.siteCode.trim(),
    employeeNumber: payload.employeeNumber.trim(),
    password: payload.password,
  };
  const data = normalizeLoginResponse(await unwrap<LoginResponseWire>(http.post('/auth/login', {
    ...request,
    username: request.employeeNumber,
  })), request);
  rememberLoginIdentity(request);
  if (data.mfaRequired) {
    return {
      mfaRequired: true,
      challengeId: data.mfaChallengeId ?? '',
      userId: data.userId,
      name: data.name,
      siteId: data.siteId,
      siteCode: data.siteCode,
      siteName: data.siteName,
      authority: data.authority,
      groups: data.groups ?? [],
    };
  }
  setAccessToken(data.accessToken);
  const user = await getMe(payload);
  return { accessToken: data.accessToken, user, device: data.clientDevice ?? null };
}

export async function verifyMfaChallenge(challengeId: string, code: string): Promise<AuthState> {
  const data = await unwrap<LoginResponse>(http.post('/auth/mfa/challenge/verify', { challengeId, code }));
  setAccessToken(data.accessToken);
  const user = await getMe();
  return { accessToken: data.accessToken, user, device: data.clientDevice ?? null };
}

export async function authenticateWithWebAuthn(user: CurrentUser): Promise<AuthState> {
  // backend 응답은 { challengeId, publicKey: {...실제 옵션...} } wrapper. publicKey 만 추출해 startAuthentication 에 전달.
  // wrapper 통째로 넘기면 simplewebauthn 내부에서 challenge 가 undefined 라 .replace 에러 발생.
  const options = await unwrap<{ challengeId: string; publicKey: unknown }>(
    http.post('/auth/webauthn/authentication/options', {
      siteCode: user.siteCode,
      employeeNumber: user.employeeNumber,
    }),
  );
  const credential = await startAuthentication({ optionsJSON: options.publicKey as never });
  const data = await unwrap<LoginResponse>(http.post('/auth/webauthn/authentication/verify', {
    challengeId: options.challengeId,
    credential,
  }));
  setAccessToken(data.accessToken);
  const latest = await getMe();
  return { accessToken: data.accessToken, user: latest, device: data.clientDevice ?? null };
}

export async function registerWebAuthnDevice(message?: string) {
  const installId = getOrCreateInstallId();
  const deviceName = navigator.userAgent.slice(0, 60) || 'Browser';
  // viewport 폭이 아니라 userAgent 기반으로 판정해야 — 작은 창에서 PC 가 MOBILE 로 잘못 등록되는 문제 방지.
  // backend AuthSessionGuard.isDeviceTypeAllowed 가 MOBILE 을 /alerts, /announcements 외 거부하므로 정확한 판정이 중요.
  const ua = navigator.userAgent.toLowerCase();
  const isMobile = /mobi|android|iphone|ipad|ipod|tablet/.test(ua);
  const deviceType = isMobile ? 'MOBILE' : 'PC';
  const options = await unwrap<{ challengeId: string; publicKey: unknown }>(http.post('/auth/webauthn/registration/options', {
    installId,
    deviceName,
    deviceType,
  }));
  const credential = await startRegistration({ optionsJSON: options.publicKey as never });
  // message: 관리자에게 전달할 사유 (선택). alert.content 끝에 합쳐 표시됨.
  return unwrap<{ clientDeviceId: string; siteId: string; siteCode: string; status: string; deviceName: string; deviceType: string }>(
    http.post('/auth/webauthn/registration/verify', {
      challengeId: options.challengeId,
      installId,
      credential,
      deviceName,
      deviceType,
      message: message ?? null,
    }),
  );
}

export async function refresh() {
  const data = await unwrap<LoginResponse>(http.post('/auth/refresh'));
  setAccessToken(data.accessToken);
  return data.accessToken;
}

export async function logout() {
  await http.post('/auth/logout').catch(() => undefined);
  setAccessToken(null);
}

export function getMe(identity?: Partial<LoginPayload>) {
  return unwrap<CurrentUserWire>(http.get('/auth/me')).then((user) => normalizeCurrentUser(user, identity));
}

export async function updateMe(payload: { name: string }) {
  await unwrap(http.patch('/auth/me', payload));
  return getMe();
}

export function getSessions() {
  return unwrap<{ items: UserSession[] }>(http.get('/auth/sessions')).then((data) => data.items);
}

export function revokeSession(sessionId: string, reason: string) {
  return unwrap<UserSession>(http.patch(`/auth/sessions/${sessionId}/revoke`, { reason, confirmText: 'REVOKE_SESSION' }));
}

export function getMfaFactors() {
  return unwrap<{ factors?: MfaFactor[]; items?: MfaFactor[]; recoveryCodeCount: number }>(http.get('/auth/mfa/factors'));
}

export function setupMfaTotp() {
  return unwrap<MfaSetup>(http.post('/auth/mfa/totp/setup'));
}

export function confirmMfaTotp(factorId: string, code: string) {
  return unwrap<MfaFactor>(http.post('/auth/mfa/totp/confirm', { factorId, code }));
}

export function removeMfaFactor(factorId: string) {
  return unwrap<void>(http.delete(`/auth/mfa/factors/${factorId}`));
}

export function rotateMfaRecoveryCodes() {
  return unwrap<{ codes?: string[]; recoveryCodes?: string[] }>(http.post('/auth/mfa/recovery-codes/rotate'));
}

function getOrCreateInstallId(): string {
  let installId = window.localStorage.getItem(installIdKey);
  if (!installId) {
    installId = crypto.randomUUID?.() ?? `inst-${Date.now()}-${Math.random().toString(36).slice(2)}`;
    window.localStorage.setItem(installIdKey, installId);
  }
  return installId;
}

function normalizeLoginResponse(data: LoginResponseWire, identity?: LoginPayload): LoginResponse {
  if (data.siteId && data.siteCode && data.authority) {
    return {
      ...data,
      employeeNumber: data.employeeNumber ?? identity?.employeeNumber ?? data.username ?? '',
      groups: data.groups ?? [],
    };
  }

  const primaryRole = data.siteRoles?.find((role) => role.status === 'ACTIVE') ?? data.siteRoles?.[0];
  return {
    userId: data.userId,
    siteId: primaryRole?.siteId ?? data.siteId ?? '',
    siteCode: data.siteCode ?? primaryRole?.siteCode ?? identity?.siteCode ?? '',
    siteName: data.siteName ?? primaryRole?.siteName ?? '',
    employeeNumber: data.employeeNumber ?? data.username ?? identity?.employeeNumber ?? '',
    authority: normalizeRole(data.authority ?? primaryRole?.siteRole),
    groups: normalizeGroups(data.groups, data.siteRoles),
    name: data.name,
    mfaRequired: data.mfaRequired,
    mfaChallengeId: data.mfaChallengeId,
    accessToken: data.accessToken,
    accessTokenExpiresIn: data.accessTokenExpiresIn,
    clientDevice: data.clientDevice ?? null,
  };
}

function normalizeCurrentUser(data: CurrentUserWire, identity: Partial<LoginPayload> = readLoginIdentity()): CurrentUser {
  if (data.siteId && data.siteCode && data.authority && data.employeeNumber) {
    return {
      ...data,
      status: data.status ?? 'ACTIVE',
      groups: data.groups ?? [],
    } as CurrentUser;
  }

  const primaryRole = data.siteRoles?.find((role) => role.status === 'ACTIVE') ?? data.siteRoles?.[0];
  return {
    userId: data.userId ?? '',
    siteId: primaryRole?.siteId ?? data.siteId ?? '',
    siteCode: data.siteCode ?? primaryRole?.siteCode ?? identity.siteCode ?? '',
    siteName: data.siteName ?? primaryRole?.siteName ?? '',
    employeeNumber: data.employeeNumber ?? data.username ?? identity.employeeNumber ?? '',
    name: data.name ?? '',
    authority: normalizeRole(data.authority ?? primaryRole?.siteRole),
    status: normalizeStatus(data.status ?? primaryRole?.status),
    groups: normalizeGroups(data.groups, data.siteRoles),
    createdAt: data.createdAt,
  };
}

function normalizeRole(role?: string): SiteRole {
  if (role === 'admin' || role === 'manager' || role === 'operator') {
    return role;
  }
  if (role === 'worker') {
    return 'operator';
  }
  return 'operator';
}

function normalizeStatus(status?: string): UserStatus {
  return status === 'INACTIVE' || status === 'DELETED' ? status : 'ACTIVE';
}

function normalizeGroups(groups?: LoginResponse['groups'], siteRoles?: LegacySiteRole[]) {
  if (groups?.length) {
    return groups;
  }
  return (siteRoles ?? [])
    .filter((role) => role.groupId)
    .map((role) => ({ groupId: role.groupId ?? '', groupName: role.groupName ?? '' }));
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
