import { http, unwrap } from '../http';
import type { JobRecipe, JobStep, RobotRecipe } from './domain';
import { shouldUseLocalSeedData } from '../../pages/pageData';

// 시드 데이터 제거 후 — localStorage 의 jobs 캐시는 빈 배열로 시작한다.
const LS_JOBS_KEY = 'omni-kit.dev.jobs';
type RecipeTypeChoice = 'move' | 'pickNplace';

function loadLocalJobs(): JobRecipe[] | null {
  try {
    const raw = window.localStorage.getItem(LS_JOBS_KEY);
    return raw ? (JSON.parse(raw) as JobRecipe[]) : null;
  } catch {
    return null;
  }
}

function saveLocalJobs(jobs: JobRecipe[]) {
  try { window.localStorage.setItem(LS_JOBS_KEY, JSON.stringify(jobs)); } catch { /* quota */ }
}

function readLocalJobs(): JobRecipe[] {
  const stored = loadLocalJobs();
  if (stored !== null) return stored;
  saveLocalJobs([]);
  return [];
}

// ── Backend types ──────────────────────────────────────────────────────────────

interface BackendJobStep {
  // backend 가 Snowflake Long ID 를 String 으로 직렬화 (JS Number 정밀도 손실 방지).
  stepId: string;
  stepOrder: number;
  name: string;
  actionType: string;
  motionType?: string;
  // ERD 정합화 (2026-05-14, 정책 step-C) — motor1~motor6 제거, waypoint FK 기반.
  waypointId?: string;
  // 응답 편의 inline snapshot — 백엔드 JobStepDto 가 join 결과를 함께 내려준다.
  waypointName?: string;
  posX?: number;
  posY?: number;
  posZ?: number;
  rotX?: number;
  rotY?: number;
  rotZ?: number;
}

interface BackendJobSummary {
  // backend 가 Snowflake Long ID 를 String 으로 직렬화 (JS Number 정밀도 손실 방지).
  recipeId: string;
  name: string;
  description?: string;
  status: 'DRAFT' | 'PUBLISHED' | 'ARCHIVED';
  editorMode: string;
  recipeType?: string;
  motionType?: 'MOVEL' | 'MOVEJ';
  approachOffsetZ?: number;
  gripWidth?: number;
  releaseWidth?: number;
  gripForce?: number;
  home?: string;
  source?: string;
  target?: string;
  createdAt: string;
}

interface BackendJobDetail extends BackendJobSummary {
  steps: BackendJobStep[];
}

// ── Mappers ────────────────────────────────────────────────────────────────────

function mapActionType(actionType: string): JobStep['stepType'] {
  const t = (actionType ?? '').toUpperCase();
  if (t === 'PICK') return 'PICK';
  if (t === 'PLACE') return 'PLACE';
  if (t === 'HOME' || t === 'MOVE_HOME') return 'HOME';
  if (t === 'GRIPPER' || t.startsWith('GRIP_')) return 'GRIPPER';
  return 'MOVE';
}

function toJobStep(s: BackendJobStep): JobStep {
  const actionType = (s.actionType ?? '').toUpperCase();
  const gripAction = actionType === 'GRIP_OPEN'
    ? 'OPEN'
    : actionType === 'GRIP_CLOSE'
      ? 'CLOSE'
      : actionType === 'GRIP_HOLD'
        ? 'HOLD'
        : null;

  return {
    stepId: s.stepId,
    stepType: mapActionType(s.actionType),
    name: s.name,
    order: s.stepOrder,
    paramsJson: {
      command: s.actionType,
      motionType: s.motionType ?? null,
      waypointId: s.waypointId ?? null,
      waypointName: s.waypointName ?? null,
      x: s.posX ?? 0,
      y: s.posY ?? 0,
      z: s.posZ ?? 0,
      rx: s.rotX ?? 0,
      ry: s.rotY ?? 0,
      rz: s.rotZ ?? 0,
      gripAction,
    },
  };
}

function toJobRecipe(j: BackendJobDetail): JobRecipe {
  return {
    recipeId: String(j.recipeId),
    name: j.name,
    description: j.description,
    status: j.status === 'PUBLISHED' ? 'READY' : (j.status as 'DRAFT' | 'ARCHIVED'),
    editorMode: 'SEQUENTIAL',
    steps: (j.steps ?? []).map(toJobStep),
    recipeType: j.recipeType,
    motionType: j.motionType,
    approachOffsetZ: j.approachOffsetZ,
    gripWidth: j.gripWidth,
    releaseWidth: j.releaseWidth,
    gripForce: j.gripForce,
    home: j.home ?? undefined,
    source: j.source ?? undefined,
    target: j.target ?? undefined,
    updatedAt: j.createdAt,
  };
}

