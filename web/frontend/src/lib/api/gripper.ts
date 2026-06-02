import { http, unwrap } from '../http';
import type { Gripper } from './domain';

interface BackendGripperSummary {
  gripperId: number | string;
  gripperModelId?: number | string;
  model?: { manufacturer?: string; modelName?: string };
  siteId?: number | string;
  serialNumber: string;
  firmwareVersion?: string;
  connectionStatus?: string;
  registeredAt?: string;
  deletedAt?: string;
}

function mapGripper(g: BackendGripperSummary): Gripper {
  return {
    gripperId: String(g.gripperId),
    name: `${g.model?.modelName ?? 'Gripper'} (${g.serialNumber})`,
    serialNumber: g.serialNumber,
    modelName: g.model?.modelName ?? '',
    connectionStatus: g.connectionStatus === 'CONNECTED',
  };
}

export function getGrippers() {
  return unwrap<{ items: BackendGripperSummary[] }>(http.get('/grippers'))
    .then((data) => data.items.map(mapGripper));
}

// 백엔드 GripperCreateRequest 가 @NotBlank 로 요구하는 두 플래그 — "Y" / "N" 문자열로 전달.
// (Gripper.entity 의 컬럼이 String 이라 boolean 자동 변환 안 됨)
export function createGripper(payload: {
  gripperModelId: string;
  serialNumber: string;
  firmwareVersion?: string;
  isExternalGrip: 'Y' | 'N';
  isFingerInward: 'Y' | 'N';
}) {
  return unwrap<BackendGripperSummary>(http.post('/admin/grippers', payload))
    .then(mapGripper);
}

// SIM 그리퍼 등록 — backend GripperService 가 serialNumber 의 "SIM-" 접두사를 강제. 초기 CONNECTED.
export function createSimulatedGripper(payload: {
  gripperModelId: string;
  serialNumber: string;
  firmwareVersion?: string;
  isExternalGrip: 'Y' | 'N';
  isFingerInward: 'Y' | 'N';
}) {
  return unwrap<BackendGripperSummary>(http.post('/admin/grippers/simulated', payload))
    .then(mapGripper);
}

export function deleteGripper(gripperId: string) {
  return unwrap<BackendGripperSummary>(http.delete(`/admin/grippers/${gripperId}`, {
    data: { confirmText: 'DELETE_GRIPPER' },
  })).then(mapGripper);
}

export function attachGripper(robotId: string, gripperId: string, idempotencyKey: string) {
  return unwrap(http.post(`/robots/${robotId}/gripper-attach`, {
    gripperId,
    confirmText: 'ATTACH_GRIPPER',
  }, {
    headers: { 'Idempotency-Key': idempotencyKey },
  }));
}

export function detachGripper(robotId: string, idempotencyKey: string) {
  return unwrap(http.post(`/robots/${robotId}/gripper-detach`, { confirmText: 'DETACH_GRIPPER' }, {
    headers: { 'Idempotency-Key': idempotencyKey },
  }));
}
