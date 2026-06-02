import { http, unwrap } from '../http';
import type { ClientDevice } from '../auth/types';
import type { ClientDeviceFilter } from './domain';

export function getMyDevice(): Promise<ClientDevice | null> {
  return unwrap<ClientDevice | { items?: ClientDevice[] }>(http.get('/client-devices/me')).then((data) => {
    if (isDeviceListResponse(data)) {
      return data.items?.find((device) => device.status === 'APPROVED') ?? data.items?.[0] ?? null;
    }
    return data;
  });
}

function isDeviceListResponse(data: ClientDevice | { items?: ClientDevice[] } | null): data is { items?: ClientDevice[] } {
  return Boolean(data && 'items' in data);
}

export function getClientDevices(filter: ClientDeviceFilter = {}) {
  return unwrap<{ items: ClientDevice[] }>(http.get('/admin/client-devices', { params: filter })).then((data) => data.items);
}

export function approveDevice(deviceId: string, memo: string) {
  return unwrap<ClientDevice>(http.patch(`/admin/client-devices/${deviceId}/approve`, { memo, confirmText: 'APPROVE_DEVICE' }));
}

export function blockDevice(deviceId: string, reason: string) {
  return unwrap<ClientDevice>(http.post(`/admin/client-devices/${deviceId}/block`, { reason, confirmText: 'BLOCK_DEVICE' }));
}

export function unblockDevice(deviceId: string, memo: string) {
  return unwrap<ClientDevice>(http.post(`/admin/client-devices/${deviceId}/unblock`, { memo, confirmText: 'UNBLOCK_DEVICE' }));
}

export function unlockDevice(deviceId: string, memo: string) {
  return unwrap<ClientDevice>(http.patch(`/admin/client-devices/${deviceId}/unlock`, { memo, confirmText: 'UNLOCK_DEVICE' }));
}

export function revokeDevice(deviceId: string, reason: string) {
  return unwrap<ClientDevice>(http.patch(`/admin/client-devices/${deviceId}/revoke`, { reason, confirmText: 'REVOKE_DEVICE' }));
}

/** CLIENT-014: 사용자가 자신의 REVOKED 기기에 대해 재승인 요청 발신. message 는 admin 에게 전달할 사유 (선택, 최대 500자). */
export function requestDeviceReapproval(deviceId: string, message?: string) {
  return unwrap<ClientDevice>(http.post(`/client-devices/${deviceId}/request-reapproval`, { message: message ?? null }));
}
