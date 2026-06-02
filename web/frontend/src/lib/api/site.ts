import { http, unwrap } from '../http';
import type { SiteGroup, SiteMember, SiteSummary } from './domain';
import type { SiteRole } from '../auth/types';

export function getSite(siteId: string) {
  return unwrap<SiteSummary>(http.get(`/sites/${siteId}`));
}

export function updateSite(siteId: string, payload: { name?: string; address?: string; contactNumber?: string }) {
  return unwrap<SiteSummary>(http.patch(`/sites/${siteId}`, payload));
}

export function getSiteMembers(siteId: string) {
  // 백엔드 응답에서 items 누락 시 빈 배열로 폴백 — 호출처가 .map 등으로 undefined 만나는 크래시 방지.
  return unwrap<{ items?: SiteMember[] }>(http.get(`/sites/${siteId}/members`)).then((data) => data?.items ?? []);
}

export function addSiteMember(siteId: string, payload: { userId: string; authority: SiteRole; groupIds?: string[] }) {
  return unwrap<SiteMember>(http.post(`/sites/${siteId}/members`, payload));
}

export function updateMemberAuthority(siteId: string, userId: string, payload: { authority: SiteRole; groupIds?: string[] }) {
  return unwrap<SiteMember>(http.patch(`/sites/${siteId}/members/${userId}/authority`, payload));
}

export function removeSiteMember(
  siteId: string,
  userId: string,
  payload: { newStatus?: 'INACTIVE' | 'DELETED'; reason?: string } = {},
) {
  return unwrap<void>(http.delete(`/sites/${siteId}/members/${userId}`, {
    data: {
      newStatus: payload.newStatus ?? 'INACTIVE',
      reason: payload.reason,
      confirmText: 'DELETE_MEMBER',
    },
  }));
}

export function transferAdmin(siteId: string, payload: { targetUserId: string; fallbackGroupIds: string[] }) {
  return unwrap(http.post(`/sites/${siteId}/admin-transfer`, {
    targetUserId: payload.targetUserId,
    fallbackGroupIds: payload.fallbackGroupIds,
    confirmText: 'TRANSFER_ADMIN',
  }));
}

export function getSiteGroups(siteId: string) {
  return unwrap<{ items?: SiteGroup[] }>(http.get(`/sites/${siteId}/groups`)).then((data) => data?.items ?? []);
}

export function createSiteGroup(siteId: string, payload: { name: string; description?: string }) {
  return unwrap<SiteGroup>(http.post(`/sites/${siteId}/groups`, payload));
}

export function updateSiteGroup(siteId: string, groupId: string, payload: { name?: string; description?: string }) {
  return unwrap<SiteGroup>(http.patch(`/sites/${siteId}/groups/${groupId}`, payload));
}

export function deleteSiteGroup(siteId: string, groupId: string) {
  return unwrap<void>(http.delete(`/sites/${siteId}/groups/${groupId}`, { data: { confirmText: 'DELETE_GROUP' } }));
}
