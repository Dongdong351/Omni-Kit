-- =============================================================
-- Omni-Kit Schema (PostgreSQL) — 수정안 (omni-kit.sql 사본 + 제안 변경)
-- =============================================================
-- 본 파일은 원본 omni-kit.sql의 사본이며, 1차 MVP API 정합화를 위한 변경 제안을 반영.
-- 원본 omni-kit.sql은 그대로 유지되고 본 파일에서만 변경을 검토한다.
--
-- 변경 항목 (2026-05-09):
--   1. mfa_factor.factor_type CHECK 축소  : ('TOTP','SMS') → ('TOTP')
--      → §7-6-⑥. SMS MFA는 SIM swap 등 보안 약점·외부 인프라 의존성으로 1차 MVP 제외.
--   2. recipe.status CHECK 추가           : ('DRAFT','PUBLISHED','ARCHIVED')
--      → 작성 라이프사이클 enum. JOB-002~004 정합.
--   3. recipe.smartskill 의미 명시 (코멘트만)
--      → "빠른실행 카드 등록 여부" (true=실시간 제어 패널의 빠른실행 영역에 노출).
--   4. robot_recipe UNIQUE (robot_id, recipe_id) 추가
--      → 같은 로봇에 같은 레시피 재할당 차단. robot_recipe는 "할당 매핑"(N:M 연결).
--      → 실행 이력은 robot_recipe_id를 가진 recipe_log 시계열에 기록.
--   5. recipe_log.status 컬럼 + CHECK 추가 : ('RUNNING','SUCCESS','FAILED','STOPPED','PAUSED')
--      → 실행 상태 시계열 추적. EXEC-001/002 응답 status 필드 직접 매핑.
--   6. robot_status.operation_status CHECK 확장 : 기존 5종 + 'MAINTENANCE'
--      → 운영 정책 1-a. 정비 모드 로봇에서만 DRAFT recipe 시범 실행 허용.
--   7. robot_recipe.recipe_id FK ON DELETE RESTRICT 명시
--      → 운영 정책 2-b. recipe ARCHIVED 시에도 robot_recipe 행은 유지(이력 보존).
--        실행 차단은 어플리케이션이 recipe.status='ARCHIVED' 사전 체크.
--   8. recipe 직접 실행 파라미터 컬럼 추가
--      → step/recipe_step 제거. recipe_type/motion_type/source/home/target 및 그리퍼 파라미터를 recipe가 직접 보관.
--   9. site.site_code VARCHAR NOT NULL UNIQUE 추가 (정책 user-1-a)
--      → 로그인 식별: siteCode + employeeNumber + password 3필드.
--        사이트당 employee_number는 기존 UNIQUE 유지(uq_user_site_employee).
--  10. user.status VARCHAR NOT NULL DEFAULT 'ACTIVE' + CHECK 추가 (정책 user-2-d)
--      → 탈퇴/비활성 soft delete. ('ACTIVE','INACTIVE','DELETED').
--        SITE-019는 user.status='INACTIVE'로 처리. user_log/recipe_log 이력 보존.
--  11. user_log.log_type CHECK 제약 추가 (정책 log-9-a)
--      → 9개 카테고리: USER/LOGIN/MFA/DEVICE/SITE/GROUP/ROBOT/RECIPE/AUDIT.
--        구체 액션은 title 컬럼으로 분리. alert 라우팅 인덱스 효율 + 오타 방지.
--  12. gripper_model.gripper_model_id : UUID → BIGINT 변경 (정책: 패턴 정합)
--      → robot_model_id와 대칭. 외부 시스템과의 UUID 식별자 교환 요구 없음 확인.
--        DEFAULT uuidv7() 제거. ID 발급 전략은 robot_model과 동일.
--        gripper.gripper_model_id FK도 BIGINT로 동기 변경.
--  13. robot_model.deleted_at + gripper_model.deleted_at 추가 (정책: 이력 보존)
--      → MODEL-005 명세 의도(soft-delete) 반영. robot.deleted_at과 대칭.
--        UNIQUE(manufacturer, model_name)은 부분 인덱스 WHERE deleted_at IS NULL로 변환
--        (robot.uq_robot_serial_active, gripper.uq_gripper_serial_active 패턴과 일치).
--  14. gripper.status 컬럼 + ck_gripper_status CHECK 제거 (정책: robot 패턴 대칭)
--      → 그리퍼 연결 상태는 gripper_status.connection_status (BOOLEAN, 1:1)로 단일 관리.
--        robot 도메인은 robot 테이블에 상태 컬럼 없이 robot_status(connection_status BOOLEAN +
--        operation_status VARCHAR)로 모음 — 패턴 통일.
--        ERROR 상태가 필요해지면 후속에서 gripper_status에 별도 컬럼(error_code 등) 추가 검토.
--  15. robot_status에 Free Drive 4컬럼 추가 (정책: ROBOT-015/016/017 명세 의존성 정합)
--      → free_drive_active BOOLEAN DEFAULT false, free_drive_started_at/_by TIMESTAMPTZ/UUID,
--        free_drive_expires_at TIMESTAMPTZ. CHECK 제약으로 (active=true ↔ started_at·by NOT NULL) 일관성.
--        만료 워커용 부분 인덱스 ix_robot_status_free_drive_expiry (active=true 부분만, 5초 폴링).
--  16. alert.user_id UUID → alert.sender_id VARCHAR (정책 AL-2, 2026-05-11)
--      → 발신자 의미 명확화. 시스템 발신='SYSTEM' 리터럴, admin/manager 발신=user.user_id UUID 문자열.
--        FK 제약(fk_alert_user) 제거 — 'SYSTEM'은 user 테이블에 없음.
--        ALERT-001 응답 메타(siteId/robotId/executionId/jobId/stepOrder/errorCode)는 별도 컬럼 추가 없이
--        log_id+log_type으로 user_log/recipe_log 조인 후 펼침. ANNOUNCEMENT 대상은 alert_receiver 펼침으로 충분.
--  17. robot.group_id NOT NULL 제거 → NULL 허용 (정책 RG-1, 2026-05-11)
--      → 로봇은 그룹에 귀속되지 않고 그룹 이동·재배정이 자유로움. NULL은 사이트 풀(그룹 미배정).
--        UNIQUE(group_id, name) 제약 → 부분 인덱스 uq_robot_group_name_active
--        (WHERE group_id IS NOT NULL AND deleted_at IS NULL)로 변환. NULL 그룹은 이름 중복 허용.
--        권한 검증은 어플리케이션이 robot.group_id ∈ user.user_group 매핑으로 처리.
--
-- 어플리케이션 가드 추가 (1차 MVP 코드 작성 시 적용):
--   • 정책 user-3-b : SITE-003 (사이트 status 변경) 폐기. 단일 회사·단일 사이트 가정.
--   • 정책 user-4-b : 사이트 생성자 추적은 user_log로 대체. site/group 테이블에 created_by 컬럼 추가 X.
--   • 정책 user-5-b : user 테이블에 주소·우편번호 컬럼 추가하지 않음. AUTH-011/012 응답에서 제거.
--
-- 운영 정책 (코드/SQL 변경 없음, 운영팀·문서 수준 결정):
--   • 부트스트랩    : 신규 site + 첫 admin user는 운영팀이 DB에 직접 INSERT. SITE-002 폐기.
--                    1차 MVP는 단일 사이트 가정이므로 seed 1회로 충분.
--                    첫 admin의 비밀번호 = site_code 자체 (정책 user-H).
--                    예) site_code='FACTORY01' → password_hash = BCrypt('FACTORY01', strength=12).
--                    admin이 첫 로그인 후 즉시 비밀번호 변경(2차 MVP 시 도입) 권장.
--   • site_code     : VARCHAR. 영문+숫자 조합. 글로벌 UNIQUE(이미 uq_site_code).
--                    회사와 사전 합의 후 운영팀 발급. 변경 불가(UPDATE 금지, 어플리케이션 가드).
--   • 비밀번호 해시 : user.password_hash NOT NULL. BCrypt(strength 12) 저장. 평문 비밀번호 DB에 절대 저장 금지.
--   • 비밀번호 변경 : 1차 MVP는 미구현(테스트 단계). 2차에서 PATCH /auth/me/password 추가 검토.
--   • SITE-019 가드 : authority='admin' 사용자는 SITE-019로 비활성화 거부 (정책 7-b).
--                    admin 권한 박탈은 SITE-020 (admin-transfer) 위임만 가능. manager 강등 후 SITE-019 호출.
--   • WebAuthn name : user.name = "{site_code}-{employee_number}" (정책 4-a). 글로벌 unique 자동 보장.
--                    user.displayName = user.name (한글 이름).
--   • 회원가입 흐름 : AUTH-001은 자동 가입(admin 승인 X). 입력 5필드: siteCode + employeeNumber +
--                    password + passwordConfirm + name. 가입 시 authority='operator', status='ACTIVE' (정책 user-C).
--                    그룹 합류는 SITE-018로 manager(본인 그룹) 또는 admin이 별도 처리 — 책임자 허가 필수.
--                    operator → manager 승급은 SITE-012로 admin이 별도 처리 — admin 허가 필수.
--   • 그룹 매핑 가드: user_group 테이블 어플리케이션 가드 (정책 user-D)
--                    - authority='operator' : 최대 1개 그룹만 가능 (SITE_009 거부)
--                    - authority='manager'  : 다수 그룹 가능
--                    - authority='admin'    : 그룹 매핑 무관 (admin은 사이트 전체 권한)
--   • PATCH /sites  : SITE-025 신규 (정책 user-B). admin이 site의 name/address/contact_number 수정.
--                    site_code는 영구 불변. 변경 감사는 user_log (log_type='SITE', title='UPDATE',
--                    content={before, after} diff JSON, 정책 user-F).
--   • Access Token (정책 user-G-a) : Access Token = JWT. payload에 표준 11개 claims 담김.
--                    sub(user.user_id), iat, exp, jti, siteId(user.site_id), siteCode(site.site_code JOIN),
--                    authority(user.authority), employeeNumber, name, webauthnCredentialId(device),
--                    deviceType(device), groups(user_group JOIN BIGINT 배열). 매 API 요청 시 서명 검증만으로
--                    DB 조회 0. 토큰 자체는 어디에도 저장 X (세션 식별자 hash만 login_session에 저장).
--   • device 귀속   : device는 **사이트에 귀속** (정책 D8). user_id 소유자 컬럼 의도적 부재.
--                    site의 device(PC/태블릿/모바일) 한 번 admin 승인되면, 같은 사이트 사번+비번으로 누구나
--                    그 device에서 로그인 가능 (kiosk 모델).
--                    registered_by: 최초 등록자의 user.user_id 저장 (FK to user). AUTH-020에서 JWT.sub 자동 채움
--                    (정책 D3-a). 감사·추적용일 뿐 권한 게이트 X — 4단계 검증에는 사용되지 않음.
--                    4단계 검증 2단계는 "device.site_id == JWT.siteId" 확인 (소유자 확인 X).
--   • WebAuthn name (D8 정정) : user.name = "{site_code}-{device_name}" (정책 D8 + 4-a 갱신).
--                    user.id (WebAuthn) = device.device_id UUID. user.displayName = device.device_name.
--                    인증기에 "Omni-Kit · FACTORY01-포장1번PC" 형태로 표시.
--   • CLIENT-001 폐기 (정책 D4-a) : 장치 등록은 AUTH-020 (WebAuthn 등록 검증)이 단일 책임.
--                    AUTH-020이 모든 메타 정보(deviceName/osName/browserName/appVersion/deviceType/installId)를 받아 device INSERT.
--                    registered_by = JWT.sub (인증된 사용자 본인 자동 채움, 정책 D3-a).
--   • device.status REVOKED (정책 D6-b) : admin이 권한 해제 → 재승인 필요한 일시 상태.
--                    BLOCKED와 차이: BLOCKED는 차단(unblock으로 복귀 = APPROVED), REVOKED는 admin이 의도적으로 권한 회수
--                    (CLIENT-013 PATCH /admin/client-devices/{id}/revoke로 진입). REVOKED → APPROVED 복귀는 CLIENT-011 (approve) 재호출.
--   • install_id 정책 (D7-a) : localStorage 분실 시 새 install_id로 재등록 (status='PENDING'). 옛 device 행은 잔존,
--                    admin이 CLIENT-004 조회 후 정리(REVOKED 또는 BLOCKED). 글로벌 UNIQUE는 그대로 유지.
--
-- 어플리케이션 가드 (SQL 변경 없음, 코드 작성 시 적용):
--   • 운영 정책 1-a : JOB-006 시점에 recipe.status=='DRAFT'면 robot_status.operation_status=='MAINTENANCE' 강제.
--                     PUBLISHED는 IDLE 상태에서 실행, ARCHIVED는 항상 거부.
--   • 운영 정책 3-c : PUBLISHED recipe 편집은 새 recipe 생성(copy_from 사용), DRAFT는 in-place 수정.
--   • 운영 정책 4   : JOB-006 시점에 robot_status.operation_status IN ('RUNNING','PAUSED')면 409 거부.
--                     동일 로봇 동시 다중 실행 차단.
--   • 운영 정책 5-a : JOB-004/005(수정/삭제) 시점에 EXISTS recipe_log WHERE recipe_id=? AND status='RUNNING'면 409 거부.
--                     실행 중 recipe 정의 불변.
--
-- 요구사항: PostgreSQL 18+ (uuidv7() 내장)
--           또는 PostgreSQL 13~17 + pg_uuidv7 확장
-- 외래키: 인라인 FK 제약 (테이블 순서를 의존성에 맞춰 정렬)
-- =============================================================


