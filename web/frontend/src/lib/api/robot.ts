import { http, unwrap } from '../http';
import type { RobotSummary } from './domain';

interface BackendRobotSummary {
  robotId: string;
  groupId?: string;
  model?: { manufacturer?: string; modelName?: string };
  name: string;
  serialNumber: string;
  mqttTopic?: string;
  connectionStatus?: string;
  operationStatus?: string;
  statusUpdatedAt?: string;
}

function mapRobot(r: BackendRobotSummary): RobotSummary {
  return {
    robotId: r.robotId,
    name: r.name,
    serialNumber: r.serialNumber,
    modelName: r.model?.modelName ?? '',
    connectionMode: r.mqttTopic ? 'REAL' : 'SIMULATED',
    operationStatus: (r.operationStatus ?? 'IDLE') as RobotSummary['operationStatus'],
    mqttStatus: r.connectionStatus === 'CONNECTED' ? 'ONLINE' : 'OFFLINE',
    mqttTopic: r.mqttTopic ?? undefined,
    updatedAt: r.statusUpdatedAt,
    groupId: r.groupId ?? undefined,
  };
}

export function getRobots() {
  return unwrap<{ items: BackendRobotSummary[] }>(http.get('/robots'))
    .then((data) => data.items.map(mapRobot));
}

export function stopRobot(robotId: string, reason: string, idempotencyKey: string) {
  return unwrap(http.post(`/robots/${robotId}/stop`, { reason, confirmText: 'STOP_ROBOT' }, {
    headers: { 'Idempotency-Key': idempotencyKey },
  }));
}

export function batchStopRobots(robotIds: string[], reason: string, idempotencyKey: string) {
  return unwrap(http.post('/robots/batch/stop', {
    robotIds,
    reason,
    confirmText: 'STOP_SELECTED_ROBOTS',
  }, {
    headers: { 'Idempotency-Key': idempotencyKey },
  }));
}

export function sendRobotCommand(
  robotId: string,
  commandType: string,
  parameters: Record<string, unknown> = {},
  idempotencyKey: string,
) {
  return unwrap<RobotCommandResponse>(http.post(`/robots/${robotId}/commands`, { commandType, parameters }, {
    headers: { 'Idempotency-Key': idempotencyKey },
  }));
}

export interface RobotCommandDispatch {
  topic?: string;
  messageId?: string;
  timestamp?: string;
  correlationId?: string;
  payload?: Record<string, unknown>;
}

export interface RobotCommandResponse {
  robotId: string;
  commandType: string;
  executionMode: string;
  operationStatus: string;
  acceptedAt: string;
  robotDispatch?: RobotCommandDispatch | null;
}

export function setMaintenance(robotId: string, enter: boolean, idempotencyKey: string) {
  return unwrap(http.post(`/robots/${robotId}/maintenance/${enter ? 'enter' : 'exit'}`, {
    confirmText: enter ? 'ENTER_MAINTENANCE' : 'EXIT_MAINTENANCE',
  }, {
    headers: { 'Idempotency-Key': idempotencyKey },
  }));
}

export function setFault(robotId: string, mark: boolean, idempotencyKey: string, reason?: string) {
  return unwrap(http.post(`/robots/${robotId}/fault/${mark ? 'mark' : 'clear'}`,
    mark
      ? { confirmText: 'MARK_FAULT', reason }
      : { confirmText: 'CLEAR_FAULT' },
    {
      headers: { 'Idempotency-Key': idempotencyKey },
    }));
}

/** ROBOT-022 — STOPPED/ERROR → IDLE 명시적 복구 (점검모드 토글 우회 대체). */
export function recoverRobot(robotId: string, idempotencyKey: string, reason?: string) {
  return unwrap(http.post(`/robots/${robotId}/recover`, {
    confirmText: 'RECOVER_ROBOT', reason,
  }, {
    headers: { 'Idempotency-Key': idempotencyKey },
  }));
}

/**
 * Dev/QA — admin 전용 강제 상태 변경. operation_status + connection_status 를 한 번에 설정.
 * ERROR + DISCONNECTED 등 정상 흐름으로 만들기 어려운 데모 조합용.
 */
export function setDevStatus(robotId: string, operationStatus: string, connectionStatus: boolean) {
  return unwrap(http.patch(`/admin/robots/${robotId}/dev/status`, {
    operationStatus, connectionStatus,
  }));
}

export function setFreeDrive(robotId: string, active: boolean, idempotencyKey: string) {
  return unwrap(http.post(`/robots/${robotId}/free-drive/${active ? 'enable' : 'disable'}`, {
    confirmText: active ? 'ENABLE_FREE_DRIVE' : 'DISABLE_FREE_DRIVE',
  }, {
    headers: { 'Idempotency-Key': idempotencyKey },
  }));
}

export interface FreeDriveStatus {
  robotId: string;
  supported: boolean;
  freeDriveActive: boolean;
  startedAt?: string;
  startedBy?: string;
  startedByName?: string;
  expiresAt?: string;
  remainingSeconds?: number;
}

export function getFreeDriveStatus(robotId: string) {
  return unwrap<FreeDriveStatus>(http.get(`/robots/${robotId}/free-drive`));
}

// saveWaypoint 함수는 제거됨 (2026-05-14). 신규 코드는 `lib/api/waypoint.ts` 의 createWaypoint 를 직접 사용한다.

export interface SimulatedRobotPayload {
  groupId: string;
  robotModelId: string;
  name: string;
  serialNumber: string;
  firmwareVersion?: string;
}

export function createSimulatedRobot(payload: SimulatedRobotPayload) {
  return unwrap(http.post('/admin/robots/simulated', {
    groupId: payload.groupId,
    robotModelId: payload.robotModelId,
    name: payload.name,
    serialNumber: payload.serialNumber,
    firmwareVersion: payload.firmwareVersion ?? null,
  }));
}

/** ROBOT-010 실 로봇 등록. mqttTopic·firmware 등은 등록 후 상세에서 채워도 됨. */
export interface RealRobotPayload {
  groupId: string;
  robotModelId: string;
  name: string;
  serialNumber: string;
  mqttTopic?: string;
  firmwareVersion?: string;
  installedAt?: string;
  lastMaintenanceAt?: string;
}

export function createRealRobot(payload: RealRobotPayload) {
  const mqttTopic = payload.mqttTopic?.trim();
  return unwrap(http.post('/admin/robots', {
    groupId: payload.groupId,
    robotModelId: payload.robotModelId,
    name: payload.name,
    serialNumber: payload.serialNumber,
    mqttTopic: mqttTopic ? mqttTopic : null,
    firmwareVersion: payload.firmwareVersion ?? null,
    installedAt: payload.installedAt ?? null,
    lastMaintenanceAt: payload.lastMaintenanceAt ?? null,
  }));
}

export function deleteRobot(robotId: string, reason: string, idempotencyKey: string) {
  return unwrap(http.delete(`/robots/${robotId}`, {
    data: { confirmText: 'DELETE_ROBOT', reason },
    headers: { 'Idempotency-Key': idempotencyKey },
  }));
}

/**
 * Admin 마스터 수정 (PATCH-like) — null/미전송 필드는 미변경.
 * groupId 만 보내면 그룹 할당만 변경 가능. RUNNING 로봇은 backend 가 거부.
 */
export function updateAdminRobot(robotId: string, payload: {
  groupId?: string | null;
  robotModelId?: string | null;
  serialNumber?: string;
  name?: string;
  mqttTopic?: string;
  firmwareVersion?: string;
}) {
  return unwrap(http.put(`/admin/robots/${robotId}`, payload));
}
