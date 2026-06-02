import { http, unwrap } from '../http';

export interface RobotSummary {
  robotId: string;
  name: string;
  serialNumber: string;
  modelName: string;
  connectionMode: 'REAL' | 'SIMULATED';
  operationStatus: 'IDLE' | 'RUNNING' | 'PAUSED' | 'STOPPED' | 'ERROR' | 'MAINTENANCE' | 'FAULT';
  mqttStatus?: string;
  groupId?: string;
}

interface BackendRobotSummary {
  robotId: number;
  groupId?: number;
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
    robotId: String(r.robotId),
    name: r.name,
    serialNumber: r.serialNumber,
    modelName: r.model?.modelName ?? '',
    connectionMode: r.mqttTopic ? 'REAL' : 'SIMULATED',
    operationStatus: (r.operationStatus ?? 'IDLE') as RobotSummary['operationStatus'],
    mqttStatus: r.connectionStatus === 'CONNECTED' ? 'ONLINE' : 'OFFLINE',
    groupId: r.groupId != null ? String(r.groupId) : undefined,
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
    robotIds: robotIds.map(Number),
    reason,
    confirmText: 'STOP_SELECTED_ROBOTS',
  }, {
    headers: { 'Idempotency-Key': idempotencyKey },
  }));
}
