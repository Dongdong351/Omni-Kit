import { chromium } from 'playwright';

const BASE = 'http://localhost:5173';

async function shot(page, name) {
  await page.screenshot({ path: `e2e-${name}.png` });
  console.log(`  [screenshot] e2e-${name}.png`);
}

async function checkApi(apiCalls, label) {
  const relevant = apiCalls.filter(c => !c.url.includes('auth/me') && !c.url.includes('client-devices'));
  if (relevant.length === 0) {
    console.log(`  ⚠️  ${label}: 데이터 API 호출 없음`);
  } else {
    relevant.forEach(c => {
      const icon = c.status < 400 ? '✓' : '✗';
      console.log(`  ${icon} ${c.status}  ${c.url}`);
      if (c.status >= 400) console.log(`        ${c.body.slice(0, 150)}`);
    });
  }
}

async function main() {
  const browser = await chromium.launch({ headless: true });
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const page = await ctx.newPage();

  const errors = [];
  let apiCalls = [];

  page.on('console', msg => {
    if (msg.type() === 'error') errors.push(msg.text());
  });
  page.on('pageerror', err => errors.push(err.message));
  page.on('response', async resp => {
    const url = resp.url();
    if (url.includes('/api/v1/')) {
      let body = '';
      try { body = await resp.text(); } catch { body = ''; }
      apiCalls.push({ status: resp.status(), url: url.replace('http://localhost:5173', ''), body });
    }
  });

  // ─── 로그인 ──────────────────────────────────────────────
  console.log('\n[1] 로그인');
  await page.goto(`${BASE}/login`);
  await page.waitForLoadState('networkidle');
  await page.fill('#loginUsername', 'EMP001');
  await page.fill('#loginPassword', 'password123');
  await shot(page, '01-login-filled');

  apiCalls = [];
  // wait for login API response explicitly
  const loginDone = page.waitForResponse(r => r.url().includes('/api/v1/auth/login'), { timeout: 10000 }).catch(() => null);
  await page.click('#loginBtn');
  await loginDone;
  // wait for navigation away from /login
  await page.waitForURL(url => !url.includes('/login'), { timeout: 12000 }).catch(() => {});
  await page.waitForLoadState('networkidle');
  await page.waitForTimeout(1500);
  await shot(page, '02-after-login');
  console.log('  URL:', page.url());
  apiCalls.forEach(c => {
    if (!c.url.includes('client-devices')) console.log(`  ${c.status < 400 ? '✓' : '✗'} ${c.status}  ${c.url}`);
  });

  if (page.url().includes('/login') || page.url().includes('/pending-approval')) {
    console.log('  ❌ 로그인 실패 — 종료');
    await browser.close();
    process.exit(1);
  }

  // ─── 대시보드 ─────────────────────────────────────────────
  console.log('\n[2] 대시보드 (/dashboard)');
  apiCalls = [];
  await page.goto(`${BASE}/dashboard`);
  await page.waitForLoadState('networkidle');
  await page.waitForTimeout(1500);
  await shot(page, '03-dashboard');
  await checkApi(apiCalls, '대시보드');

  const bodyText = await page.locator('body').innerText();
  const robotMentions = (bodyText.match(/Robot-\w+/g) || []);
  console.log('  로봇 이름 발견:', [...new Set(robotMentions)].join(', ') || '(없음)');
  console.log('  텍스트 일부:', bodyText.replace(/\s+/g, ' ').slice(0, 200));

  // ─── 실시간 제어 ──────────────────────────────────────────
  console.log('\n[3] 실시간 제어 (/robots/control)');
  apiCalls = [];
  await page.goto(`${BASE}/robots/control`);
  await page.waitForLoadState('networkidle');
  await page.waitForTimeout(1500);
  await shot(page, '04-robot-control');
  await checkApi(apiCalls, '실시간 제어');
  const ctrlText = (await page.locator('body').innerText()).replace(/\s+/g, ' ');
  const robotsInCtrl = (ctrlText.match(/Robot-\w+/g) || []);
  console.log('  로봇 목록:', [...new Set(robotsInCtrl)].join(', ') || '(없음)');
  console.log('  텍스트 일부:', ctrlText.slice(0, 200));

  // ─── 작업 목록 ────────────────────────────────────────────
  console.log('\n[4] 작업 저장/편집 (/jobs)');
  apiCalls = [];
  await page.goto(`${BASE}/jobs`);
  await page.waitForLoadState('networkidle');
  await page.waitForTimeout(1500);
  await shot(page, '05-jobs');
  await checkApi(apiCalls, '작업');
  const jobText = (await page.locator('body').innerText()).replace(/\s+/g, ' ');
  console.log('  텍스트 일부:', jobText.slice(0, 200));

  // ─── 작업 실행 ────────────────────────────────────────────
  console.log('\n[5] 작업 실행 (/jobs/run)');
  apiCalls = [];
  await page.goto(`${BASE}/jobs/run`);
  await page.waitForLoadState('networkidle');
  await page.waitForTimeout(1500);
  await shot(page, '06-jobs-run');
  await checkApi(apiCalls, '작업실행');
  const runText = (await page.locator('body').innerText()).replace(/\s+/g, ' ');
  console.log('  텍스트 일부:', runText.slice(0, 200));

  // ─── 작업 이력 ────────────────────────────────────────────
  console.log('\n[6] 작업 이력 (/executions)');
  apiCalls = [];
  await page.goto(`${BASE}/executions`);
  await page.waitForLoadState('networkidle');
  await page.waitForTimeout(1500);
  await shot(page, '07-executions');
  await checkApi(apiCalls, '이력');
  const execText = (await page.locator('body').innerText()).replace(/\s+/g, ' ');
  console.log('  텍스트 일부:', execText.slice(0, 200));

  // ─── 알림 ─────────────────────────────────────────────────
  console.log('\n[7] 알림/이벤트 (/alerts)');
  apiCalls = [];
  await page.goto(`${BASE}/alerts`);
  await page.waitForLoadState('networkidle');
  await page.waitForTimeout(1500);
  await shot(page, '08-alerts');
  await checkApi(apiCalls, '알림');
  const alertText = (await page.locator('body').innerText()).replace(/\s+/g, ' ');
  console.log('  텍스트 일부:', alertText.slice(0, 200));

  // ─── 사업장 관리 (admin) ──────────────────────────────────
  console.log('\n[8] 사업장 관리 (/admin/site)');
  apiCalls = [];
  await page.goto(`${BASE}/admin/site`);
  await page.waitForLoadState('networkidle');
  await page.waitForTimeout(1500);
  await shot(page, '09-admin-site');
  await checkApi(apiCalls, '사업장관리');
  const siteText = (await page.locator('body').innerText()).replace(/\s+/g, ' ');
  console.log('  텍스트 일부:', siteText.slice(0, 200));

  await browser.close();

  // ─── 최종 보고 ────────────────────────────────────────────
  console.log('\n\n══════════════ 최종 결과 ══════════════');
  if (errors.length) {
    const unique = [...new Set(errors)];
    console.log(`브라우저 오류 ${unique.length}건:`);
    unique.forEach(e => console.log('  ❌', e.slice(0, 120)));
  } else {
    console.log('브라우저 오류: 없음 ✓');
  }
  console.log('\n스크린샷: e2e-01~09.png');
}

main().catch(e => { console.error(e); process.exit(1); });