-- =============================================================
-- 도메인 1. 사이트 (Sites)
-- =============================================================

CREATE TABLE site (                                 -- 사업장
    site_id         BIGINT       NOT NULL,
    site_code       VARCHAR      NOT NULL,             -- 로그인 식별자 (유저가 입력). 정책 user-1-a.
    name            VARCHAR      NOT NULL,
    address         VARCHAR      NOT NULL,
    contact_number  VARCHAR      NOT NULL,
    created_at      TIMESTAMPTZ  NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ,
    PRIMARY KEY (site_id),
    CONSTRAINT uq_site_code UNIQUE (site_code)
);

CREATE TABLE "group" (                              -- 그룹  (예약어 → 쌍따옴표 필수)
    group_id    BIGINT       NOT NULL,
    site_id     BIGINT       NOT NULL,
    name        VARCHAR      NOT NULL,
    description TEXT,
    created_at  TIMESTAMPTZ  NOT NULL DEFAULT now(),
    updated_at  TIMESTAMPTZ,
    PRIMARY KEY (group_id),
    CONSTRAINT uq_group_site_name UNIQUE (site_id, name),
    CONSTRAINT fk_group_site FOREIGN KEY (site_id) REFERENCES site(site_id)
);


-- =============================================================
-- 도메인 2. 인증/유저 (Auth)
-- =============================================================