function toJobRecipeSummary(j: BackendJobSummary): JobRecipe {
  return {
    recipeId: String(j.recipeId),
    name: j.name,
    description: j.description,
    status: j.status === 'PUBLISHED' ? 'READY' : (j.status as 'DRAFT' | 'ARCHIVED'),
    editorMode: 'SEQUENTIAL',
    steps: [],
    recipeType: j.recipeType,
    motionType: j.motionType,
    approachOffsetZ: j.approachOffsetZ,
    gripWidth: j.gripWidth,
    releaseWidth: j.releaseWidth,
    gripForce: j.gripForce,
    home: j.home ?? undefined,
    source: j.source ?? undefined,
    target: j.target ?? undefined,
    updatedAt: j.createdAt,
  };
}

function waypointIdFromStep(step?: JobStep) {
  const value = step?.paramsJson.waypointId;
  return value === null || value === undefined || value === '' ? undefined : String(value);
}

function firstStep(steps: JobStep[] | undefined, type: JobStep['stepType']) {
  return (steps ?? []).find((step) => step.stepType === type);
}

function normalizeRecipeType(value?: string): RecipeTypeChoice {
  const normalized = (value ?? '').replace(/[\s_-]/g, '').toLowerCase();
  if (normalized === 'move') return 'move';
  return 'pickNplace';
}

function directWaypointId(value?: string) {
  return value === null || value === undefined || value === '' ? undefined : String(value);
}

function toRecipePayload(payload: Partial<JobRecipe>) {
  const steps = payload.steps ?? [];
  const recipeType = normalizeRecipeType(payload.recipeType);
  const source = directWaypointId(payload.source) ?? waypointIdFromStep(firstStep(steps, 'PICK'));
  const home = directWaypointId(payload.home) ?? waypointIdFromStep(firstStep(steps, 'HOME'));
  const target = directWaypointId(payload.target)
    ?? waypointIdFromStep(firstStep(steps, recipeType === 'move' ? 'MOVE' : 'PLACE'))
    ?? waypointIdFromStep(firstStep(steps, 'PLACE'));
  const motionType = payload.motionType
    ?? (steps.map((step) => step.paramsJson.motionType).find(Boolean) as 'MOVEL' | 'MOVEJ' | undefined)
    ?? 'MOVEL';

  const common = {
    name: payload.name ?? '',
    description: payload.description ?? '',
    editorMode: 'SEQUENTIAL',
    smartskill: Boolean(payload.smartSkill),
    recipeType,
  };

  if (recipeType === 'move') {
    return {
      ...common,
      motionType,
      approachOffsetZ: undefined,
      gripWidth: undefined,
      releaseWidth: undefined,
      gripForce: undefined,
      home: undefined,
      source: undefined,
      target,
    };
  }

  return {
    ...common,
    motionType: undefined,
    approachOffsetZ: payload.approachOffsetZ,
    gripWidth: payload.gripWidth,
    releaseWidth: payload.releaseWidth,
    gripForce: payload.gripForce,
    home,
    source,
    target,
  };
}

// ── API ────────────────────────────────────────────────────────────────────────

export function getJobs(): Promise<JobRecipe[]> {
  if (shouldUseLocalSeedData()) return Promise.resolve(readLocalJobs());
  return unwrap<{ items: BackendJobSummary[] }>(http.get('/recipes'))
    .then((data) => data.items.map(toJobRecipeSummary));
}

export function getJob(recipeId: string) {
  return unwrap<BackendJobDetail>(http.get(`/recipes/${recipeId}`))
    .then(toJobRecipe);
}

