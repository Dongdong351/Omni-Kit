import { http, unwrap } from '../http';
import type { DashboardSummary, RobotSummary } from './domain';

interface BackendDashboard {
  selectedRobotId?: string;
  robots: {
    robotId: string;
    name: string;
    robotModelId?: string;
    modelName?: string;
    connectionStatus?: string;
    operationStatus?: string;
  }[];
  currentRobotStatus?: {
    robotId: string;
    connectionStatus?: string;
    operationStatus?: string;
    currentExecutionId?: string;
    updatedAt?: string;
  };
  currentExecution?: {
    executionId: string;
    robotId?: string;
    recipeId?: string;
    status?: string;
  };
  recentLogs?: unknown[];
  recentAlerts?: unknown[];
}

function mapDashboard(d: BackendDashboard): DashboardSummary {
  const robots: RobotSummary[] = d.robots.map((row) => ({
    robotId: row.robotId,
    name: row.name,
    serialNumber: '',
    modelName: row.modelName ?? '',
    connectionMode: 'SIMULATED' as const,
    operationStatus: (row.operationStatus ?? 'IDLE') as RobotSummary['operationStatus'],
    mqttStatus: row.connectionStatus === 'CONNECTED' ? 'ONLINE' : 'OFFLINE',
  }));

  return {
    totalRobots: robots.length,
    runningRobots: robots.filter((r) => r.operationStatus === 'RUNNING').length,
    activeJobs: d.currentExecution?.status === 'RUNNING' ? 1 : 0,
    unreadAlerts: 0,
    robots,
  };
}

export function getDashboard(selectedRobotId?: string) {
  return unwrap<BackendDashboard>(http.get('/dashboard/summary', {
    params: selectedRobotId != null ? { selectedRobotId } : undefined,
  })).then(mapDashboard);
}
