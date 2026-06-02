import { expect, type APIRequestContext, type Page } from '@playwright/test';
import { approveClientDevice, storedAuth, type E2eUser } from './e2eApi';
import { addVirtualAuthenticator } from './webauthn';

export async function signInWithApprovedUser(page: Page, request: APIRequestContext, user: E2eUser) {
  await addVirtualAuthenticator(page);
  await page.goto('/login');

  await passwordLogin(page, user);
  await expect(page).toHaveURL(/\/pending-approval$/);
  await expect(page.getByRole('heading', { name: '관리자 승인 대기 중' })).toBeVisible();

  await page.getByRole('button', { name: '등록' }).click();
  await expect(page.getByText('승인 대기')).toBeVisible();

  const pendingAuth = await storedAuth(page);
  expect(pendingAuth?.device?.id, 'registered device id').toBeTruthy();

  await approveClientDevice(request, pendingAuth!.device!.id);
  await page.getByRole('button', { name: '상태 새로고침' }).click();

  await expect(page).toHaveURL(/\/profile$/);
  await expect(page.getByDisplayValue(user.username)).toBeVisible();
  await expect(page.getByText('사용 가능')).toBeVisible();

  await logout(page);
  await passwordLogin(page, user);
  await expect(page).toHaveURL(/\/profile$/);
  await expect(page.getByDisplayValue(user.username)).toBeVisible();
}

export async function passwordLogin(page: Page, user: E2eUser) {
  await page.getByLabel('로그인 ID').fill(user.username);
  await page.getByLabel('비밀번호').fill(user.password);
  await page.getByRole('button', { name: '로그인' }).click();
}

export async function logout(page: Page) {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/profile');
  await page.getByRole('button', { name: /로그아웃/ }).click();
  await expect(page).toHaveURL(/\/login$/);
}
