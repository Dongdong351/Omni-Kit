export type SiteRole = 'admin' | 'manager' | 'operator';
export type UserStatus = 'ACTIVE' | 'INACTIVE' | 'DELETED';
export type AlertSeverity = 'INFO' | 'WARN' | 'ERROR' | 'CRITICAL';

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
}

export interface AuthState {
  accessToken: string | null;
  user: CurrentUser | null;
}

export interface LoginResponse {
  userId: string;
  siteId: string;
  siteCode: string;
  siteName: string;
  employeeNumber?: string;
  name: string;
  authority: SiteRole;
  groups?: UserGroupSummary[];
  mfaRequired: boolean;
  mfaChallengeId: string | null;
  accessToken: string | null;
  accessTokenExpiresIn: number | null;
}
