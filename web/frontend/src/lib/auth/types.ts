export type SiteRole = 'admin' | 'manager' | 'operator';
export type UserStatus = 'ACTIVE' | 'INACTIVE' | 'DELETED';
export type DeviceType = 'PC' | 'TABLET' | 'MOBILE';
export type DeviceStatus = 'PENDING' | 'APPROVED' | 'BLOCKED' | 'REVOKED' | 'REVOKED_PENDING_REAPPROVAL';
export type AlertSeverity = 'INFO' | 'WARN' | 'ERROR' | 'CRITICAL';

export interface UserRef {
  userId: string;
  employeeNumber: string;
  name: string;
}

export interface UserGroupSummary {
  groupId: string;
  groupName: string;
}

export interface CurrentUser {
  userId: string;
  siteId: string;
  siteCode: string;
  siteName: string;
  employeeNumber: string;
  name: string;
  authority: SiteRole;
  status: UserStatus;
  groups: UserGroupSummary[];
  createdAt?: string;
}

export interface ClientDevice {
  clientDeviceId: string;
  siteId: string;
  status: DeviceStatus;
  deviceType: DeviceType;
  deviceName: string;
  installIdShort?: string;
  credentialIdShort?: string;
  registeredBy?: UserRef;
  approvedBy?: UserRef;
  approvedAt?: string;
  blockedBy?: UserRef;
  blockedAt?: string;
  signatureCount: number;
  failedAttemptCount: number;
  firstFailedAttemptAt?: string;
  lastSeenAt?: string;
  registeredAt: string;
  updatedAt?: string;
}

export interface LoginResponse {
  userId: string;
  siteId: string;
  siteCode: string;
  siteName: string;
  employeeNumber?: string;
  authority: SiteRole;
  groups?: UserGroupSummary[];
  name: string;
  mfaRequired: boolean;
  mfaChallengeId: string | null;
  accessToken: string | null;
  accessTokenExpiresIn: number | null;
  clientDevice?: ClientDevice | null;
}

export interface AuthState {
  accessToken: string | null;
  user: CurrentUser | null;
  device: ClientDevice | null;
}

export interface MfaChallenge {
  mfaRequired: true;
  challengeId: string;
  userId: string;
  name: string;
  siteId: string;
  siteCode: string;
  siteName: string;
  authority: SiteRole;
  groups: UserGroupSummary[];
}

export interface UserSession {
  sessionId: string;
  userId: string;
  employeeNumber: string;
  name: string;
  authority: SiteRole;
  deviceName: string;
  lastUsedAt: string;
  expiresAt: string;
  revokedAt?: string;
}

export interface Alert {
  alertId: string;
  senderId: string;
  senderName?: string;
  alertType: string;
  severity: AlertSeverity;
  title: string;
  content: string;
  logId?: string;
  logType?: 'USER_LOG' | 'RECIPE_LOG';
  isRead: boolean;
  readAt?: string;
  recipientCount?: number;
  createdAt: string;
}

export function isDeviceUsable(device?: ClientDevice | null): boolean {
  // device 가 없거나 APPROVED 가 아니면 사용 불가 → /pending-approval 로 보내 WebAuthn 등록·자기 승인 흐름 거치게 한다.
  return device != null && device.status === 'APPROVED';
}

export function isAdmin(user?: CurrentUser | null): boolean {
  return user?.authority === 'admin';
}

export function canManage(user?: CurrentUser | null): boolean {
  return user?.authority === 'admin' || user?.authority === 'manager';
}
