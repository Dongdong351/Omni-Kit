import { expect, test } from '@playwright/test';
import { signInWithApprovedUser } from './helpers/authFlow';
import { e2eUser, mobileState, prepareSeedWorker } from './helpers/e2eApi';

test.describe('WebAuthn approval and mobile worker flow', () => {
  test.beforeEach(async ({ request }) => {
    await prepareSeedWorker(request);
  });

  test('registers a worker device, approves it, signs in with WebAuthn, and opens the mobile workspace', async ({ page, request }) => {
    await signInWithApprovedUser(page, request, e2eUser);

    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto('/mobile');

    await expect(page.getByRole('heading', { name: '로봇' })).toBeVisible();
    await expect(page.getByRole('heading', { name: '작업' })).toBeVisible();
    await expect(page.getByRole('heading', { name: '알림' })).toBeVisible();
    await expect(page.getByRole('button', { name: '비상정지' })).toBeVisible();
  });

  test('starts and completes a mobile task, then stops the worker robot execution', async ({ page, request }) => {
    await signInWithApprovedUser(page, request, e2eUser);
    const initialState = await mobileState(request);
    expect(initialState.pendingTasks).toBeGreaterThanOrEqual(1);
    expect(initialState.runningExecutions).toBeGreaterThanOrEqual(1);

    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto('/mobile');

    await page.getByTitle('작업 시작').first().click();
    await expect(page.getByText('작업을 시작했습니다.')).toBeVisible();
    await expect.poll(async () => (await mobileState(request)).inProgressTasks).toBeGreaterThanOrEqual(1);

    await page.getByTitle('작업 완료').first().click();
    await expect(page.getByText('작업을 완료했습니다.')).toBeVisible();
    await expect.poll(async () => (await mobileState(request)).doneTasks).toBeGreaterThanOrEqual(1);

    await page.getByRole('button', { name: '비상정지' }).click();
    await expect(page.getByText(/비상정지 요청 완료/)).toBeVisible();
    await expect.poll(async () => (await mobileState(request)).runningExecutions).toBe(0);
    await expect.poll(async () => (await mobileState(request)).stoppedExecutions).toBeGreaterThanOrEqual(1);
  });
});