CREATE TABLE "user" (                               -- 유저  (예약어 → 쌍따옴표 필수)
    user_id         UUID         NOT NULL DEFAULT uuidv7(),
    site_id         BIGINT       NOT NULL,
    employee_number VARCHAR      NOT NULL,
    name            VARCHAR      NOT NULL,
    password_hash   VARCHAR      NOT NULL,
    authority       VARCHAR      NOT NULL,
    status          VARCHAR      NOT NULL DEFAULT 'ACTIVE',   -- 정책 user-2-d. 탈퇴/비활성 soft-delete.
    created_at      TIMESTAMPTZ  NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ,
    PRIMARY KEY (user_id),
    CONSTRAINT uq_user_site_employee UNIQUE (site_id, employee_number),
    CONSTRAINT ck_user_authority     CHECK (authority IN ('admin','manager','operator')),
    CONSTRAINT ck_user_status        CHECK (status    IN ('ACTIVE','INACTIVE','DELETED')),
    CONSTRAINT fk_user_site FOREIGN KEY (site_id) REFERENCES site(site_id)
);

CREATE TABLE device (                               -- 디바이스
    device_id                UUID         NOT NULL DEFAULT uuidv7(),
    site_id                  BIGINT       NOT NULL,
    install_id               VARCHAR      NOT NULL,
    device_name              VARCHAR      NOT NULL,
    device_type              VARCHAR      NOT NULL,
    status                   VARCHAR      NOT NULL,
    registered_by            UUID         NOT NULL,
    approved_by              UUID,
    approved_at              TIMESTAMPTZ,
    blocked_by               UUID,
    blocked_at               TIMESTAMPTZ,
    signature_count          INT          NOT NULL DEFAULT 0,
    failed_attempt_count     INT          NOT NULL DEFAULT 0,
    first_failed_attempt_at  TIMESTAMPTZ,
    webauthn_credential_id   VARCHAR,
    webauthn_public_key      TEXT,
    created_at               TIMESTAMPTZ  NOT NULL DEFAULT now(),
    updated_at               TIMESTAMPTZ,
    PRIMARY KEY (device_id),
    CONSTRAINT uq_device_install_id    UNIQUE (install_id),
    CONSTRAINT ck_device_status        CHECK (status IN ('PENDING','APPROVED','BLOCKED','REVOKED','REVOKED_PENDING_REAPPROVAL')),
    CONSTRAINT ck_device_type          CHECK (device_type IN ('MOBILE','PC','TABLET')),
    CONSTRAINT ck_device_approved      CHECK ((approved_by IS NULL AND approved_at IS NULL)
                                           OR (approved_by IS NOT NULL AND approved_at IS NOT NULL)),
    CONSTRAINT ck_device_blocked       CHECK ((blocked_by IS NULL AND blocked_at IS NULL)
                                           OR (blocked_by IS NOT NULL AND blocked_at IS NOT NULL)),
    CONSTRAINT ck_device_webauthn_when_approved
        CHECK (status <> 'APPROVED'
            OR (webauthn_credential_id IS NOT NULL AND webauthn_public_key IS NOT NULL)),
    CONSTRAINT fk_device_site          FOREIGN KEY (site_id)       REFERENCES site(site_id),
    CONSTRAINT fk_device_registered_by FOREIGN KEY (registered_by) REFERENCES "user"(user_id),
    CONSTRAINT fk_device_approved_by   FOREIGN KEY (approved_by)   REFERENCES "user"(user_id),
    CONSTRAINT fk_device_blocked_by    FOREIGN KEY (blocked_by)    REFERENCES "user"(user_id)
);

