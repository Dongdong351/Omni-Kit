-- Omni-Kit PostgreSQL schema
-- 웹_ERD명세서.md 기준 (사이트 기반 권한 모델 반영, B안 미세 최적화 포함)
-- Physical names: snake_case. Logical/DTO names: camelCase (see ERD doc).

CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE EXTENSION IF NOT EXISTS vector;

-- ============================================================================
-- 1. 사용자 + 사이트 (사업장)
-- ============================================================================

CREATE TABLE IF NOT EXISTS users (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  username varchar(50) NOT NULL UNIQUE,
  email varchar(255) NOT NULL UNIQUE,
  password varchar(255) NOT NULL,
  name varchar(100) NOT NULL,
  email_verified_at timestamptz,
  postal_code varchar(20),
  address varchar(255),
  address_detail varchar(255),
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS sites (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  site_name varchar(100) NOT NULL,
  site_code varchar(50) NOT NULL UNIQUE,
  status varchar(20) NOT NULL,
  address varchar(255),
  created_by uuid REFERENCES users(id),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT sites_status_chk CHECK (status IN ('ACTIVE', 'SUSPENDED', 'CLOSED'))
);

CREATE TABLE IF NOT EXISTS worker_groups (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  site_id uuid NOT NULL REFERENCES sites(id) ON DELETE CASCADE,
  name varchar(100) NOT NULL,
  description text,
  created_by uuid NOT NULL REFERENCES users(id),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT worker_groups_site_id_id_uk UNIQUE (site_id, id),
  CONSTRAINT worker_groups_site_name_uk UNIQUE (site_id, name)
);

CREATE TABLE IF NOT EXISTS site_members (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  site_id uuid NOT NULL REFERENCES sites(id) ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  site_role varchar(30) NOT NULL,
  status varchar(20) NOT NULL DEFAULT 'ACTIVE',
  group_id uuid,
  approved_by uuid REFERENCES users(id),
  approved_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT site_members_site_user_uk UNIQUE (site_id, user_id),
  CONSTRAINT site_members_group_site_fk FOREIGN KEY (site_id, group_id) REFERENCES worker_groups(site_id, id) ON DELETE RESTRICT,
  CONSTRAINT site_members_site_role_chk CHECK (site_role IN ('admin', 'manager', 'worker')),
  CONSTRAINT site_members_status_chk CHECK (status IN ('ACTIVE', 'SUSPENDED', 'REJECTED'))
);

CREATE TABLE IF NOT EXISTS user_sessions (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  client_device_id uuid,
  refresh_token_hash varchar(255) NOT NULL UNIQUE,
  device_name varchar(100),
  user_agent varchar(255),
  ip_address varchar(45),
  created_at timestamptz NOT NULL DEFAULT now(),
  last_used_at timestamptz NOT NULL,
  expires_at timestamptz NOT NULL,
  revoked_at timestamptz,
  revoked_by uuid REFERENCES users(id),
  revoke_reason text
);

CREATE TABLE IF NOT EXISTS mfa_factors (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  factor_type varchar(30) NOT NULL,
  secret_encrypted varchar(255),
  webauthn_credential_id varchar(255) UNIQUE,
  display_name varchar(100),
  enabled boolean NOT NULL DEFAULT true,
  last_used_at timestamptz,
  last_used_counter bigint,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT mfa_factors_factor_type_chk CHECK (factor_type IN ('TOTP', 'WEBAUTHN'))
);

CREATE TABLE IF NOT EXISTS mfa_recovery_codes (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  code_hash varchar(255) NOT NULL UNIQUE,
  used_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now()
);

-- ============================================================================
-- 2. 데스크톱 장치 + 사이트 단위 권한
-- ============================================================================

CREATE TABLE IF NOT EXISTS client_devices (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  site_id uuid NOT NULL REFERENCES sites(id) ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users(id),
  install_id varchar(100) NOT NULL,
  -- WebAuthn 기반 하드웨어 결합 (시나리오 B 도입 후)
  webauthn_credential_id varchar(255),
  webauthn_public_key text,
  signature_count bigint NOT NULL DEFAULT 0,
  -- 본인 확인 실패 카운터·임시 잠금 (24h 슬라이딩 윈도우 + 30회 임계값)
  failed_attempt_count bigint NOT NULL DEFAULT 0,
  first_failed_attempt_at timestamptz,
  locked_until timestamptz,
  -- legacy: Tauri 시절 컬럼 (폐기 예정, 신규 등록 시 NULL)
  fingerprint_hash varchar(255),
  device_name varchar(100),
  os_name varchar(100),
  app_version varchar(50),
  agent_version varchar(50),
  stt_engine varchar(50),
  stt_model_version varchar(100),
  -- 운영 메타데이터
  device_type varchar(20) NOT NULL DEFAULT 'DESKTOP',
  status varchar(20) NOT NULL DEFAULT 'PENDING_APPROVAL',
  approved_at timestamptz,
  approved_by uuid REFERENCES users(id),
  blocked_at timestamptz,
  blocked_by uuid REFERENCES users(id),
  last_heartbeat_at timestamptz,
  last_agent_status varchar(30),
  last_stt_status varchar(30),
  last_local_error text,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT client_devices_site_user_fk FOREIGN KEY (site_id, user_id) REFERENCES site_members(site_id, user_id) ON DELETE RESTRICT,
  CONSTRAINT client_devices_status_chk CHECK (status IN ('PENDING_APPROVAL', 'ACTIVE', 'BLOCKED', 'REVOKED')),
  CONSTRAINT client_devices_device_type_chk CHECK (device_type IN ('DESKTOP', 'TABLET', 'PHONE')),
  CONSTRAINT client_devices_site_install_uk UNIQUE (site_id, install_id)
);

-- WebAuthn credentialId 전역 unique (NULL은 허용해 legacy 행과 공존)
CREATE UNIQUE INDEX IF NOT EXISTS client_devices_webauthn_cred_uk
  ON client_devices(webauthn_credential_id)
  WHERE webauthn_credential_id IS NOT NULL;

-- WebAuthn 등록 사용자별 빠른 조회 (인증 시 allowCredentials 조립용)
CREATE INDEX IF NOT EXISTS client_devices_user_webauthn_idx
  ON client_devices(user_id, status)
  WHERE webauthn_credential_id IS NOT NULL;

-- 임시 잠금 만료 배치 (lockedUntil 도달한 단기 잠금 자동 해제용)
CREATE INDEX IF NOT EXISTS client_devices_locked_until_idx
  ON client_devices(locked_until)
  WHERE locked_until IS NOT NULL;

ALTER TABLE user_sessions ADD COLUMN IF NOT EXISTS client_device_id uuid;

ALTER TABLE client_devices ADD COLUMN IF NOT EXISTS approved_at timestamptz;
ALTER TABLE client_devices ADD COLUMN IF NOT EXISTS approved_by uuid;
ALTER TABLE client_devices ADD COLUMN IF NOT EXISTS blocked_at timestamptz;
ALTER TABLE client_devices ADD COLUMN IF NOT EXISTS blocked_by uuid;

UPDATE client_devices
SET approved_at = COALESCE(approved_at, created_at)
WHERE status = 'ACTIVE' AND approved_at IS NULL;

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint WHERE conname = 'user_sessions_client_device_fk'
  ) THEN
    ALTER TABLE user_sessions
      ADD CONSTRAINT user_sessions_client_device_fk FOREIGN KEY (client_device_id) REFERENCES client_devices(id) ON DELETE SET NULL;
  END IF;
