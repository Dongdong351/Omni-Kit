import { http, unwrap } from '../http';

export interface JobRecipe {
  recipeId: string;
  name: string;
  description?: string;
  status: 'DRAFT' | 'PUBLISHED' | 'READY' | 'ARCHIVED';
}

interface BackendJobSummary {
  recipeId: string;
  name: string;
  description?: string;
  status: 'DRAFT' | 'PUBLISHED' | 'ARCHIVED';
  createdAt?: string;
}

function toJobRecipe(j: BackendJobSummary): JobRecipe {
  return {
    recipeId: String(j.recipeId),
    name: j.name,
    description: j.description,
    status: j.status === 'PUBLISHED' ? 'READY' : j.status,
  };
}

export function getJobs(): Promise<JobRecipe[]> {
  return unwrap<{ items: BackendJobSummary[] }>(http.get('/recipes'))
    .then((data) => data.items.map(toJobRecipe));
}

export function runJob(payload: { recipeId: string; robotId: string; repeatCount?: number }, idempotencyKey: string) {
  const { recipeId, robotId, repeatCount = 1 } = payload;
  return unwrap(http.post(`/recipes/${recipeId}/execute`, {
    robotId: Number(robotId),
    repeatCount,
  }, { headers: { 'Idempotency-Key': idempotencyKey } }));
}
