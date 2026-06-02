import { expect, test } from '@playwright/test';
import { logout, passwordLogin, signInWithApprovedUser } from './helpers/authFlow';
import {
  e2eUsers,
  resetUserDevices,
  resetUserMfa,
  resetUserNotificationChannels,
  seedLocalData,
} from './helpers/e2eApi';
import { totp } from './helpers/totp';

test.describe('MFA and notification channel journeys', () => {
  test.beforeEach(async ({ request }) => {
    await seedLocalData(request);
    await resetUserDevices(request, e2eUsers.admin.username);
    await resetUserMfa(request, e2eUsers.admin.username);
    await resetUserDevices(request, e2eUsers.manager.username);
    await resetUserDevices(request, e2eUsers.worker.username);
    await resetUserNotificationChannels(request, e2eUsers.worker.username);
  });

  test('sets up TOTP with an authenticator secret and uses it during admin login', async ({ page, request }) => {
    await signInWithApprovedUser(page, request, e2eUsers.admin);

    await page.goto('/admin/mfa');
    await expect(page.getByRole('heading', { name: '관리자 MFA' })).toBeVisible();
    await page.getByRole('button', { name: '등록 시작' }).click();

    const secret = await page.getByLabel('Secret').inputValue();
    const otpauthUri = await page.getByLabel('OTP URI').inputValue();
    expect(secret, 'TOTP secret').toBeTruthy();
    expect(otpauthUri).toContain(`secret=${secret}`);

    await page.getByLabel('6자리 코드').fill(await totp(secret));
    await page.getByRole('button', { name: '검증 + 등록' }).click();

    await expect(page.getByText('Authenticator app')).toBeVisible();
    await expect(page.getByText('활성')).toBeVisible();

    await logout(page);
    await passwordLogin(page, e2eUsers.admin);
    await expect(page.getByText('관리자 MFA 인증이 필요합니다.')).toBeVisible();

    await page.getByLabel('TOTP 코드').fill(await totp(secret, 1));
    await page.getByRole('button', { name: 'MFA 확인' }).click();

    await expect(page).toHaveURL(/\/profile$/);
    await expect(page.getByDisplayValue(e2eUsers.admin.username)).toBeVisible();
  });

  test('registers a WEB notification channel, sends an announcement, and acknowledges it on mobile', async ({ page, request }) => {
    const channelTarget = `web-e2e-${Date.now()}`;
    const announcementTitle = `E2E 모바일 공지 ${Date.now()}`;

    await signInWithApprovedUser(page, request, e2eUsers.worker);
    await page.goto('/profile');
    await expect(page.getByRole('heading', { name: '알림 채널' })).toBeVisible();

    await page.getByLabel('유형').selectOption('WEB');
    await page.getByLabel('대상').fill(channelTarget);
    await page.getByLabel('표시명').fill('E2E WEB');
    await page.getByLabel('최소 등급').selectOption('LOW');
    await page.getByRole('button', { name: '등록' }).click();

    await expect(page.getByText('E2E WEB')).toBeVisible();
    await expect(page.getByText(`WEB · ${channelTarget}`)).toBeVisible();
    await expect(page.getByText('활성')).toBeVisible();

    await logout(page);
    await signInWithApprovedUser(page, request, e2eUsers.manager);
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto('/mobile');
    await expect(page.getByRole('heading', { name: '공지' })).toBeVisible();

    await page.getByRole('button', { name: '공지 발송' }).click();
    await page.getByLabel('중요도').selectOption('LOW');
    await page.getByLabel('제목').fill(announcementTitle);
    await page.getByLabel('내용').fill('모바일 알림 확인 E2E 공지입니다.');
    await page.getByRole('button', { name: '발송' }).click();
    await expect(page.getByText(announcementTitle)).toBeVisible();

    await logout(page);
    await passwordLogin(page, e2eUsers.worker);
    await expect(page).toHaveURL(/\/profile$/);

    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto('/mobile');
    const alertItem = page.locator('article').filter({ hasText: announcementTitle }).first();
    await expect(alertItem).toBeVisible();
    await alertItem.getByTitle('알림 확인').click();
    await expect(alertItem.getByText('확인')).toBeVisible();
  });
});
