import { http, unwrap } from '../http';
import type { AlertSeverity } from '../auth/types';

export interface Alert {
  alertId: string;
  senderId: string;
  senderName?: string;
  alertType: string;
  severity: AlertSeverity;
  title: string;
  content: string;
  isRead: boolean;
  readAt?: string;
  createdAt: string;
}

export function getAlerts(params: { limit?: number; alertType?: string; severity?: string; isRead?: boolean } = {}) {
  return unwrap<{ items: Alert[] }>(http.get('/alerts', { params: { limit: 50, ...params } }))
    .then((data) => data.items);
}

export function acknowledgeAlert(alertId: string) {
  return unwrap<Alert>(http.patch(`/alerts/${alertId}/ack`));
}

export type AnnouncementSeverity = 'LOW' | 'MEDIUM' | 'HIGH';

export interface AnnouncementPayload {
  title: string;
  content: string;
  severity: AnnouncementSeverity;
  /** 빈 배열이면 backend 가 권한에 따라 자동 fallback (admin=사이트 전체, manager=본인 그룹 operator 전원). */
  targetUserIds?: string[];
  targetGroupIds?: string[];
}

export function sendAnnouncement(siteId: string, payload: AnnouncementPayload, idempotencyKey: string) {
  return unwrap<Alert>(http.post(`/sites/${siteId}/announcements`, payload, {
    headers: { 'Idempotency-Key': idempotencyKey },
  }));
}
