import { http, unwrap } from '../http';
import type { Alert } from '../auth/types';
import type { AnnouncementPayload } from './domain';

export function getAlerts(params: { limit?: number; alertType?: string; severity?: string; isRead?: boolean } = {}) {
  return unwrap<{ items: Alert[] }>(http.get('/alerts', { params: { limit: 50, ...params } })).then((data) => data.items);
}

export function acknowledgeAlert(alertId: string) {
  return unwrap<Alert>(http.patch(`/alerts/${alertId}/ack`));
}

export function sendAnnouncement(siteId: string, payload: AnnouncementPayload, idempotencyKey: string) {
  return unwrap<Alert>(http.post(`/sites/${siteId}/announcements`, payload, {
    headers: { 'Idempotency-Key': idempotencyKey },
  }));
}

export function getSentAnnouncements(siteId: string, limit = 20) {
  return unwrap<{ items: Alert[] }>(http.get(`/sites/${siteId}/announcements/sent`, { params: { limit } })).then((data) => data.items);
}