CREATE TABLE login_session (                        -- 로그인 세션
    client_session_id   UUID         NOT NULL DEFAULT uuidv7(),
    user_id             UUID         NOT NULL,
    device_id           UUID,
    session_token_hash  VARCHAR      NOT NULL,
    user_agent          VARCHAR      NOT NULL,
    created_at          TIMESTAMPTZ  NOT NULL DEFAULT now(),
    last_seen_at        TIMESTAMPTZ,
    expires_at          TIMESTAMPTZ  NOT NULL,
    revoked_at          TIMESTAMPTZ,
    revoked_reason      TEXT,
    PRIMARY KEY (client_session_id),
    CONSTRAINT uq_login_session_token  UNIQUE (session_token_hash),
    CONSTRAINT fk_login_session_user   FOREIGN KEY (user_id)   REFERENCES "user"(user_id),
    CONSTRAINT fk_login_session_device FOREIGN KEY (device_id) REFERENCES device(device_id)
);

CREATE TABLE mfa_factor (                           -- MFA 인증수단 (TOTP 전용. WebAuthn은 device 테이블, SMS는 1차 MVP 제외)
    mfa_factor_id     UUID         NOT NULL DEFAULT uuidv7(),
    user_id           UUID         NOT NULL,
    factor_type       VARCHAR      NOT NULL,
    secret_encrypted  VARCHAR      NOT NULL,
    display_name      VARCHAR,
    enabled           BOOLEAN      NOT NULL DEFAULT false,
    last_used_at      TIMESTAMPTZ,
    last_used_counter INT          NOT NULL DEFAULT 0,
    created_at        TIMESTAMPTZ  NOT NULL DEFAULT now(),
    updated_at        TIMESTAMPTZ,
    PRIMARY KEY (mfa_factor_id),
    CONSTRAINT ck_mfa_factor_type CHECK (factor_type IN ('TOTP')),
    CONSTRAINT fk_mfa_factor_user FOREIGN KEY (user_id) REFERENCES "user"(user_id)
);

CREATE TABLE mfa_recovery_code (                    -- MFA 복구코드
    mfa_recovery_code_id UUID         NOT NULL DEFAULT uuidv7(),
    user_id              UUID         NOT NULL,
    code_hash            VARCHAR      NOT NULL,
    used_at              TIMESTAMPTZ,
    created_at           TIMESTAMPTZ  NOT NULL DEFAULT now(),
    PRIMARY KEY (mfa_recovery_code_id),
    CONSTRAINT uq_mfa_recovery_code_hash UNIQUE (code_hash),
    CONSTRAINT fk_mfa_recovery_code_user FOREIGN KEY (user_id) REFERENCES "user"(user_id)
);


-- =============================================================
-- 도메인 3. 권한 매핑 (Roles) — 유저-그룹 매핑
-- =============================================================

CREATE TABLE user_group (                           -- 유저-그룹 매핑
    user_id    UUID         NOT NULL,
    group_id   BIGINT       NOT NULL,
    created_at TIMESTAMPTZ  NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, group_id),
    CONSTRAINT fk_user_group_user  FOREIGN KEY (user_id)  REFERENCES "user"(user_id),
    CONSTRAINT fk_user_group_group FOREIGN KEY (group_id) REFERENCES "group"(group_id)
);


-- =============================================================
-- 도메인 4. 로봇/그리퍼 (Robots)
--   순서: model → entity → assignment → status
-- =============================================================

