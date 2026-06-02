import { http, unwrap } from '../http';
import type { ExecutionSummary } from './domain';

interface BackendExecutionSummary {
  executionId: string;
  robotId: string;
  robotName: string;
  recipeId: string;
  recipeName: string;
  status: string;
  repeatCount?: number;
  startedAt: string;
  endedAt?: string;
}

export interface StepLog {
  stepLogId: string;
  title: string;
  severity: string;
  content?: string;
  createdAt: string;
}

interface BackendExecutionDetail extends BackendExecutionSummary {
  triggeredBy?: string;
  resultMessage?: string;
  stepLogs?: StepLog[];
}

function mapExecution(e: BackendExecutionSummary | BackendExecutionDetail): ExecutionSummary {
  return {
    executionId: e.executionId,
    robotId: e.robotId,
    recipeName: e.recipeName,
    robotName: e.robotName,
    status: e.status as ExecutionSummary['status'],
    startedAt: e.startedAt,
    endedAt: e.endedAt,
    triggeredBy: 'triggeredBy' in e ? String((e as BackendExecutionDetail).triggeredBy ?? '') : '',
  };
}

export function getExecutions() {
  return unwrap<{ items: BackendExecutionSummary[] }>(http.get('/executions'))
    .then((data) => data.items.map(mapExecution));
}

export function getExecution(executionId: string) {
  return unwrap<BackendExecutionDetail>(http.get(`/executions/${executionId}`))
    .then(mapExecution);
}

export function getExecutionDetail(executionId: string) {
  return unwrap<BackendExecutionDetail>(http.get(`/executions/${executionId}`))
    .then((raw) => ({ summary: mapExecution(raw), stepLogs: raw.stepLogs ?? [] }));
}