END $$;

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint WHERE conname = 'client_devices_approved_by_fk'
  ) THEN
    ALTER TABLE client_devices
      ADD CONSTRAINT client_devices_approved_by_fk FOREIGN KEY (approved_by) REFERENCES users(id) ON DELETE SET NULL;
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint WHERE conname = 'client_devices_blocked_by_fk'
  ) THEN
    ALTER TABLE client_devices
      ADD CONSTRAINT client_devices_blocked_by_fk FOREIGN KEY (blocked_by) REFERENCES users(id) ON DELETE SET NULL;
  END IF;
END $$;

-- 1차 MVP 단순화 (2026-04-28): user_device_permissions, permission_requests 테이블 폐기.
-- 사이트 멤버 가입은 admin이 직접 추가(`POST /api/v1/sites/{siteId}/members`)하는 방식으로 통합.
-- 장치 통제는 client_device_access_policies (BAN/WHITELIST)만 사용.

CREATE TABLE IF NOT EXISTS client_device_access_policies (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid REFERENCES users(id),
  client_device_id uuid REFERENCES client_devices(id) ON DELETE CASCADE,
  fingerprint_hash varchar(255),
  policy_type varchar(20) NOT NULL,
  scope varchar(30) NOT NULL,
  reason text,
  enabled boolean NOT NULL DEFAULT true,
  created_by uuid NOT NULL REFERENCES users(id),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  expires_at timestamptz,
  CONSTRAINT cdap_policy_type_chk CHECK (policy_type IN ('ALLOW', 'BLOCK')),
  CONSTRAINT cdap_scope_chk CHECK (scope IN ('ROBOT_CONTROL', 'LOCAL_STT', 'ADMIN_API'))
);

CREATE TABLE IF NOT EXISTS client_device_access_events (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  client_device_id uuid REFERENCES client_devices(id) ON DELETE SET NULL,
  policy_id uuid REFERENCES client_device_access_policies(id) ON DELETE SET NULL,
  fingerprint_hash varchar(255),
  action varchar(50) NOT NULL,
  result varchar(20) NOT NULL,
  reason text,
  actor_user_id uuid REFERENCES users(id),
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT cdae_action_chk CHECK (action IN ('CHECK', 'ALLOW', 'BLOCK', 'REVOKE', 'UNBLOCK')),
  CONSTRAINT cdae_result_chk CHECK (result IN ('SUCCESS', 'FAILURE', 'BLOCKED'))
);

-- ============================================================================
-- 3. 인증/보안 로그
-- ============================================================================

CREATE TABLE IF NOT EXISTS email_auth_tokens (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  email varchar(255) NOT NULL,
  token_type varchar(30) NOT NULL,
  token_hash varchar(255) NOT NULL UNIQUE,
  expires_at timestamptz NOT NULL,
  used_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  request_ip varchar(45),
  sent_at timestamptz,
  send_status varchar(20) NOT NULL,
  CONSTRAINT eat_token_type_chk CHECK (token_type IN ('EMAIL_VERIFY', 'PASSWORD_RESET')),
  CONSTRAINT eat_send_status_chk CHECK (send_status IN ('PENDING', 'SENT', 'FAILED'))
);

CREATE TABLE IF NOT EXISTS ip_access_rules (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  rule_type varchar(20) NOT NULL,
  ip_cidr varchar(50) NOT NULL,
  scope varchar(30) NOT NULL,
  description text,
  enabled boolean NOT NULL DEFAULT true,
  priority integer NOT NULL DEFAULT 100,
  created_by uuid NOT NULL REFERENCES users(id),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  expires_at timestamptz,
  CONSTRAINT iar_rule_type_chk CHECK (rule_type IN ('ALLOW', 'BLOCK')),
  CONSTRAINT iar_scope_chk CHECK (scope IN ('GLOBAL', 'ADMIN_API', 'ROBOT_CONTROL', 'AUTH'))
);

CREATE TABLE IF NOT EXISTS audit_logs (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  actor_user_id uuid REFERENCES users(id),
  action varchar(100) NOT NULL,
  target_type varchar(50),
  target_id uuid,
  request_ip varchar(45),
  user_agent varchar(255),
  result varchar(20) NOT NULL,
  reason text,
  metadata_json jsonb,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT audit_logs_result_chk CHECK (result IN ('SUCCESS', 'FAILURE', 'BLOCKED'))
);

CREATE TABLE IF NOT EXISTS access_token_denylist (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid REFERENCES users(id) ON DELETE CASCADE,
  token_jti varchar(100) NOT NULL UNIQUE,
  reason varchar(100) NOT NULL,
  expires_at timestamptz NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT atd_reason_chk CHECK (reason IN ('LOGOUT', 'SESSION_REVOKE', 'PASSWORD_RESET', 'SECURITY_INCIDENT'))
);

CREATE TABLE IF NOT EXISTS idempotency_keys (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  idempotency_key varchar(100) NOT NULL,
  user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  scope varchar(50) NOT NULL,
  request_hash varchar(255) NOT NULL,
  response_status integer,
  response_body_hash varchar(255),
  locked_until timestamptz,
  expires_at timestamptz NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  completed_at timestamptz,
  CONSTRAINT idempotency_keys_user_scope_key_uk UNIQUE (user_id, scope, idempotency_key),
  CONSTRAINT idem_scope_chk CHECK (scope IN ('ROBOT_COMMAND', 'GRIPPER_COMMAND', 'ROBOT_STOP', 'JOB_EXECUTE', 'FREE_DRIVE_TOGGLE', 'AGENT_ACCEPT', 'PRESET_RECALL', 'ANNOUNCEMENT_SEND'))
);