CREATE TABLE robot_model (                          -- 로봇 기종
    robot_model_id              BIGINT          NOT NULL,
    manufacturer                VARCHAR         NOT NULL,
    model_name                  VARCHAR         NOT NULL,
    payload_kg                  DECIMAL(5,2)    NOT NULL,
    weight_kg                   DECIMAL(5,2)    NOT NULL,
    max_tcp_speed_mm_s          DECIMAL(10,3)   NOT NULL,
    max_tcp_acceleration_mm_s2  DECIMAL(10,3)   NOT NULL,
    model_3d_path               VARCHAR         NOT NULL,
    created_at                  TIMESTAMPTZ     NOT NULL DEFAULT now(),
    updated_at                  TIMESTAMPTZ,
    deleted_at                  TIMESTAMPTZ,                            -- soft-delete (운영 정책: 사용 중 모델 비활성화, MODEL-005 명세 의도)
    PRIMARY KEY (robot_model_id)
);
-- 활성 로봇 모델만 (manufacturer, model_name) 글로벌 UNIQUE (soft-delete된 모델은 제외)
CREATE UNIQUE INDEX uq_robot_model_name_active
  ON robot_model (manufacturer, model_name) WHERE deleted_at IS NULL;

CREATE TABLE gripper_model (                        -- 그리퍼 모델
    gripper_model_id        BIGINT          NOT NULL,
    manufacturer            VARCHAR         NOT NULL,
    model_name              VARCHAR         NOT NULL,
    payload_force_fit_kg    DECIMAL(5,2)    NOT NULL,
    stroke_mm               INT             NOT NULL,
    grip_force_min_n        DECIMAL(8,2)    NOT NULL,
    grip_force_max_n        DECIMAL(8,2)    NOT NULL,
    grip_speed_min_mm_s     INT             NOT NULL,
    grip_speed_max_mm_s     INT             NOT NULL,
    grip_width_ranges_json  JSONB           NOT NULL,
    weight_kg               DECIMAL(5,2)    NOT NULL,
    mount_type              VARCHAR         NOT NULL,
    created_at              TIMESTAMPTZ     NOT NULL DEFAULT now(),
    updated_at              TIMESTAMPTZ,
    deleted_at              TIMESTAMPTZ,                                -- soft-delete (운영 정책: 사용 중 모델 비활성화, robot_model과 대칭)
    PRIMARY KEY (gripper_model_id)
);
-- 활성 그리퍼 모델만 (manufacturer, model_name) 글로벌 UNIQUE (soft-delete된 모델은 제외)
CREATE UNIQUE INDEX uq_gripper_model_name_active
  ON gripper_model (manufacturer, model_name) WHERE deleted_at IS NULL;

CREATE TABLE robot (                                -- 등록된 실제 로봇
    -- group_id NULL 허용 (정책 RG-1, 2026-05-11): 로봇은 그룹에 귀속되지 않고 그룹 이동·재배정이 자유로움.
    --   NULL = 사이트 풀에 있지만 그룹 미배정 상태 (운영팀이 후속 배정).
    --   그룹 멤버십(user_group)과 robot.group_id 일치 여부는 어플리케이션이 권한 검증 시 사용.
    robot_id            BIGINT       NOT NULL,
    group_id            BIGINT,                                              -- NULL 허용 (RG-1)
    robot_model_id      BIGINT       NOT NULL,
    serial_number       VARCHAR      NOT NULL,
    name                VARCHAR      NOT NULL,
    mqtt_topic          VARCHAR,
    firmware_version    VARCHAR,
    installed_at        TIMESTAMPTZ,
    last_maintenance_at TIMESTAMPTZ,
    created_at          TIMESTAMPTZ  NOT NULL DEFAULT now(),
    updated_at          TIMESTAMPTZ,
    deleted_at          TIMESTAMPTZ,
    PRIMARY KEY (robot_id),
    CONSTRAINT fk_robot_group       FOREIGN KEY (group_id)       REFERENCES "group"(group_id),
    CONSTRAINT fk_robot_robot_model FOREIGN KEY (robot_model_id) REFERENCES robot_model(robot_model_id)
);
-- 활성 로봇 시리얼만 글로벌 UNIQUE (soft-delete된 로봇은 제외)
CREATE UNIQUE INDEX uq_robot_serial_active
  ON robot (serial_number) WHERE deleted_at IS NULL;
-- 그룹 내 로봇 이름 중복 방지 (그룹 배정된 로봇만, NULL 그룹은 이름 중복 허용 — 사이트 풀)
CREATE UNIQUE INDEX uq_robot_group_name_active
  ON robot (group_id, name) WHERE group_id IS NOT NULL AND deleted_at IS NULL;
-- mqtt_topic 은 로봇별 MQTT 라우팅 키 — 활성 실 로봇 간 글로벌 UNIQUE (교차제어 방지).
-- SIM 로봇은 mqtt_topic NULL 이라 제외 (MQTT 미사용, 다중 NULL 허용).
CREATE UNIQUE INDEX uq_robot_mqtt_topic_active
  ON robot (mqtt_topic) WHERE mqtt_topic IS NOT NULL AND deleted_at IS NULL;

