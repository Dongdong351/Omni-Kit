# Playwright E2E

1-F E2E tests cover the browser-only parts that unit tests cannot validate:

- WebAuthn device registration with a Chromium virtual authenticator
- Admin approval refresh from `PENDING_APPROVAL` to `ACTIVE`
- WebAuthn re-login with the approved credential
- Mobile worker workspace smoke check for robot, task, alert, and emergency stop controls
- Mobile task start/complete and emergency stop with `/api/e2e/users/{username}/mobile-state` backend state assertions
- Admin TOTP setup with generated authenticator codes, then MFA login
- Worker WEB notification channel registration, manager announcement send, and mobile alert acknowledgement

## Run

Start the backend with seed and E2E support enabled:

```powershell
$env:OMNIKIT_SEED_ENABLED='true'
$env:OMNIKIT_E2E_ENABLED='true'
$env:OMNIKIT_E2E_TOKEN='local-e2e-token'
docker compose up -d --build backend
```

Then run:

```powershell
$env:E2E_TOKEN='local-e2e-token'
npm run test:e2e
```

Optional variables:

- `E2E_BASE_URL`: frontend URL, default `http://localhost:5173`
- `E2E_BACKEND_URL`: backend URL, default `http://localhost:8080`
- `E2E_TOKEN`: required token sent to `/api/e2e`, must match backend `OMNIKIT_E2E_TOKEN`
- `E2E_USERNAME`, `E2E_EMAIL`, `E2E_PASSWORD`: seed worker override
- `E2E_MANAGER_USERNAME`, `E2E_MANAGER_EMAIL`, `E2E_MANAGER_PASSWORD`: seed manager override
- `E2E_ADMIN_USERNAME`, `E2E_ADMIN_EMAIL`, `E2E_ADMIN_PASSWORD`: seed admin override

`/api/e2e` is disabled unless `OMNIKIT_E2E_ENABLED=true`. When enabled, backend startup fails if `OMNIKIT_E2E_TOKEN` is blank. After the run, set `OMNIKIT_E2E_ENABLED=false` or unset it before restarting the backend.