-- ============================================================================
-- 4. 로봇 / 모델 / 기능 / Tool / I/O
-- ============================================================================

CREATE TABLE IF NOT EXISTS robot_models (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  model_name varchar(100) NOT NULL UNIQUE,
  manufacturer varchar(100),
  description text,
  reach_mm numeric(10,2),
  payload_max_kg numeric(10,3),
  weight_kg numeric(10,3),
  max_tcp_speed_mm_s numeric(10,3),
  max_joint_speed_deg_s numeric(10,3),
  dof_count integer,
  joint_limits_json jsonb,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  deleted_at timestamptz
);

CREATE TABLE IF NOT EXISTS robot_features (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  feature_code varchar(50) NOT NULL UNIQUE,
  feature_name varchar(100) NOT NULL,
  description text,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS robots (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  site_id uuid NOT NULL REFERENCES sites(id) ON DELETE RESTRICT,
  user_id uuid NOT NULL REFERENCES users(id),
  group_id uuid,
  robot_model_id uuid NOT NULL REFERENCES robot_models(id),
  name varchar(100) NOT NULL,
  serial_number varchar(100) NOT NULL UNIQUE,
  connection_mode varchar(20) NOT NULL DEFAULT 'REAL',
  simulator_state_json jsonb,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  deleted_at timestamptz,
  CONSTRAINT robots_site_id_id_uk UNIQUE (site_id, id),
  CONSTRAINT robots_site_user_fk FOREIGN KEY (site_id, user_id) REFERENCES site_members(site_id, user_id) ON DELETE RESTRICT,
  CONSTRAINT robots_group_site_fk FOREIGN KEY (site_id, group_id) REFERENCES worker_groups(site_id, id) ON DELETE RESTRICT,
  CONSTRAINT robots_connection_mode_chk CHECK (connection_mode IN ('REAL', 'SIMULATED'))
);

CREATE TABLE IF NOT EXISTS robot_model_features (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  robot_model_id uuid NOT NULL REFERENCES robot_models(id) ON DELETE CASCADE,
  robot_feature_id uuid NOT NULL REFERENCES robot_features(id) ON DELETE CASCADE,
  enabled boolean NOT NULL DEFAULT true,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT rmf_uk UNIQUE (robot_model_id, robot_feature_id)
);

CREATE TABLE IF NOT EXISTS robot_tools (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  robot_model_id uuid NOT NULL REFERENCES robot_models(id) ON DELETE CASCADE,
  tool_name varchar(100) NOT NULL,
  tool_type varchar(50) NOT NULL,
  manufacturer varchar(100),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT robot_tools_tool_type_chk CHECK (tool_type IN ('GRIPPER', 'VACUUM', 'WELDER', 'CUSTOM'))
);

CREATE TABLE IF NOT EXISTS tool_configurations (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  robot_tool_id uuid NOT NULL REFERENCES robot_tools(id) ON DELETE CASCADE,
  tcp_x numeric(10,3) NOT NULL,
  tcp_y numeric(10,3) NOT NULL,
  tcp_z numeric(10,3) NOT NULL,
  tcp_rx numeric(10,3),
  tcp_ry numeric(10,3),
  tcp_rz numeric(10,3),
  payload_kg numeric(10,3) NOT NULL,
  cog_x numeric(10,3),
  cog_y numeric(10,3),
  cog_z numeric(10,3),
  is_default boolean NOT NULL DEFAULT false,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS robot_io_signals (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  robot_id uuid NOT NULL REFERENCES robots(id) ON DELETE CASCADE,
  signal_name varchar(100) NOT NULL,
  io_type varchar(20) NOT NULL,
  port_name varchar(50) NOT NULL,
  direction varchar(20) NOT NULL,
  active_high boolean NOT NULL DEFAULT true,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT ris_io_type_chk CHECK (io_type IN ('DIGITAL', 'ANALOG')),
  CONSTRAINT ris_direction_chk CHECK (direction IN ('INPUT', 'OUTPUT')),
  CONSTRAINT ris_robot_port_uk UNIQUE (robot_id, port_name)
);

CREATE TABLE IF NOT EXISTS external_devices (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  robot_id uuid NOT NULL REFERENCES robots(id) ON DELETE CASCADE,
  device_name varchar(100) NOT NULL,
  device_type varchar(50) NOT NULL,
  manufacturer varchar(100),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT external_devices_device_type_chk CHECK (device_type IN ('CNC', 'CONVEYOR', 'SENSOR', 'PLC', 'CUSTOM'))
);

CREATE TABLE IF NOT EXISTS io_signal_mappings (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  robot_io_signal_id uuid NOT NULL REFERENCES robot_io_signals(id) ON DELETE CASCADE,
  external_device_id uuid NOT NULL REFERENCES external_devices(id) ON DELETE CASCADE,
  external_signal_name varchar(100) NOT NULL,
  description text,
  created_at timestamptz NOT NULL DEFAULT now()
);

-- ============================================================================
-- 5. 작업 (jobs)
-- ============================================================================

CREATE TABLE IF NOT EXISTS jobs (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  site_id uuid NOT NULL REFERENCES sites(id) ON DELETE RESTRICT,
  owner_user_id uuid NOT NULL REFERENCES users(id),
  name varchar(100) NOT NULL,
  description text,
  editor_mode varchar(20) NOT NULL DEFAULT 'BLOCK',
  definition_json jsonb,
  input_schema_json jsonb,
  source_code text,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  deleted_at timestamptz,
  CONSTRAINT jobs_site_id_id_uk UNIQUE (site_id, id),
  CONSTRAINT jobs_site_owner_fk FOREIGN KEY (site_id, owner_user_id) REFERENCES site_members(site_id, user_id) ON DELETE RESTRICT,
  CONSTRAINT jobs_editor_mode_chk CHECK (editor_mode IN ('BLOCK', 'CODE'))
);

-- ============================================================================
-- 6. 좌표/Waypoint/Frame/Transform/Grid + jobSteps
-- ============================================================================

-- The user enters EITHER TCP coordinates OR joint angles in the UI; the backend
-- derives the missing representation via forward/inverse kinematics so BOTH
-- representations are always persisted together (NOT NULL).
CREATE TABLE IF NOT EXISTS waypoints (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  job_id uuid NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
  name varchar(100) NOT NULL,
  pos_x numeric(10,3) NOT NULL,
  pos_y numeric(10,3) NOT NULL,
  pos_z numeric(10,3) NOT NULL,
  rot_x numeric(10,3) NOT NULL,
  rot_y numeric(10,3) NOT NULL,
  rot_z numeric(10,3) NOT NULL,
  joint_angles_json jsonb NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT waypoints_uk UNIQUE (job_id, name)
);

CREATE TABLE IF NOT EXISTS coordinate_frames (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  job_id uuid NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
  frame_name varchar(100) NOT NULL,
  frame_type varchar(30) NOT NULL,
  origin_waypoint_id uuid REFERENCES waypoints(id),
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT cf_frame_type_chk CHECK (frame_type IN ('BASE', 'TOOL', 'worker'))
);

CREATE TABLE IF NOT EXISTS position_transforms (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  job_id uuid NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
  base_waypoint_id uuid NOT NULL REFERENCES waypoints(id),
  frame_id uuid REFERENCES coordinate_frames(id),
  offset_x numeric(10,3) NOT NULL,
  offset_y numeric(10,3) NOT NULL,
  offset_z numeric(10,3) NOT NULL,
  offset_rx numeric(10,3),
  offset_ry numeric(10,3),
  offset_rz numeric(10,3),
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS job_grids (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  job_id uuid NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
  origin_waypoint_id uuid NOT NULL REFERENCES waypoints(id),
  rows integer NOT NULL,
  columns integer NOT NULL,
  layers integer NOT NULL DEFAULT 1,
  row_offset_x numeric(10,3) NOT NULL,
  row_offset_y numeric(10,3) NOT NULL,
  row_offset_z numeric(10,3) NOT NULL,
  column_offset_x numeric(10,3) NOT NULL,
  column_offset_y numeric(10,3) NOT NULL,
  column_offset_z numeric(10,3) NOT NULL,
  layer_offset_x numeric(10,3),
  layer_offset_y numeric(10,3),
  layer_offset_z numeric(10,3),
  order_pattern varchar(30) NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT job_grids_order_pattern_chk CHECK (order_pattern IN ('ROW_MAJOR', 'COLUMN_MAJOR', 'SNAKE', 'CUSTOM'))
);

-- Even when a step references waypoint_id/transform_id/grid_id, the server
-- snapshots the resolved TCP and joint angles into the direct columns at save
-- time. Both TCP and joint angle columns are NOT NULL.
CREATE TABLE IF NOT EXISTS job_steps (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  job_id uuid NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
  waypoint_id uuid REFERENCES waypoints(id) ON DELETE SET NULL,
  frame_id uuid REFERENCES coordinate_frames(id) ON DELETE SET NULL,
  transform_id uuid REFERENCES position_transforms(id) ON DELETE SET NULL,
  grid_id uuid REFERENCES job_grids(id) ON DELETE SET NULL,
  step_order integer NOT NULL,
  action_type varchar(20) NOT NULL,
  pos_x numeric(10,3) NOT NULL,
  pos_y numeric(10,3) NOT NULL,
  pos_z numeric(10,3) NOT NULL,
  rot_x numeric(10,3) NOT NULL,
  rot_y numeric(10,3) NOT NULL,
  rot_z numeric(10,3) NOT NULL,
  motion_type varchar(20),
  speed numeric(10,3),
  acceleration numeric(10,3),
  blend_radius numeric(10,3),
  joint_angles_json jsonb NOT NULL,
  grip_action varchar(20),
  wait_ms integer,
  CONSTRAINT job_steps_uk UNIQUE (job_id, step_order),
  CONSTRAINT job_steps_action_type_chk CHECK (action_type IN ('PICK', 'MOVE', 'PLACE', 'HOME', 'WAYPOINT')),
  CONSTRAINT job_steps_motion_type_chk CHECK (motion_type IS NULL OR motion_type IN ('MOVE_J', 'MOVE_L', 'MOVE_P')),
  CONSTRAINT job_steps_grip_action_chk CHECK (grip_action IS NULL OR grip_action IN ('OPEN', 'CLOSE', 'HOLD', 'NONE'))
);

-- ============================================================================
-- 7. 실행 / 알림 / 현재 상태 / 음성
-- ============================================================================

CREATE TABLE IF NOT EXISTS executions (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  robot_id uuid NOT NULL REFERENCES robots(id),
  job_id uuid NOT NULL REFERENCES jobs(id),
  status varchar(20) NOT NULL,
  repeat_count integer NOT NULL DEFAULT 1,
  operator_input_values_json jsonb,
  started_at timestamptz,
  ended_at timestamptz,
  triggered_by uuid NOT NULL REFERENCES users(id),
  result_message text,
  CONSTRAINT executions_status_chk CHECK (status IN ('READY', 'RUNNING', 'SUCCESS', 'FAILED', 'STOPPED'))
);

CREATE TABLE IF NOT EXISTS execution_step_logs (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  execution_id uuid NOT NULL REFERENCES executions(id) ON DELETE CASCADE,
  step_order integer NOT NULL,
  action_type varchar(20) NOT NULL,
  status varchar(20) NOT NULL,
  started_at timestamptz,
  ended_at timestamptz,
  duration_ms integer,
  message text,
  error_code varchar(20),
  CONSTRAINT esl_action_type_chk CHECK (action_type IN ('PICK', 'MOVE', 'PLACE', 'HOME', 'WAYPOINT')),
  CONSTRAINT esl_status_chk CHECK (status IN ('READY', 'RUNNING', 'SUCCESS', 'FAILED', 'STOPPED'))
);

-- alerts 통합 테이블: 시스템 자동 알림 + 사업장 관리자 공지(ANNOUNCEMENT)를 함께 보관.
-- ANNOUNCEMENT row는 sender_user_id NOT NULL, robot/execution/job 컬럼은 NULL.
-- target_user_id/target_group_id는 원본 발송 대상 조건 보존용이며, 실제 수신/확인 상태는 alert_recipients에 저장한다.
CREATE TABLE IF NOT EXISTS alerts (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  site_id uuid NOT NULL REFERENCES sites(id) ON DELETE CASCADE,
  robot_id uuid,
  execution_id uuid REFERENCES executions(id) ON DELETE SET NULL,
  job_id uuid REFERENCES jobs(id) ON DELETE SET NULL,
  step_order integer,
  type varchar(20) NOT NULL,
  severity varchar(20) NOT NULL,
  error_code varchar(20),
  reference_ids_json jsonb,
  title varchar(200) NOT NULL,
  content text NOT NULL,
  sender_user_id uuid REFERENCES users(id) ON DELETE SET NULL,
  target_user_id uuid REFERENCES users(id) ON DELETE SET NULL,
  target_group_id uuid,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT alerts_type_chk CHECK (type IN ('ERROR', 'WARNING', 'MAINTENANCE', 'ANNOUNCEMENT')),
  CONSTRAINT alerts_severity_chk CHECK (severity IN ('HIGH', 'MEDIUM', 'LOW')),
  CONSTRAINT alerts_robot_site_fk FOREIGN KEY (site_id, robot_id) REFERENCES robots(site_id, id) ON DELETE RESTRICT,
  CONSTRAINT alerts_sender_site_fk FOREIGN KEY (site_id, sender_user_id) REFERENCES site_members(site_id, user_id) ON DELETE RESTRICT,
  CONSTRAINT alerts_target_user_site_fk FOREIGN KEY (site_id, target_user_id) REFERENCES site_members(site_id, user_id) ON DELETE RESTRICT,
  CONSTRAINT alerts_target_group_site_fk FOREIGN KEY (site_id, target_group_id) REFERENCES worker_groups(site_id, id) ON DELETE RESTRICT,
  CONSTRAINT alerts_target_one_chk CHECK (target_user_id IS NULL OR target_group_id IS NULL),
  CONSTRAINT alerts_announcement_chk CHECK (
    type <> 'ANNOUNCEMENT'
    OR (site_id IS NOT NULL AND sender_user_id IS NOT NULL AND robot_id IS NULL AND execution_id IS NULL AND job_id IS NULL AND error_code IS NULL)
  )
);

CREATE TABLE IF NOT EXISTS alert_recipients (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  alert_id uuid NOT NULL REFERENCES alerts(id) ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  recipient_role varchar(30) NOT NULL,
  read_at timestamptz,
  acknowledged_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT alert_recipients_role_chk CHECK (recipient_role IN ('admin', 'manager', 'worker')),
  CONSTRAINT alert_recipients_uk UNIQUE (alert_id, user_id)
);

-- B안 미세 개선: gripper_status를 NULL 허용으로 변경 (그리퍼 미장착 모델 대응)
CREATE TABLE IF NOT EXISTS robot_current_status (
  robot_id uuid PRIMARY KEY REFERENCES robots(id) ON DELETE CASCADE,
  robot_status varchar(30) NOT NULL,
  gripper_status varchar(30),
  gripper_angle numeric(10,3),
  mqtt_status varchar(30) NOT NULL,
  current_job_id uuid REFERENCES jobs(id) ON DELETE SET NULL,
  current_pos_x numeric(10,3),
  current_pos_y numeric(10,3),
  current_pos_z numeric(10,3),
  current_rot_x numeric(10,3),
  current_rot_y numeric(10,3),
  current_rot_z numeric(10,3),
  current_joint_angles_json jsonb,
  cpu_usage numeric(5,2),
  memory_usage numeric(5,2),
  free_drive_active boolean NOT NULL DEFAULT false,
  free_drive_started_at timestamptz,
  free_drive_started_by uuid REFERENCES users(id),
  free_drive_expires_at timestamptz,
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT rcs_robot_status_chk CHECK (robot_status IN ('CONNECTED', 'DISCONNECTED', 'ERROR', 'MAINTENANCE')),
  CONSTRAINT rcs_mqtt_status_chk CHECK (mqtt_status IN ('CONNECTED', 'DISCONNECTED', 'ERROR', 'MAINTENANCE')),
  CONSTRAINT rcs_free_drive_consistency_chk CHECK (
    (free_drive_active = false AND free_drive_started_at IS NULL AND free_drive_started_by IS NULL AND free_drive_expires_at IS NULL)
    OR
    (free_drive_active = true AND free_drive_started_at IS NOT NULL AND free_drive_started_by IS NOT NULL AND free_drive_expires_at IS NOT NULL)
  )
);

CREATE TABLE IF NOT EXISTS voice_command_logs (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  recognized_text text NOT NULL,
  mapped_command varchar(100),
  executed boolean NOT NULL DEFAULT false,
  requested_by uuid NOT NULL REFERENCES users(id),
  client_device_id uuid REFERENCES client_devices(id) ON DELETE SET NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);

-- ============================================================================
-- 8. AI Agent (3차 MVP)
-- ============================================================================

CREATE TABLE IF NOT EXISTS agent_conversations (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  robot_id uuid REFERENCES robots(id) ON DELETE SET NULL,
  job_id uuid REFERENCES jobs(id) ON DELETE SET NULL,
  title varchar(200),
  status varchar(30) NOT NULL DEFAULT 'ACTIVE',
  model_version varchar(100),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT ac_status_chk CHECK (status IN ('ACTIVE', 'ARCHIVED', 'DELETED'))
);

CREATE TABLE IF NOT EXISTS agent_messages (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  conversation_id uuid NOT NULL REFERENCES agent_conversations(id) ON DELETE CASCADE,
  role varchar(20) NOT NULL,
  content text NOT NULL,
  content_json jsonb,
  model_version varchar(100),
  prompt_tokens integer,
  completion_tokens integer,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT am_role_chk CHECK (role IN ('worker', 'ASSISTANT', 'SYSTEM', 'TOOL'))
);

CREATE TABLE IF NOT EXISTS agent_suggestions (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  conversation_id uuid REFERENCES agent_conversations(id) ON DELETE SET NULL,
  user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  robot_id uuid REFERENCES robots(id) ON DELETE SET NULL,
  job_id uuid REFERENCES jobs(id) ON DELETE SET NULL,
  generated_job_id uuid REFERENCES jobs(id) ON DELETE SET NULL,
  suggestion_type varchar(50) NOT NULL,
  title varchar(200) NOT NULL,
  summary text,
  payload_json jsonb,
  status varchar(20) NOT NULL DEFAULT 'PENDING',
  reviewed_by uuid REFERENCES users(id),
  reviewed_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT as_type_chk CHECK (suggestion_type IN ('JOB_OPTIMIZATION', 'NEW_SCENARIO', 'MAINTENANCE_HINT', 'COMMAND_RECOMMENDATION')),
  CONSTRAINT as_status_chk CHECK (status IN ('PENDING', 'REVIEWED', 'ACCEPTED', 'REJECTED', 'EXPIRED'))
);

-- pgvector embedding storage. Dimension 768 = Gemini text-embedding-004.
CREATE TABLE IF NOT EXISTS embeddings (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  source_type varchar(50) NOT NULL,
  source_id uuid,
  content_text text NOT NULL,
  embedding vector(768) NOT NULL,
  metadata_json jsonb,
  model_version varchar(100) NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT embeddings_source_type_chk CHECK (source_type IN ('JOB', 'JOB_TEMPLATE', 'DOCUMENT', 'COMMAND_PRESET', 'ALERT', 'SUGGESTION'))
);

-- ============================================================================
-- 9. 알림 채널 + 배송 (2차 MVP)
-- ============================================================================

CREATE TABLE IF NOT EXISTS notification_channels (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  channel_type varchar(20) NOT NULL,
  channel_target varchar(255) NOT NULL,
  display_name varchar(100),
  enabled boolean NOT NULL DEFAULT true,
  min_severity varchar(20),
  type_filter_json jsonb,
  verified_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT nc_channel_type_chk CHECK (channel_type IN ('WEB', 'EMAIL', 'SLACK', 'SMS', 'WEBHOOK', 'PUSH_FCM', 'PUSH_APNS')),
  CONSTRAINT nc_min_severity_chk CHECK (min_severity IS NULL OR min_severity IN ('HIGH', 'MEDIUM', 'LOW'))
);

CREATE TABLE IF NOT EXISTS notification_deliveries (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  alert_id uuid NOT NULL REFERENCES alerts(id) ON DELETE CASCADE,
  alert_recipient_id uuid REFERENCES alert_recipients(id) ON DELETE CASCADE,
  notification_channel_id uuid REFERENCES notification_channels(id) ON DELETE SET NULL,
  channel_type varchar(20) NOT NULL,
  delivery_status varchar(20) NOT NULL DEFAULT 'PENDING',
  attempt_count integer NOT NULL DEFAULT 0,
  last_attempt_at timestamptz,
  sent_at timestamptz,
  provider_message_id varchar(255),
  error_message text,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT nd_channel_type_chk CHECK (channel_type IN ('WEB', 'EMAIL', 'SLACK', 'SMS', 'WEBHOOK', 'PUSH_FCM', 'PUSH_APNS')),
  CONSTRAINT nd_status_chk CHECK (delivery_status IN ('PENDING', 'SENT', 'FAILED', 'SKIPPED'))
);

-- ============================================================================
-- 10. 안전 한계 + 프리셋 위치
-- ============================================================================

CREATE TABLE IF NOT EXISTS robot_safety_limits (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  robot_id uuid NOT NULL REFERENCES robots(id) ON DELETE CASCADE,
  name varchar(100) NOT NULL,
  limit_type varchar(30) NOT NULL,
  enforcement varchar(20) NOT NULL DEFAULT 'RESTRICT',
  config_json jsonb NOT NULL,
  description text,
  enabled boolean NOT NULL DEFAULT true,
  priority integer NOT NULL DEFAULT 100,
  created_by uuid NOT NULL REFERENCES users(id),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT rsl_type_chk CHECK (limit_type IN ('WORKSPACE_BOX', 'WORKSPACE_CYLINDER', 'WORKSPACE_PLANE', 'JOINT_LIMIT', 'TCP_MAX_SPEED', 'TCP_MAX_FORCE')),
  CONSTRAINT rsl_enforcement_chk CHECK (enforcement IN ('RESTRICT', 'MONITOR', 'TRIGGER'))
);

CREATE TABLE IF NOT EXISTS robot_preset_positions (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  robot_id uuid NOT NULL REFERENCES robots(id) ON DELETE CASCADE,
  name varchar(100) NOT NULL,
  description text,
  pos_x numeric(10,3) NOT NULL,
  pos_y numeric(10,3) NOT NULL,
  pos_z numeric(10,3) NOT NULL,
  rot_x numeric(10,3) NOT NULL,
  rot_y numeric(10,3) NOT NULL,
  rot_z numeric(10,3) NOT NULL,
  joint_angles_json jsonb NOT NULL,
  is_home boolean NOT NULL DEFAULT false,
  display_order integer NOT NULL DEFAULT 0,
  icon_name varchar(50),
  created_by uuid NOT NULL REFERENCES users(id),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT rpp_uk UNIQUE (robot_id, name)
);

-- ============================================================================
-- 14. 작업자 To-do 리스트 (사이트 내 작업자별 일정 관리)
--     기존 jobs (로봇 Pick&Place 시퀀스 정의)와 별개 도메인.
-- ============================================================================

CREATE TABLE IF NOT EXISTS worker_tasks (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  site_id uuid NOT NULL REFERENCES sites(id) ON DELETE CASCADE,
  worker_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  created_by uuid NOT NULL REFERENCES users(id),
  title varchar(200) NOT NULL,
  description text,
  status varchar(20) NOT NULL DEFAULT 'PENDING',
  priority varchar(10) NOT NULL DEFAULT 'MEDIUM',
  due_at timestamptz,
  started_at timestamptz,
  completed_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT worker_tasks_worker_site_fk FOREIGN KEY (site_id, worker_id) REFERENCES site_members(site_id, user_id) ON DELETE RESTRICT,
  CONSTRAINT worker_tasks_created_by_site_fk FOREIGN KEY (site_id, created_by) REFERENCES site_members(site_id, user_id) ON DELETE RESTRICT,
  CONSTRAINT worker_tasks_status_chk CHECK (status IN ('PENDING', 'IN_PROGRESS', 'DONE', 'CANCELED')),
  CONSTRAINT worker_tasks_priority_chk CHECK (priority IN ('HIGH', 'MEDIUM', 'LOW'))
);

-- 한 작업자당 IN_PROGRESS 작업은 동시에 1개만 가능 (race condition 차단).
CREATE UNIQUE INDEX IF NOT EXISTS worker_tasks_one_in_progress_per_worker
  ON worker_tasks(worker_id) WHERE status = 'IN_PROGRESS';

-- ============================================================================
-- INDEXES
-- ============================================================================

-- Sites & site members
CREATE INDEX IF NOT EXISTS worker_groups_site_id_idx ON worker_groups(site_id);
CREATE INDEX IF NOT EXISTS site_members_user_status_idx ON site_members(user_id, status);
CREATE INDEX IF NOT EXISTS site_members_site_status_role_idx ON site_members(site_id, status, site_role);
CREATE INDEX IF NOT EXISTS site_members_group_status_idx ON site_members(group_id, status);
-- admin은 사이트당 1명만 (위임만 가능, 임명 불가)
CREATE UNIQUE INDEX IF NOT EXISTS site_members_one_active_admin_per_site
  ON site_members(site_id) WHERE site_role = 'admin' AND status = 'ACTIVE';
-- manager는 그룹당 다수 허용 (2026-04-30 개편). 검색용 일반 인덱스는 site_members_group_status_idx로 충분.
-- 이전: CREATE UNIQUE INDEX site_members_one_active_manager_per_group
--   ON site_members(group_id) WHERE site_role = 'manager' AND status = 'ACTIVE';

-- Worker tasks: site/worker/status 조회 (목록 화면)
CREATE INDEX IF NOT EXISTS worker_tasks_site_worker_status_idx
  ON worker_tasks(site_id, worker_id, status);
CREATE INDEX IF NOT EXISTS worker_tasks_worker_status_due_idx
  ON worker_tasks(worker_id, status, due_at);

-- Sessions / MFA
CREATE INDEX IF NOT EXISTS user_sessions_user_revoked_expires_idx ON user_sessions(user_id, revoked_at, expires_at);
CREATE INDEX IF NOT EXISTS user_sessions_client_device_idx ON user_sessions(client_device_id) WHERE client_device_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS mfa_factors_user_factor_enabled_idx ON mfa_factors(user_id, factor_type, enabled);
CREATE INDEX IF NOT EXISTS mfa_recovery_codes_user_used_idx ON mfa_recovery_codes(user_id, used_at);

-- Client devices & policies
CREATE INDEX IF NOT EXISTS client_devices_site_status_idx ON client_devices(site_id, status);
CREATE INDEX IF NOT EXISTS client_devices_user_status_idx ON client_devices(user_id, status);
CREATE INDEX IF NOT EXISTS client_devices_fingerprint_hash_idx ON client_devices(fingerprint_hash);
CREATE INDEX IF NOT EXISTS cdap_device_scope_enabled_idx ON client_device_access_policies(client_device_id, scope, enabled);
CREATE INDEX IF NOT EXISTS cdap_fingerprint_scope_enabled_idx ON client_device_access_policies(fingerprint_hash, scope, enabled);
CREATE INDEX IF NOT EXISTS cdap_user_scope_enabled_idx ON client_device_access_policies(user_id, scope, enabled);
CREATE INDEX IF NOT EXISTS cdae_device_created_idx ON client_device_access_events(client_device_id, created_at);
CREATE INDEX IF NOT EXISTS cdae_policy_created_idx ON client_device_access_events(policy_id, created_at);

-- Auth tokens
CREATE INDEX IF NOT EXISTS eat_user_type_used_expires_idx ON email_auth_tokens(user_id, token_type, used_at, expires_at);
CREATE INDEX IF NOT EXISTS eat_email_type_created_idx ON email_auth_tokens(email, token_type, created_at);

-- Network rules
CREATE INDEX IF NOT EXISTS iar_scope_enabled_priority_idx ON ip_access_rules(scope, enabled, priority);
CREATE INDEX IF NOT EXISTS iar_ip_cidr_idx ON ip_access_rules(ip_cidr);

-- Audit
CREATE INDEX IF NOT EXISTS audit_logs_actor_created_idx ON audit_logs(actor_user_id, created_at);
CREATE INDEX IF NOT EXISTS audit_logs_action_created_idx ON audit_logs(action, created_at);
CREATE INDEX IF NOT EXISTS audit_logs_target_created_idx ON audit_logs(target_type, target_id, created_at);
CREATE INDEX IF NOT EXISTS audit_logs_request_ip_idx ON audit_logs(request_ip);
CREATE INDEX IF NOT EXISTS audit_logs_result_idx ON audit_logs(result);

-- Token denylist / Idempotency
CREATE INDEX IF NOT EXISTS atd_expires_at_idx ON access_token_denylist(expires_at);
CREATE INDEX IF NOT EXISTS atd_user_created_idx ON access_token_denylist(user_id, created_at);
CREATE INDEX IF NOT EXISTS idem_user_scope_created_idx ON idempotency_keys(user_id, scope, created_at);
CREATE INDEX IF NOT EXISTS idem_expires_at_idx ON idempotency_keys(expires_at);

-- Robots
CREATE INDEX IF NOT EXISTS robots_site_deleted_idx ON robots(site_id, deleted_at);
CREATE INDEX IF NOT EXISTS robots_user_id_idx ON robots(user_id);
CREATE INDEX IF NOT EXISTS robots_site_group_deleted_idx ON robots(site_id, group_id, deleted_at);
CREATE INDEX IF NOT EXISTS robots_active_site_idx ON robots(site_id) WHERE deleted_at IS NULL;
CREATE INDEX IF NOT EXISTS robots_active_site_group_idx ON robots(site_id, group_id) WHERE deleted_at IS NULL;
CREATE INDEX IF NOT EXISTS robots_active_user_idx ON robots(user_id) WHERE deleted_at IS NULL;
CREATE INDEX IF NOT EXISTS robots_robot_model_id_idx ON robots(robot_model_id);
CREATE INDEX IF NOT EXISTS robots_connection_mode_idx ON robots(connection_mode);
CREATE INDEX IF NOT EXISTS robots_deleted_at_idx ON robots(deleted_at);
CREATE INDEX IF NOT EXISTS robot_models_deleted_at_idx ON robot_models(deleted_at);
CREATE INDEX IF NOT EXISTS robot_models_active_model_name_idx ON robot_models(model_name) WHERE deleted_at IS NULL;
CREATE INDEX IF NOT EXISTS rmf_feature_idx ON robot_model_features(robot_feature_id);
CREATE INDEX IF NOT EXISTS robot_tools_robot_model_id_idx ON robot_tools(robot_model_id);
CREATE INDEX IF NOT EXISTS tool_configurations_robot_tool_id_idx ON tool_configurations(robot_tool_id);
CREATE INDEX IF NOT EXISTS robot_io_signals_robot_id_idx ON robot_io_signals(robot_id);
CREATE INDEX IF NOT EXISTS external_devices_robot_id_idx ON external_devices(robot_id);
CREATE INDEX IF NOT EXISTS ism_robot_io_idx ON io_signal_mappings(robot_io_signal_id);
CREATE INDEX IF NOT EXISTS ism_external_idx ON io_signal_mappings(external_device_id);

-- Jobs
CREATE INDEX IF NOT EXISTS jobs_site_owner_deleted_idx ON jobs(site_id, owner_user_id, deleted_at);
CREATE INDEX IF NOT EXISTS jobs_owner_user_id_idx ON jobs(owner_user_id);
CREATE INDEX IF NOT EXISTS jobs_deleted_at_idx ON jobs(deleted_at);
CREATE INDEX IF NOT EXISTS jobs_active_site_owner_idx ON jobs(site_id, owner_user_id) WHERE deleted_at IS NULL;

-- Waypoints / coordinate
CREATE INDEX IF NOT EXISTS waypoints_job_id_idx ON waypoints(job_id);
CREATE INDEX IF NOT EXISTS coordinate_frames_job_id_idx ON coordinate_frames(job_id);
CREATE INDEX IF NOT EXISTS position_transforms_job_id_idx ON position_transforms(job_id);
CREATE INDEX IF NOT EXISTS position_transforms_base_waypoint_id_idx ON position_transforms(base_waypoint_id);
CREATE INDEX IF NOT EXISTS job_grids_job_id_idx ON job_grids(job_id);

-- Executions
CREATE INDEX IF NOT EXISTS executions_robot_id_idx ON executions(robot_id);
CREATE INDEX IF NOT EXISTS executions_triggered_by_idx ON executions(triggered_by);
CREATE INDEX IF NOT EXISTS executions_job_started_idx ON executions(job_id, started_at);
CREATE INDEX IF NOT EXISTS executions_robot_status_started_idx ON executions(robot_id, status, started_at);
CREATE INDEX IF NOT EXISTS execution_step_logs_execution_step_idx ON execution_step_logs(execution_id, step_order);

-- Alerts (B안: severity 추가)
CREATE INDEX IF NOT EXISTS alerts_robot_created_idx ON alerts(robot_id, created_at);
CREATE INDEX IF NOT EXISTS alerts_execution_id_idx ON alerts(execution_id);
CREATE INDEX IF NOT EXISTS alerts_job_id_idx ON alerts(job_id);
-- ANNOUNCEMENT 관련 인덱스
CREATE INDEX IF NOT EXISTS alerts_site_type_created_idx ON alerts(site_id, type, created_at);
CREATE INDEX IF NOT EXISTS alerts_target_user_created_idx ON alerts(target_user_id, created_at);
CREATE INDEX IF NOT EXISTS alerts_target_group_created_idx ON alerts(target_group_id, created_at);
CREATE INDEX IF NOT EXISTS alerts_sender_created_idx ON alerts(sender_user_id, created_at);
CREATE INDEX IF NOT EXISTS alert_recipients_user_ack_created_idx ON alert_recipients(user_id, acknowledged_at, created_at);
CREATE UNIQUE INDEX IF NOT EXISTS alert_recipients_alert_user_uk ON alert_recipients(alert_id, user_id);
CREATE INDEX IF NOT EXISTS alert_recipients_alert_ack_idx ON alert_recipients(alert_id, acknowledged_at);

-- Robot status
CREATE INDEX IF NOT EXISTS rcs_current_job_id_idx ON robot_current_status(current_job_id);
CREATE INDEX IF NOT EXISTS rcs_free_drive_idx ON robot_current_status(free_drive_active, free_drive_expires_at) WHERE free_drive_active = true;

-- Voice
CREATE INDEX IF NOT EXISTS vcl_requested_created_idx ON voice_command_logs(requested_by, created_at);
CREATE INDEX IF NOT EXISTS vcl_client_device_created_idx ON voice_command_logs(client_device_id, created_at);

-- Agent
CREATE INDEX IF NOT EXISTS ac_user_status_updated_idx ON agent_conversations(user_id, status, updated_at);
CREATE INDEX IF NOT EXISTS ac_robot_id_idx ON agent_conversations(robot_id);
CREATE INDEX IF NOT EXISTS ac_job_id_idx ON agent_conversations(job_id);
CREATE INDEX IF NOT EXISTS am_conversation_created_idx ON agent_messages(conversation_id, created_at);
CREATE INDEX IF NOT EXISTS as_user_status_created_idx ON agent_suggestions(user_id, status, created_at);
CREATE INDEX IF NOT EXISTS as_conversation_idx ON agent_suggestions(conversation_id);
CREATE INDEX IF NOT EXISTS as_robot_created_idx ON agent_suggestions(robot_id, created_at);
CREATE INDEX IF NOT EXISTS as_job_idx ON agent_suggestions(job_id);
CREATE INDEX IF NOT EXISTS as_generated_job_idx ON agent_suggestions(generated_job_id);

-- Embeddings
CREATE INDEX IF NOT EXISTS embeddings_source_idx ON embeddings(source_type, source_id);
CREATE INDEX IF NOT EXISTS embeddings_vector_hnsw_idx ON embeddings USING hnsw (embedding vector_cosine_ops);

-- Notification
CREATE INDEX IF NOT EXISTS nc_user_enabled_idx ON notification_channels(user_id, enabled);
CREATE INDEX IF NOT EXISTS nc_channel_type_idx ON notification_channels(channel_type);
CREATE INDEX IF NOT EXISTS nd_alert_id_idx ON notification_deliveries(alert_id);
CREATE INDEX IF NOT EXISTS nd_alert_recipient_id_idx ON notification_deliveries(alert_recipient_id);
CREATE INDEX IF NOT EXISTS nd_status_attempt_idx ON notification_deliveries(delivery_status, last_attempt_at);
CREATE INDEX IF NOT EXISTS nd_channel_id_idx ON notification_deliveries(notification_channel_id);

-- Safety / preset
CREATE INDEX IF NOT EXISTS rsl_robot_enabled_priority_idx ON robot_safety_limits(robot_id, enabled, priority);
CREATE INDEX IF NOT EXISTS rsl_limit_type_idx ON robot_safety_limits(limit_type);
CREATE INDEX IF NOT EXISTS rpp_robot_display_idx ON robot_preset_positions(robot_id, display_order);
-- B안 미세 개선: 로봇당 1개의 isHome 만 허용 (partial unique)
CREATE UNIQUE INDEX IF NOT EXISTS rpp_robot_home_uk ON robot_preset_positions(robot_id) WHERE is_home = true;