export function saveJob(payload: Partial<JobRecipe>): Promise<JobRecipe> {
  if (shouldUseLocalSeedData()) {
    const normalized = toRecipePayload(payload);
    const next: JobRecipe = {
      recipeId: `recipe-${Date.now()}`,
      name: normalized.name || '새 작업',
      description: normalized.description,
      status: payload.status ?? 'READY',
      editorMode: 'SEQUENTIAL',
      steps: payload.steps ?? [],
      recipeType: normalized.recipeType,
      motionType: normalized.motionType,
      approachOffsetZ: normalized.approachOffsetZ,
      gripWidth: normalized.gripWidth,
      releaseWidth: normalized.releaseWidth,
      gripForce: normalized.gripForce,
      home: normalized.home,
      source: normalized.source,
      target: normalized.target,
      updatedAt: new Date().toISOString(),
    };
    const current = readLocalJobs();
    saveLocalJobs([next, ...current]);
    return Promise.resolve(next);
  }
  return unwrap<BackendJobDetail>(http.post('/recipes', toRecipePayload(payload)))
    .then(toJobRecipe);
}

export function updateJob(recipeId: string, payload: Partial<JobRecipe>): Promise<JobRecipe> {
  if (shouldUseLocalSeedData()) {
    const normalized = toRecipePayload(payload);
    const next: JobRecipe = {
      recipeId,
      name: normalized.name,
      description: normalized.description,
      status: payload.status ?? 'READY',
      editorMode: 'SEQUENTIAL',
      steps: payload.steps ?? [],
      recipeType: normalized.recipeType,
      motionType: normalized.motionType,
      approachOffsetZ: normalized.approachOffsetZ,
      gripWidth: normalized.gripWidth,
      releaseWidth: normalized.releaseWidth,
      gripForce: normalized.gripForce,
      home: normalized.home,
      source: normalized.source,
      target: normalized.target,
      smartSkill: payload.smartSkill,
      updatedAt: new Date().toISOString(),
    };
    const current = readLocalJobs();
    const idx = current.findIndex((j) => j.recipeId === recipeId);
    const updated = idx >= 0 ? current.map((j, i) => (i === idx ? next : j)) : [next, ...current];
    saveLocalJobs(updated);
    return Promise.resolve(next);
  }
  return unwrap<BackendJobDetail>(http.put(`/recipes/${recipeId}`, toRecipePayload(payload)))
    .then(toJobRecipe);
}

export function deleteJob(recipeId: string) {
  if (shouldUseLocalSeedData()) {
    const current = readLocalJobs();
    saveLocalJobs(current.filter((j) => j.recipeId !== recipeId));
    return Promise.resolve(undefined);
  }
  return unwrap(http.delete(`/recipes/${recipeId}`));
}

export function validateJob(recipeId: string, robotId?: string) {
  if (!robotId) return Promise.resolve(null);
  return unwrap(http.post(`/recipes/${recipeId}/validate`, { robotId }));
}

export function runJob(payload: { recipeId: string; robotId: string; repeatCount: number }, idempotencyKey: string) {
  const { recipeId, robotId, repeatCount } = payload;
  return unwrap(http.post(`/recipes/${recipeId}/execute`, {
    robotId,
    repeatCount,
  }, { headers: { 'Idempotency-Key': idempotencyKey } }));
}

export function batchRunJobs(payload: { recipeId: string; robotIds: string[]; repeatCount: number }, idempotencyKey: string) {
  const { recipeId, robotIds, repeatCount } = payload;
  return unwrap(http.post(`/recipes/${recipeId}/execute/batch`, {
    robotIds,
    repeatCount,
    confirmText: 'EXECUTE_SELECTED_ROBOTS',
  }, { headers: { 'Idempotency-Key': idempotencyKey } }));
}

interface BackendRobotRecipe {
  // backend 가 Snowflake Long ID 를 String 으로 직렬화 (JS Number 정밀도 손실 방지).
  robotRecipeId: string;
  robotId: string;
  recipeId: string;
  userId?: string;
  createdAt?: string;
}

function mapRobotRecipe(rr: BackendRobotRecipe): RobotRecipe {
  return {
    robotRecipeId: rr.robotRecipeId,
    robotId: rr.robotId,
    recipeId: rr.recipeId,
    userId: rr.userId,
    createdAt: rr.createdAt,
  };
}

export function getRobotRecipes() {
  return unwrap<BackendRobotRecipe[]>(http.get('/robot-recipes')).then((items) => items.map(mapRobotRecipe));
}

export function assignRobotRecipe(payload: { robotId: string; recipeId: string }) {
  return unwrap<BackendRobotRecipe>(http.post('/robot-recipes', {
    robotId: payload.robotId,
    recipeId: payload.recipeId,
  })).then(mapRobotRecipe);
}
