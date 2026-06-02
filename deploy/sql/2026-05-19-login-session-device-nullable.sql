-- Password/MFA-only sessions have no WebAuthn device yet.
-- Keep existing WebAuthn sessions linked to device, but allow access-only rows
-- so admin session management can show all currently logged-in site users.
ALTER TABLE login_session
  ALTER COLUMN device_id DROP NOT NULL;