CREATE TABLE gripper (                              -- 실제 그리퍼
    gripper_id          BIGINT       NOT NULL,
    gripper_model_id    BIGINT       NOT NULL,
    site_id             BIGINT       NOT NULL,
    serial_number       VARCHAR      NOT NULL,
    firmware_version    VARCHAR,
    is_external_grip    VARCHAR,
    is_finger_inward    VARCHAR,
    -- 연결 상태는 gripper_status.connection_status (BOOLEAN, 1:1) 에서 단일 관리.
    -- robot 도메인 패턴 대칭 (robot 테이블엔 상태 컬럼 없음, robot_status로 모음).
    registered_at       TIMESTAMPTZ,
    created_at          TIMESTAMPTZ  NOT NULL DEFAULT now(),
    updated_at          TIMESTAMPTZ,
    deleted_at          TIMESTAMPTZ,
    PRIMARY KEY (gripper_id),
    CONSTRAINT fk_gripper_gripper_model FOREIGN KEY (gripper_model_id) REFERENCES gripper_model(gripper_model_id),
    CONSTRAINT fk_gripper_site          FOREIGN KEY (site_id)          REFERENCES site(site_id)
);
-- 활성 그리퍼 시리얼만 글로벌 UNIQUE (soft-delete된 그리퍼는 제외)
CREATE UNIQUE INDEX uq_gripper_serial_active
  ON gripper (serial_number) WHERE deleted_at IS NULL;

CREATE TABLE robot_gripper_assignment (             -- 로봇-그리퍼 부착/탈착 이벤트 로그
    robot_gripper_assignment_id BIGINT       NOT NULL,
    robot_id                    BIGINT       NOT NULL,
    gripper_id                  BIGINT       NOT NULL,
    user_id                     UUID         NOT NULL,
    work_type                   BOOLEAN      NOT NULL,    -- true=부착, false=탈착
    created_at                  TIMESTAMPTZ  NOT NULL DEFAULT now(),
    PRIMARY KEY (robot_gripper_assignment_id),
    CONSTRAINT fk_rga_robot   FOREIGN KEY (robot_id)   REFERENCES robot(robot_id),
    CONSTRAINT fk_rga_gripper FOREIGN KEY (gripper_id) REFERENCES gripper(gripper_id),
    CONSTRAINT fk_rga_user    FOREIGN KEY (user_id)    REFERENCES "user"(user_id)
);

CREATE TABLE robot_status (                         -- 현재 로봇 상태 (1:1)
    robot_id                    BIGINT       NOT NULL,
    robot_gripper_assignment_id BIGINT,                                  -- 그리퍼 미부착 시 NULL
    user_id                     UUID         NOT NULL,
    connection_status           BOOLEAN      NOT NULL,
    operation_status            VARCHAR      NOT NULL,
    -- Free Drive (수동 가이드) 모드 (ROBOT-015/016/017 의존)
    free_drive_active           BOOLEAN      NOT NULL DEFAULT false,
    free_drive_started_at       TIMESTAMPTZ,
    free_drive_started_by       UUID,
    free_drive_expires_at       TIMESTAMPTZ,
    updated_at                  TIMESTAMPTZ  NOT NULL DEFAULT now(),
    PRIMARY KEY (robot_id),
    CONSTRAINT ck_robot_operation_status
        -- MAINTENANCE: 정비 모드. 이 상태에서만 DRAFT recipe 실행 허용 (운영 정책 1-a).
        -- FAULT: admin 이 "고장"으로 명시 마킹 (대시보드 오류 분류). DRAFT/작업 실행 불가.
        CHECK (operation_status IN ('IDLE','RUNNING','PAUSED','STOPPED','ERROR','MAINTENANCE','FAULT')),
    CONSTRAINT ck_robot_free_drive_consistency
        -- Free Drive 활성 시 started_at·started_by 모두 NOT NULL, 비활성 시 모두 NULL 강제
        CHECK ((free_drive_active = false AND free_drive_started_at IS NULL AND free_drive_started_by IS NULL)
            OR (free_drive_active = true  AND free_drive_started_at IS NOT NULL AND free_drive_started_by IS NOT NULL)),
    CONSTRAINT fk_robot_status_robot      FOREIGN KEY (robot_id)                    REFERENCES robot(robot_id),
    CONSTRAINT fk_robot_status_assignment FOREIGN KEY (robot_gripper_assignment_id) REFERENCES robot_gripper_assignment(robot_gripper_assignment_id),
    CONSTRAINT fk_robot_status_user       FOREIGN KEY (user_id)                     REFERENCES "user"(user_id),
    CONSTRAINT fk_robot_status_free_drive FOREIGN KEY (free_drive_started_by)       REFERENCES "user"(user_id)
);
-- Free Drive 만료 워커 폴링용 부분 인덱스 (5초 주기 SELECT WHERE free_drive_active=true AND free_drive_expires_at < now())
CREATE INDEX ix_robot_status_free_drive_expiry
  ON robot_status (free_drive_expires_at) WHERE free_drive_active = true;

CREATE TABLE gripper_status (                       -- 그리퍼 현재 상태 (1:1)
    gripper_id        BIGINT       NOT NULL,
    connection_status BOOLEAN      NOT NULL,
    updated_by        UUID,
    updated_at        TIMESTAMPTZ  NOT NULL DEFAULT now(),
    PRIMARY KEY (gripper_id),
    CONSTRAINT fk_gripper_status_gripper    FOREIGN KEY (gripper_id) REFERENCES gripper(gripper_id),
    CONSTRAINT fk_gripper_status_updated_by FOREIGN KEY (updated_by) REFERENCES "user"(user_id)
);


-- =============================================================
-- 도메인 5. 레시피/작업 (Jobs)
-- =============================================================

