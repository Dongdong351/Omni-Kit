import { expect, type APIRequestContext, type Page } from '@playwright/test';
import type { AuthState } from '../../src/features/auth/types/auth';

export const backendURL = process.env.E2E_BACKEND_URL ?? 'http://localhost:8080';
export const e2eUser = {
  username: process.env.E2E_USERNAME ?? 'seed_worker_pack_1',
  email: process.env.E2E_EMAIL ?? 'seed.worker.pack1@omnikit.local',
  password: process.env.E2E_PASSWORD ?? 'OmniKit123!',
};
export const e2eUsers = {
  worker: e2eUser,
  manager: {
    username: process.env.E2E_MANAGER_USERNAME ?? 'seed_manager_pack',
    email: process.env.E2E_MANAGER_EMAIL ?? 'seed.manager.pack@omnikit.local',
    password: process.env.E2E_MANAGER_PASSWORD ?? 'OmniKit123!',
  },
  admin: {
    username: process.env.E2E_ADMIN_USERNAME ?? 'seed_admin',
    email: process.env.E2E_ADMIN_EMAIL ?? 'seed.admin@omnikit.local',
    password: process.env.E2E_ADMIN_PASSWORD ?? 'OmniKit123!',
  },
};

export type E2eUser = typeof e2eUser;

interface ApiEnvelope<T> {
  success: boolean;
  data: T;
  error: { code: string; message: string } | null;
}

export interface MobileState {
  userId: string;
  siteId: string;
  pendingTasks: number;
  inProgressTasks: number;
  doneTasks: number;
  runningExecutions: number;
  stoppedExecutions: number;
  connectedRobots: number;
}

export async function prepareSeedWorker(request: APIRequestContext) {
  await seedLocalData(request);
  await resetUserDevices(request, e2eUser.username);
}

export async function seedLocalData(request: APIRequestContext) {
  await e2eRequest(request, 'POST', '/api/e2e/seed');
}

export async function resetUserDevices(request: APIRequestContext, username: string) {
  await e2eRequest(request, 'DELETE', `/api/e2e/users/${encodeURIComponent(username)}/devices`);
}

export async function resetUserMfa(request: APIRequestContext, username: string) {
  await e2eRequest(request, 'DELETE', `/api/e2e/users/${encodeURIComponent(username)}/mfa`);
}

export async function resetUserNotificationChannels(request: APIRequestContext, username: string) {
  await e2eRequest(request, 'DELETE', `/api/e2e/users/${encodeURIComponent(username)}/notification-channels`);
}

export async function approveClientDevice(request: APIRequestContext, clientDeviceId: string) {
  await e2eRequest(request, 'POST', `/api/e2e/client-devices/${clientDeviceId}/approve`);
}

export async function mobileState(request: APIRequestContext, username = e2eUser.username) {
  return e2eRequest<MobileState>(request, 'GET', `/api/e2e/users/${encodeURIComponent(username)}/mobile-state`);
}

export async function storedAuth(page: Page) {
  return page.evaluate<AuthState | null>(() => {
    const raw = window.localStorage.getItem('omni-kit.auth');
    return raw ? JSON.parse(raw) as AuthState : null;
  });
}

async function e2eRequest<T>(request: APIRequestContext, method: 'DELETE' | 'GET' | 'POST', path: string) {
  const token = requiredE2eToken();
  const response = await request.fetch(`${backendURL}${path}`, {
    method,
    headers: { 'X-E2E-Token': token },
  });
  const body = await response.json() as ApiEnvelope<T>;
  expect(response.ok(), body.error?.message ?? `${method} ${path} failed`).toBeTruthy();
  expect(body.success, body.error?.message ?? `${method} ${path} was not successful`).toBeTruthy();
  return body.data;
}

function requiredE2eToken() {
  const token = process.env.E2E_TOKEN?.trim();
  expect(token, 'E2E_TOKEN must be set and match backend OMNIKIT_E2E_TOKEN').toBeTruthy();
  return token ?? '';
}
