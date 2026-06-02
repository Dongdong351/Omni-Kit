import { http, unwrap } from '../http';
import type { SiteRole } from '../auth/types';

export interface SiteGroup {
  groupId: string;
  name: string;
  description?: string;
  managerCount: number;
  operatorCount: number;
}

export interface SiteMember {
  memberId: string;
  userId: string;
  employeeNumber: string;
  name: string;
  authority: SiteRole;
  status: 'ACTIVE' | 'SUSPENDED' | 'REJECTED';
  groupId?: string;
  groupName?: string;
}

export function getSiteGroups(siteId: string) {
  return unwrap<{ items?: SiteGroup[] }>(http.get(`/sites/${siteId}/groups`))
    .then((data) => data?.items ?? []);
}

export function getSiteMembers(siteId: string) {
  return unwrap<{ items?: SiteMember[] }>(http.get(`/sites/${siteId}/members`))
    .then((data) => data?.items ?? []);
}