CREATE TABLE recipe (                               -- 레시피 (옛 jobs 대체)
    recipe_id   BIGINT       NOT NULL,
    site_id     BIGINT       NOT NULL,
    name        VARCHAR      NOT NULL,
    description TEXT,
    status      VARCHAR      NOT NULL,                  -- 작성 라이프사이클: DRAFT / PUBLISHED / ARCHIVED
    smartskill  BOOLEAN      NOT NULL DEFAULT false,    -- 빠른실행 카드 등록 여부 (true=실시간 제어 패널의 빠른실행에 노출)
    recipe_type       VARCHAR NOT NULL,                 -- 레시피종류
    motion_type       VARCHAR,                          -- 이동종류 (MOVEL/MOVEJ)
    approach_offset_z INT,                              -- 여유높이
    grip_width        INT,                              -- 잡을 폭
    release_width     INT,                              -- 놓을 폭
    grip_force        INT,                              -- 잡는 힘
    home              BIGINT,                           -- 기본자세 waypoint_id
    source            BIGINT,                           -- 집을위치 waypoint_id
    target            BIGINT  NOT NULL,                 -- 놓을위치 waypoint_id
    created_by  UUID         NOT NULL,
    copy_from   BIGINT,                                 -- 복제 출처 (자기 참조 recipe_id)
    created_at  TIMESTAMPTZ  NOT NULL DEFAULT now(),
    PRIMARY KEY (recipe_id),
    CONSTRAINT uq_recipe_site_name    UNIQUE (site_id, name),
    CONSTRAINT ck_recipe_status       CHECK (status IN ('DRAFT','PUBLISHED','ARCHIVED')),
    CONSTRAINT ck_recipe_motion_type  CHECK (motion_type IS NULL OR motion_type IN ('MOVEL','MOVEJ')),
    CONSTRAINT ck_recipe_no_self_copy CHECK (copy_from IS NULL OR copy_from <> recipe_id),
    CONSTRAINT fk_recipe_site         FOREIGN KEY (site_id)    REFERENCES site(site_id),
    CONSTRAINT fk_recipe_created_by   FOREIGN KEY (created_by) REFERENCES "user"(user_id),
    CONSTRAINT fk_recipe_copy_from    FOREIGN KEY (copy_from)  REFERENCES recipe(recipe_id)
);

CREATE TABLE waypoint (                             -- 작업 좌표 풀 (재사용 가능 TCP 위치 + 회전)
    waypoint_id BIGINT        NOT NULL,
    site_id     BIGINT        NOT NULL,
    name        VARCHAR       NOT NULL,
    pos_x       NUMERIC(10,3) NOT NULL,
    pos_y       NUMERIC(10,3) NOT NULL,
    pos_z       NUMERIC(10,3) NOT NULL,
    rot_x       NUMERIC(10,3) NOT NULL,
    rot_y       NUMERIC(10,3) NOT NULL,
    rot_z       NUMERIC(10,3) NOT NULL,
    created_by  UUID          NOT NULL,
    created_at  TIMESTAMPTZ   NOT NULL DEFAULT now(),
    deleted_at  TIMESTAMPTZ,
    PRIMARY KEY (waypoint_id),
    CONSTRAINT fk_waypoint_site       FOREIGN KEY (site_id)    REFERENCES site(site_id),
    CONSTRAINT fk_waypoint_created_by FOREIGN KEY (created_by) REFERENCES "user"(user_id)
);

CREATE UNIQUE INDEX uq_waypoint_site_name_active
  ON waypoint (site_id, name) WHERE deleted_at IS NULL;

CREATE TABLE robot_recipe (                         -- 로봇-레시피 할당 매핑 (실행 인스턴스 아님)
    -- 한 로봇에 실행 가능한 레시피들을 N:M으로 연결. user_id = 할당한 사람.
    -- 실행 이력은 robot_recipe_id를 참조하는 recipe_log 시계열에 기록 (status 컬럼).
    -- 같은 (robot_id, recipe_id) 재할당은 UNIQUE 제약으로 차단 — 어플리케이션이 기존 행 재사용.
    robot_recipe_id BIGINT       NOT NULL,
    robot_id        BIGINT       NOT NULL,
    recipe_id       BIGINT       NOT NULL,
    user_id         UUID         NOT NULL,                -- 할당한 사람 (실행자 아님)
    created_at      TIMESTAMPTZ  NOT NULL DEFAULT now(),
    PRIMARY KEY (robot_recipe_id),
    CONSTRAINT uq_robot_recipe_pair   UNIQUE (robot_id, recipe_id),
    CONSTRAINT fk_robot_recipe_robot  FOREIGN KEY (robot_id)  REFERENCES robot(robot_id),
    -- ON DELETE RESTRICT: recipe ARCHIVED 시에도 robot_recipe 행 유지 (이력 보존, 운영 정책 2-b).
    -- 실행 차단은 어플리케이션이 recipe.status='ARCHIVED'를 사전 체크.
    CONSTRAINT fk_robot_recipe_recipe FOREIGN KEY (recipe_id) REFERENCES recipe(recipe_id) ON DELETE RESTRICT,
    CONSTRAINT fk_robot_recipe_user   FOREIGN KEY (user_id)   REFERENCES "user"(user_id)
);


-- =============================================================
-- 도메인 6. 로그 (Executions / Monitoring)
-- =============================================================

CREATE TABLE user_log (                             -- 유저 로그
    -- log_type: 이벤트 발생 도메인(테이블 카테고리). alert 라우팅 기반.
    -- title:    구체 액션 라벨 (예: log_type='LOGIN', title='LOGIN_FAILED').
    -- content:  JSON 상세 (대상 ID, 변경 전후 값 등).
    log_id     BIGINT       NOT NULL,
    group_id   BIGINT       NOT NULL,
    user_id    UUID         NOT NULL,
    log_type   VARCHAR      NOT NULL,
    title      VARCHAR      NOT NULL,
    content    TEXT,
    severity   VARCHAR      NOT NULL,
    created_at TIMESTAMPTZ  NOT NULL DEFAULT now(),
    PRIMARY KEY (log_id),
    CONSTRAINT ck_user_log_severity CHECK (severity IN ('INFO','WARN','ERROR','CRITICAL')),
    CONSTRAINT ck_user_log_type     CHECK (log_type IN
        ('USER','LOGIN','MFA','DEVICE','SITE','GROUP','ROBOT','RECIPE','AUDIT')),
    CONSTRAINT fk_user_log_group FOREIGN KEY (group_id) REFERENCES "group"(group_id),
    CONSTRAINT fk_user_log_user  FOREIGN KEY (user_id)  REFERENCES "user"(user_id)
);

CREATE TABLE recipe_log (        -- 로봇 작업 실행 로그 (robot_recipe 할당 매핑을 통한 실행 이력)
    -- robot_recipe_id로 "어느 로봇에서 어느 레시피를" 식별, user_id로 "누가 실행했는지" 추적.
    -- status: 실행 상태 시계열. EXEC-001/002의 status 응답 필드를 직접 매핑.
    log_id          BIGINT       NOT NULL,
    robot_recipe_id BIGINT       NOT NULL,
    user_id         UUID         NOT NULL,                -- 실행자 (robot_recipe.user_id = 할당자와 다를 수 있음)
    title           VARCHAR      NOT NULL,
    content         TEXT,
    severity        VARCHAR      NOT NULL,
    status          VARCHAR      NOT NULL,                -- 실행 상태: RUNNING / SUCCESS / FAILED / STOPPED / PAUSED
    created_at      TIMESTAMPTZ  NOT NULL DEFAULT now(),
    PRIMARY KEY (log_id),
    CONSTRAINT ck_recipe_log_severity     CHECK (severity IN ('INFO','WARN','ERROR','CRITICAL')),
    CONSTRAINT ck_recipe_log_status       CHECK (status   IN ('RUNNING','SUCCESS','FAILED','STOPPED','PAUSED')),
    CONSTRAINT fk_recipe_log_robot_recipe FOREIGN KEY (robot_recipe_id) REFERENCES robot_recipe(robot_recipe_id),
    CONSTRAINT fk_recipe_log_user         FOREIGN KEY (user_id)         REFERENCES "user"(user_id)
);


-- =============================================================
-- 도메인 7. 알림 (Alerts)
-- =============================================================

CREATE TABLE alert (                                -- 알림
    -- sender_id: 발신자 식별자 (정책 AL-2, 2026-05-11).
    --   시스템 발신   : 'SYSTEM' 리터럴 (장비 오류·E-Stop·자동 해제 등 자동 생성 알림)
    --   admin/manager: user.user_id UUID를 문자열로 (ANNOUNCEMENT 공지 발송자)
    --   FK 제약 없음 — 'SYSTEM'은 user 테이블에 없으므로.
    -- log_id + log_type: 근거 데이터 polymorphic 참조 (USER_LOG → user_log.log_id, RECIPE_LOG → recipe_log.log_id).
    --   같은 log_id 값이라도 log_type으로 어느 테이블에서 왔는지 확인. 앱 레벨 무결성.
    -- 메타 필드(siteId/robotId/executionId/jobId/stepOrder/errorCode 등)는 alert에 컬럼 추가하지 않음.
    --   ALERT-001 응답 시 백엔드가 log_id+log_type으로 user_log/recipe_log 조인하여 펼침.
    -- ANNOUNCEMENT 대상(targetUserId/targetGroupId)도 alert에 저장 X — alert_receiver 펼침으로 충분.
    alert_id    BIGINT       NOT NULL,
    sender_id   VARCHAR      NOT NULL,               -- 'SYSTEM' 또는 user.user_id UUID 문자열
    log_id      BIGINT,                              -- log_type에 따라 user_log 또는 recipe_log 참조 (polymorphic)
    log_type    VARCHAR,                             -- 'USER_LOG' | 'RECIPE_LOG' (discriminator)
    alert_type  VARCHAR      NOT NULL,
    severity    VARCHAR      NOT NULL,
    title       VARCHAR      NOT NULL,
    content     TEXT,
    created_at  TIMESTAMPTZ  NOT NULL DEFAULT now(),
    PRIMARY KEY (alert_id),
    CONSTRAINT ck_alert_severity CHECK (severity IN ('INFO','WARN','ERROR','CRITICAL')),
    CONSTRAINT ck_alert_log_type CHECK (log_type IS NULL OR log_type IN ('USER_LOG','RECIPE_LOG'))
);

CREATE TABLE alert_receiver (                       -- 알림 수신자
    alert_receiver_id BIGINT       NOT NULL,
    alert_id          BIGINT       NOT NULL,
    user_id           UUID         NOT NULL,
    is_read           BOOLEAN      NOT NULL DEFAULT false,
    read_at           TIMESTAMPTZ,
    PRIMARY KEY (alert_receiver_id),
    CONSTRAINT uq_alert_receiver       UNIQUE (alert_id, user_id),
    CONSTRAINT ck_alert_read_consistency
        CHECK ((is_read = false AND read_at IS NULL)
            OR (is_read = true  AND read_at IS NOT NULL)),
    CONSTRAINT fk_alert_receiver_alert FOREIGN KEY (alert_id) REFERENCES alert(alert_id),
    CONSTRAINT fk_alert_receiver_user  FOREIGN KEY (user_id)  REFERENCES "user"(user_id)
);
