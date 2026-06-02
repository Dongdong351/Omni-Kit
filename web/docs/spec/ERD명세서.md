# 웹 ERD 명세서

> 본 문서는 [`omni-kit.sql`](./omni-kit.sql) (PostgreSQL 18+ / pg_uuidv7 확장 기반)을 기준으로 한 ERD 명세서이다.
> 이전 버전(블록코딩 / AI Agent / 임베딩 / 다중 사이트 멤버십 / RobotFeature 매트릭스 / 안전 한계 / I/O 매핑 / 음성 로그 / 알림 채널·배송 등)에서 다룬 보조 테이블은 1차 MVP 범위 축소로 제거되었다.

## 1. 문서 개요

### 1.1 목적
서비스의 주요 데이터를 관계형 DB 관점에서 재정의하고, 엔티티 간 관계·PK/FK·컬럼 속성·상태값 표준을 한곳에 모은다. SQL 스키마와의 **단일 진실 공급원(SSOT)** 은 `omni-kit.sql`이며 본 문서는 그것의 사람-친화적 사양서이다.

### 1.2 식별자 기준
- 식별자는 **두 가지 전략을 병행**한다.
  - **BIGINT (시퀀스 기반)**: `site`, `group`, `robot_model`, `gripper_model`, `robot`, `gripper`, `recipe`, `step`, `recipe_step`, `robot_recipe`, `robot_gripper_assignment`, `user_log`, `recipe_log`, `alert`, `alert_receiver` — 운영 데이터·연속 증가·집계 친화적인 도메인.
  - **UUID v7 (`uuidv7()` 기본값)**: `user`, `device`, `login_session`, `mfa_factor`, `mfa_recovery_code` — 보안/외부 노출이 잦거나 분산 발급이 필요한 도메인.
- UUID v7은 시간 기반 정렬 특성을 가져 인덱스 효율과 최신순 조회가 우수하다. PostgreSQL 18+의 내장 `uuidv7()` 또는 13~17 환경에서는 `pg_uuidv7` 확장이 필요하다.
- 물리 컬럼명은 `snake_case`, API/화면 DTO는 `camelCase`로 노출한다 (예: `user_id` ↔ `userId`).

### 1.3 설계 기준
- 권한은 사업장(`site`) 내 역할(`user.authority` ∈ `admin`, `manager`, `operator`)로 단순화한다. 별도 RBAC 테이블·다중 사이트 멤버십·전역 역할은 1차 MVP에서 다루지 않는다.
- 한 사용자는 한 사업장에 1:N으로 그룹(`user_group`)에 매핑된다.
- 작업 데이터는 `recipe` (제품/시나리오) → `recipe_step` (순서) → `step` (재사용 가능한 단계) → `robot_recipe` (실행 인스턴스) 4단계로 정규화한다.
- 로봇 상태(`robot_status`)와 그리퍼 상태(`gripper_status`)는 항상 최신값만 1:1로 유지한다. 이력은 작업 로그(`recipe_log`)와 활동 로그(`user_log`)에 남긴다.
- 인증 디바이스는 사이트 단위로 사전 등록(`device`) → admin 승인 → WebAuthn 자격증명을 동일 행에 영속한다. 2차 MVP의 별도 정책/이력 테이블은 폐기.
- MFA는 TOTP만 별도 factor 행으로 관리하고, WebAuthn은 `device` 테이블에 통합되어 별도 factor 행을 만들지 않는다. SMS MFA는 SIM swap 등 보안 약점과 외부 인프라 의존성으로 1차 MVP 범위에서 제외 (CHECK 제약은 `TOTP` 단일 값).
- 알림은 `alert` 본체 + `alert_receiver` 다대다(수신자별 read 상태)로 펼친다. log → alert는 polymorphic(`log_type` 디스크리미네이터, 값 `USER_LOG` 또는 `RECIPE_LOG`)로 user_log / recipe_log 어느 쪽도 참조 가능 (앱 레벨 무결성).
- 예약어 `user`, `group`은 PostgreSQL에서 식별자 충돌을 피하기 위해 항상 쌍따옴표(`"user"`, `"group"`)로 인용한다.
- 활성 행만 글로벌 UNIQUE인 컬럼(`robot.serial_number`, `gripper.serial_number`)은 `WHERE deleted_at IS NULL` 부분 인덱스로 제약한다.

### 1.4 7개 도메인
| # | 도메인 | 핵심 테이블 |
|---|---|---|
| 1 | 사이트 | `site`, `group` |
| 2 | 인증/유저 | `user`, `device`, `login_session`, `mfa_factor`, `mfa_recovery_code` |
| 3 | 권한 매핑 | `user_group` |
| 4 | 로봇/그리퍼 | `robot_model`, `gripper_model`, `robot`, `gripper`, `robot_gripper_assignment`, `robot_status`, `gripper_status` |
| 5 | 레시피/작업 | `recipe`, `step`, `recipe_step`, `robot_recipe` |
| 6 | 로그 | `user_log`, `recipe_log` |
| 7 | 알림 | `alert`, `alert_receiver` |

## 2. 엔티티 관계 요약

- 한 개의 사업장(`site`)은 다수의 그룹(`group`), 사용자, 로봇, 디바이스, 그리퍼, 레시피, 알림을 가진다.
- 한 개의 그룹은 한 사이트에 속하며 다수 사용자(`user_group`)와 다수 로봇을 보유한다.
- 한 명의 사용자(`user`)는 한 사이트 소속이며, 다수 그룹에 매핑(`user_group`), 다수 로그인 세션(`login_session`), 다수 MFA 수단·복구코드(`mfa_factor`, `mfa_recovery_code`), 다수 디바이스(`device`)를 가진다.
- 한 개의 디바이스는 등록자(`registered_by`) / 승인자(`approved_by`) / 차단자(`blocked_by`) 세 명의 사용자와 연결되며, 승인 시 WebAuthn 자격증명을 같은 행에 보관한다.
- 한 개의 로봇 모델(`robot_model`)은 다수 로봇 인스턴스(`robot`)에서 사용된다.
- 한 개의 그리퍼 모델(`gripper_model`)은 다수 그리퍼 인스턴스(`gripper`)에서 사용된다.
- 한 대의 로봇은 1:1로 현재 상태(`robot_status`)를 가지며, 그리퍼 부착/탈착 이벤트(`robot_gripper_assignment`)는 다대다 이력 형태로 누적된다.
- 한 대의 그리퍼는 1:1로 현재 상태(`gripper_status`)를 가진다.
- 한 개의 레시피(`recipe`)는 다수 단계(`step`)를 `recipe_step` 순서표로 연결하며, 자기 참조(`copy_from`)로 복제 출처를 남긴다.
- 한 대의 로봇은 다수의 레시피 실행(`robot_recipe`)을 누적하고, 각 실행은 한 명의 작업자(`user_id`)에 귀속된다.
- 사용자 활동 로그(`user_log`)와 레시피 실행 로그(`recipe_log`)는 알림(`alert`)에 polymorphic 참조(`log_type` ∈ `USER_LOG`/`RECIPE_LOG`)로 연결되며, 알림은 다수 수신자(`alert_receiver`)로 펼쳐져 사용자별 읽음 처리된다.

## 3. ERD

```mermaid
erDiagram
    site ||--o{ "group" : contains
    site ||--o{ "user" : owns
    site ||--o{ device : registers
    site ||--o{ gripper : owns
    site ||--o{ recipe : owns
    "group" ||--o{ user_group : maps
    "group" ||--o{ robot : scopes
    "group" ||--o{ user_log : groups
    "user" ||--o{ user_group : belongs_to
    "user" ||--o{ login_session : has
    "user" ||--o{ mfa_factor : has
    "user" ||--o{ mfa_recovery_code : has
    "user" ||--o{ device : registered
    "user" ||--o{ recipe : creates
    "user" ||--o{ robot_recipe : runs
    "user" ||--o{ robot_gripper_assignment : performs
    "user" ||--o{ robot_status : last_updated_by
    "user" ||--o{ gripper_status : last_updated_by
    "user" ||--o{ user_log : actor
    "user" ||--o{ recipe_log : actor
    "user" ||--o{ alert : owns
    "user" ||--o{ alert_receiver : receives
    device ||--o{ login_session : authenticates

    robot_model ||--o{ robot : applies_to
    gripper_model ||--o{ gripper : applies_to
    robot ||--o{ robot_gripper_assignment : has
    gripper ||--o{ robot_gripper_assignment : has
    robot ||--|| robot_status : has
    gripper ||--|| gripper_status : has
    robot_gripper_assignment ||--o{ robot_status : current_attached

    robot ||--o{ robot_recipe : runs
    recipe ||--o{ recipe_step : has
    step  ||--o{ recipe_step : in
    recipe ||--o{ robot_recipe : executed_as
    recipe ||--o{ recipe : copy_from
    robot_recipe ||--o{ recipe_log : produces

    alert ||--o{ alert_receiver : expands_to

    site {
        BIGINT site_id PK
        VARCHAR name
        VARCHAR address
        VARCHAR contact_number
        TIMESTAMPTZ created_at
        TIMESTAMPTZ updated_at
    }

    group {
        BIGINT group_id PK
        BIGINT site_id FK
        VARCHAR name
        TEXT description
        TIMESTAMPTZ created_at
        TIMESTAMPTZ updated_at
    }

    user {
        UUID user_id PK
        BIGINT site_id FK
        VARCHAR employee_number
        VARCHAR name
        VARCHAR password_hash
        VARCHAR authority
        TIMESTAMPTZ created_at
        TIMESTAMPTZ updated_at
    }

    device {
        UUID device_id PK
        BIGINT site_id FK
        VARCHAR install_id UK
        VARCHAR device_name
        VARCHAR device_type
        VARCHAR status
        UUID registered_by FK
        UUID approved_by FK
        TIMESTAMPTZ approved_at
        UUID blocked_by FK
        TIMESTAMPTZ blocked_at
        INT signature_count
        INT failed_attempt_count
        TIMESTAMPTZ first_failed_attempt_at
        VARCHAR webauthn_credential_id
        TEXT webauthn_public_key
        TIMESTAMPTZ created_at
        TIMESTAMPTZ updated_at
    }

    login_session {
        UUID client_session_id PK
        UUID user_id FK
        UUID device_id FK
        VARCHAR session_token_hash UK
        VARCHAR user_agent
        TIMESTAMPTZ created_at
        TIMESTAMPTZ last_seen_at
        TIMESTAMPTZ expires_at
        TIMESTAMPTZ revoked_at
        TEXT revoked_reason
    }

    mfa_factor {
        UUID mfa_factor_id PK
        UUID user_id FK
        VARCHAR factor_type
        VARCHAR secret_encrypted
        VARCHAR display_name
        BOOLEAN enabled
        TIMESTAMPTZ last_used_at
        INT last_used_counter
        TIMESTAMPTZ created_at
        TIMESTAMPTZ updated_at
    }

    mfa_recovery_code {
        UUID mfa_recovery_code_id PK
        UUID user_id FK
        VARCHAR code_hash UK
        TIMESTAMPTZ used_at
        TIMESTAMPTZ created_at
    }

    user_group {
        UUID user_id PK,FK
        BIGINT group_id PK,FK
        TIMESTAMPTZ created_at
    }

    robot_model {
        BIGINT robot_model_id PK
        VARCHAR manufacturer
        VARCHAR model_name
        DECIMAL payload_kg
        DECIMAL weight_kg
        DECIMAL max_tcp_speed_mm_s
        DECIMAL max_tcp_acceleration_mm_s2
        VARCHAR model_3d_path
        TIMESTAMPTZ created_at
        TIMESTAMPTZ updated_at
        TIMESTAMPTZ deleted_at
    }

    gripper_model {
        BIGINT gripper_model_id PK
        VARCHAR manufacturer
        VARCHAR model_name
        DECIMAL payload_force_fit_kg
        INT stroke_mm
        DECIMAL grip_force_min_n
        DECIMAL grip_force_max_n
        INT grip_speed_min_mm_s
        INT grip_speed_max_mm_s
        JSONB grip_width_ranges_json
        DECIMAL weight_kg
        VARCHAR mount_type
        TIMESTAMPTZ created_at
        TIMESTAMPTZ updated_at
        TIMESTAMPTZ deleted_at
    }

    robot {
        BIGINT robot_id PK
        BIGINT group_id FK
        BIGINT robot_model_id FK
        VARCHAR serial_number
        VARCHAR name
        VARCHAR mqtt_topic
        VARCHAR firmware_version
        TIMESTAMPTZ installed_at
        TIMESTAMPTZ last_maintenance_at
        TIMESTAMPTZ created_at
        TIMESTAMPTZ updated_at
        TIMESTAMPTZ deleted_at
    }

    gripper {
        BIGINT gripper_id PK
        BIGINT gripper_model_id FK
        BIGINT site_id FK
        VARCHAR serial_number
        VARCHAR firmware_version
        VARCHAR is_external_grip
        VARCHAR is_finger_inward
        TIMESTAMPTZ registered_at
        TIMESTAMPTZ created_at
        TIMESTAMPTZ updated_at
        TIMESTAMPTZ deleted_at
    }

    robot_gripper_assignment {
        BIGINT robot_gripper_assignment_id PK
        BIGINT robot_id FK
        BIGINT gripper_id FK
        UUID user_id FK
        BOOLEAN work_type
        TIMESTAMPTZ created_at
    }

    robot_status {
        BIGINT robot_id PK,FK
        BIGINT robot_gripper_assignment_id FK
        UUID user_id FK
        BOOLEAN connection_status
        VARCHAR operation_status
        BOOLEAN free_drive_active
        TIMESTAMPTZ free_drive_started_at
        UUID free_drive_started_by FK
        TIMESTAMPTZ free_drive_expires_at
        TIMESTAMPTZ updated_at
    }

    gripper_status {
        BIGINT gripper_id PK,FK
        BOOLEAN connection_status
        UUID updated_by FK
        TIMESTAMPTZ updated_at
    }

    recipe {
        BIGINT recipe_id PK
        BIGINT site_id FK
        VARCHAR name
        TEXT description
        VARCHAR status
        BOOLEAN smartskill
        UUID created_by FK
        BIGINT copy_from FK
        TIMESTAMPTZ created_at
    }

    step {
        BIGINT step_id PK
        VARCHAR name
        VARCHAR action_type
        VARCHAR motion_type
        INT motor1
        INT motor2
        INT motor3
        INT motor4
        INT motor5
        INT motor6
        TIMESTAMPTZ created_at
    }

    recipe_step {
        BIGINT recipe_id PK,FK
        BIGINT step_id PK,FK
        INT step_order
        TIMESTAMPTZ created_at
    }

    robot_recipe {
        BIGINT robot_recipe_id PK
        BIGINT robot_id FK
        BIGINT recipe_id FK
        UUID user_id FK
        TIMESTAMPTZ created_at
    }

    user_log {
        BIGINT log_id PK
        BIGINT group_id FK
        UUID user_id FK
        VARCHAR log_type
        VARCHAR title
        TEXT content
        VARCHAR severity
        TIMESTAMPTZ created_at
    }

    recipe_log {
        BIGINT log_id PK
        BIGINT robot_recipe_id FK
        UUID user_id FK
        VARCHAR title
        TEXT content
        VARCHAR severity
        TIMESTAMPTZ created_at
    }

    alert {
        BIGINT alert_id PK
        UUID user_id FK
        BIGINT log_id
        VARCHAR log_type
        VARCHAR alert_type
        VARCHAR severity
        VARCHAR title
        TEXT content
        TIMESTAMPTZ created_at
    }

    alert_receiver {
        BIGINT alert_receiver_id PK
        BIGINT alert_id FK
        UUID user_id FK
        BOOLEAN is_read
        TIMESTAMPTZ read_at
    }
```

## 4. 엔티티 상세

### 도메인 1. 사이트 (Sites)

#### 4.1 site
사업장 본체. 모든 도메인 데이터의 루트 컨테이너 역할.

| 컬럼명 | 타입 | 제약조건 | 설명 |
|---|---|---|---|
| site_id | BIGINT | PK | 사업장 식별자 (시퀀스) |
| name | VARCHAR | NOT NULL | 사업장명 |
| address | VARCHAR | NOT NULL | 주소 |
| contact_number | VARCHAR | NOT NULL | 연락처 |
| created_at | TIMESTAMPTZ | NOT NULL, DEFAULT now() | 생성 시각 |
| updated_at | TIMESTAMPTZ | NULL | 갱신 시각 |

#### 4.2 group (예약어)
사업장 내부 작업 그룹. 로봇 범위·매니저·작업자의 묶음 단위.

| 컬럼명 | 타입 | 제약조건 | 설명 |
|---|---|---|---|
| group_id | BIGINT | PK | 그룹 식별자 |
| site_id | BIGINT | NOT NULL, FK → site | 소속 사업장 |
| name | VARCHAR | NOT NULL | 그룹명 (사이트 내 UNIQUE) |
| description | TEXT | NULL | 설명 |
| created_at | TIMESTAMPTZ | NOT NULL, DEFAULT now() | |
| updated_at | TIMESTAMPTZ | NULL | |

제약: `UNIQUE (site_id, name)` — 같은 사이트 내 그룹명 중복 금지.

---

### 도메인 2. 인증/유저 (Auth)

#### 4.3 user (예약어)
시스템 사용자. 한 사용자는 한 사업장에 소속.

| 컬럼명 | 타입 | 제약조건 | 설명 |
|---|---|---|---|
| user_id | UUID | PK, DEFAULT uuidv7() | 사용자 식별자 |
| site_id | BIGINT | NOT NULL, FK → site | 소속 사업장 |
| employee_number | VARCHAR | NOT NULL | 사번 (사이트 내 UNIQUE) |
| name | VARCHAR | NOT NULL | 이름 |
| password_hash | VARCHAR | NOT NULL | BCrypt 해시 |
| authority | VARCHAR | NOT NULL, CHECK | 권한 (`admin` / `manager` / `operator`) |
| created_at | TIMESTAMPTZ | NOT NULL, DEFAULT now() | |
| updated_at | TIMESTAMPTZ | NULL | |

제약:
- `UNIQUE (site_id, employee_number)` — 사이트 내 사번 중복 금지.
- `CHECK authority IN ('admin','manager','operator')`.

#### 4.4 device
인증 가능한 클라이언트 디바이스. 등록·승인·WebAuthn 자격증명을 한 행에서 관리.

| 컬럼명 | 타입 | 제약조건 | 설명 |
|---|---|---|---|
| device_id | UUID | PK, DEFAULT uuidv7() | 디바이스 식별자 |
| site_id | BIGINT | NOT NULL, FK → site | 소속 사업장 |
| install_id | VARCHAR | NOT NULL, UNIQUE | 설치본 식별자 (앱이 발급) |
| device_name | VARCHAR | NOT NULL | 사용자 지정 이름 |
| device_type | VARCHAR | NOT NULL, CHECK | (`MOBILE` / `PC` / `TABLET`) |
| status | VARCHAR | NOT NULL, CHECK | (`PENDING` / `APPROVED` / `BLOCKED` / `REVOKED`) |
| registered_by | UUID | NOT NULL, FK → user | 등록자 |
| approved_by | UUID | NULL, FK → user | 승인자 |
| approved_at | TIMESTAMPTZ | NULL | 승인 시각 |
| blocked_by | UUID | NULL, FK → user | 차단자 |
| blocked_at | TIMESTAMPTZ | NULL | 차단 시각 |
| signature_count | INT | NOT NULL, DEFAULT 0 | WebAuthn 사용 카운터 |
| failed_attempt_count | INT | NOT NULL, DEFAULT 0 | 실패 시도 누적 |
| first_failed_attempt_at | TIMESTAMPTZ | NULL | 최초 실패 시각 (잠금 윈도우 기준) |
| webauthn_credential_id | VARCHAR | NULL | WebAuthn credential ID (승인 후 NOT NULL) |
| webauthn_public_key | TEXT | NULL | WebAuthn 공개키 |
| created_at | TIMESTAMPTZ | NOT NULL, DEFAULT now() | |
| updated_at | TIMESTAMPTZ | NULL | |

제약:
- `CHECK approved_by/approved_at` 동시 NULL 또는 동시 NOT NULL.
- `CHECK blocked_by/blocked_at` 동시 NULL 또는 동시 NOT NULL.
- `CHECK status='APPROVED' → webauthn_credential_id, webauthn_public_key 모두 NOT NULL`.

#### 4.5 login_session
JWT 기반 로그인 세션. 디바이스 단위로 발급·만료 관리.

| 컬럼명 | 타입 | 제약조건 | 설명 |
|---|---|---|---|
| client_session_id | UUID | PK, DEFAULT uuidv7() | 세션 식별자 |
| user_id | UUID | NOT NULL, FK → user | 사용자 |
| device_id | UUID | NOT NULL, FK → device | 인증 디바이스 |
| session_token_hash | VARCHAR | NOT NULL, UNIQUE | 토큰 해시 |
| user_agent | VARCHAR | NOT NULL | 클라이언트 식별 |
| created_at | TIMESTAMPTZ | NOT NULL, DEFAULT now() | |
| last_seen_at | TIMESTAMPTZ | NULL | 최근 활동 |
| expires_at | TIMESTAMPTZ | NOT NULL | 만료 시각 |
| revoked_at | TIMESTAMPTZ | NULL | 강제 만료 시각 |
| revoked_reason | TEXT | NULL | 강제 만료 사유 |

#### 4.6 mfa_factor
TOTP 기반 MFA 인증 수단. WebAuthn은 `device` 테이블이 직접 관리하며 SMS는 1차 MVP 범위에서 제외 (§7-6-⑥).

| 컬럼명 | 타입 | 제약조건 | 설명 |
|---|---|---|---|
| mfa_factor_id | UUID | PK, DEFAULT uuidv7() | |
| user_id | UUID | NOT NULL, FK → user | |
| factor_type | VARCHAR | NOT NULL, CHECK | (`TOTP`) — 1차 MVP는 TOTP 단일. SMS는 §7-6-⑥ 결정으로 미지원. |
| secret_encrypted | VARCHAR | NOT NULL | 시크릿 암호문 |
| display_name | VARCHAR | NULL | 사용자 지정 라벨 |
| enabled | BOOLEAN | NOT NULL, DEFAULT false | 활성 여부 |
| last_used_at | TIMESTAMPTZ | NULL | |
| last_used_counter | INT | NOT NULL, DEFAULT 0 | TOTP 카운터 (재사용 방지) |
| created_at | TIMESTAMPTZ | NOT NULL, DEFAULT now() | |
| updated_at | TIMESTAMPTZ | NULL | |

#### 4.7 mfa_recovery_code
일회용 복구 코드. MFA 분실 시 사용.

| 컬럼명 | 타입 | 제약조건 | 설명 |
|---|---|---|---|
| mfa_recovery_code_id | UUID | PK, DEFAULT uuidv7() | |
| user_id | UUID | NOT NULL, FK → user | |
| code_hash | VARCHAR | NOT NULL, UNIQUE | 코드 해시 |
| used_at | TIMESTAMPTZ | NULL | 사용 시각 (사용 후 폐기) |
| created_at | TIMESTAMPTZ | NOT NULL, DEFAULT now() | |

---

### 도메인 3. 권한 매핑 (Roles)

#### 4.8 user_group
사용자 ↔ 그룹 다대다 매핑. 한 사용자가 여러 그룹에 동시 소속 가능.

| 컬럼명 | 타입 | 제약조건 | 설명 |
|---|---|---|---|
| user_id | UUID | PK, FK → user | |
| group_id | BIGINT | PK, FK → group | |
| created_at | TIMESTAMPTZ | NOT NULL, DEFAULT now() | 매핑 시각 |

제약: `(user_id, group_id)` 복합 PK.

---

### 도메인 4. 로봇/그리퍼 (Robots)

#### 4.9 robot_model
제조사·모델 단위의 로봇 사양 카탈로그.

| 컬럼명 | 타입 | 제약조건 | 설명 |
|---|---|---|---|
| robot_model_id | BIGINT | PK | |
| manufacturer | VARCHAR | NOT NULL | 제조사 |
| model_name | VARCHAR | NOT NULL | 모델명 |
| payload_kg | DECIMAL(5,2) | NOT NULL | 가반하중 |
| weight_kg | DECIMAL(5,2) | NOT NULL | 자체 무게 |
| max_tcp_speed_mm_s | DECIMAL(10,3) | NOT NULL | TCP 최대 속도 |
| max_tcp_acceleration_mm_s2 | DECIMAL(10,3) | NOT NULL | TCP 최대 가속도 |
| model_3d_path | VARCHAR | NOT NULL | 3D 모델 파일 경로/URL |
| created_at | TIMESTAMPTZ | NOT NULL, DEFAULT now() | |
| updated_at | TIMESTAMPTZ | NULL | |
| deleted_at | TIMESTAMPTZ | NULL | soft-delete (운영 정책: 사용 중 모델 비활성화) |

제약: 부분 UNIQUE 인덱스 `uq_robot_model_name_active (manufacturer, model_name) WHERE deleted_at IS NULL`.

#### 4.10 gripper_model
그리퍼 제조사·모델 사양. 그리퍼는 사이트 단위로 보유하며 로봇 모델과 독립적.

| 컬럼명 | 타입 | 제약조건 | 설명 |
|---|---|---|---|
| gripper_model_id | BIGINT | PK | |
| manufacturer | VARCHAR | NOT NULL | |
| model_name | VARCHAR | NOT NULL | |
| payload_force_fit_kg | DECIMAL(5,2) | NOT NULL | 압입력 환산 가반하중 |
| stroke_mm | INT | NOT NULL | 스트로크 |
| grip_force_min_n | DECIMAL(8,2) | NOT NULL | 그립력 최소 |
| grip_force_max_n | DECIMAL(8,2) | NOT NULL | 그립력 최대 |
| grip_speed_min_mm_s | INT | NOT NULL | 그립 속도 최소 |
| grip_speed_max_mm_s | INT | NOT NULL | 그립 속도 최대 |
| grip_width_ranges_json | JSONB | NOT NULL | 그립 폭 범위 정의(JSON) |
| weight_kg | DECIMAL(5,2) | NOT NULL | |
| mount_type | VARCHAR | NOT NULL | 마운트 방식 |
| created_at | TIMESTAMPTZ | NOT NULL, DEFAULT now() | |
| updated_at | TIMESTAMPTZ | NULL | |
| deleted_at | TIMESTAMPTZ | NULL | soft-delete (운영 정책: 사용 중 모델 비활성화, robot_model과 대칭) |

제약: 부분 UNIQUE 인덱스 `uq_gripper_model_name_active (manufacturer, model_name) WHERE deleted_at IS NULL`.

#### 4.11 robot
실제 등록된 로봇 인스턴스.

| 컬럼명 | 타입 | 제약조건 | 설명 |
|---|---|---|---|
| robot_id | BIGINT | PK | |
| group_id | BIGINT | NOT NULL, FK → group | 소속 그룹 |
| robot_model_id | BIGINT | NOT NULL, FK → robot_model | 로봇 모델 |
| serial_number | VARCHAR | NOT NULL | 시리얼 번호 |
| name | VARCHAR | NOT NULL | 사용자 지정 이름 (그룹 내 UNIQUE) |
| mqtt_topic | VARCHAR | NULL | MQTT 토픽 |
| firmware_version | VARCHAR | NULL | |
| installed_at | TIMESTAMPTZ | NULL | 설치 시각 |
| last_maintenance_at | TIMESTAMPTZ | NULL | 최근 점검 시각 |
| created_at | TIMESTAMPTZ | NOT NULL, DEFAULT now() | |
| updated_at | TIMESTAMPTZ | NULL | |
| deleted_at | TIMESTAMPTZ | NULL | soft-delete 마커 |

제약·인덱스:
- `UNIQUE (group_id, name)` — 그룹 내 이름 중복 금지.
- 부분 인덱스 `uq_robot_serial_active`: `serial_number WHERE deleted_at IS NULL` — 활성 로봇 시리얼 글로벌 UNIQUE.

#### 4.12 gripper
실제 등록된 그리퍼 인스턴스. 사이트 단위로 보유, 로봇에 부착 시 `robot_gripper_assignment`로 연결.

| 컬럼명 | 타입 | 제약조건 | 설명 |
|---|---|---|---|
| gripper_id | BIGINT | PK | |
| gripper_model_id | BIGINT | NOT NULL, FK → gripper_model | |
| site_id | BIGINT | NOT NULL, FK → site | 소속 사업장 |
| serial_number | VARCHAR | NOT NULL | |
| firmware_version | VARCHAR | NULL | |
| is_external_grip | VARCHAR | NULL | 외부 그립 모드 |
| is_finger_inward | VARCHAR | NULL | 핑거 내향 모드 |
| registered_at | TIMESTAMPTZ | NULL | 등록 시각 |
| created_at | TIMESTAMPTZ | NOT NULL, DEFAULT now() | |
| updated_at | TIMESTAMPTZ | NULL | |
| deleted_at | TIMESTAMPTZ | NULL | soft-delete 마커 |

제약·인덱스: `uq_gripper_serial_active`: `serial_number WHERE deleted_at IS NULL`.

#### 4.13 robot_gripper_assignment
로봇 ↔ 그리퍼 부착/탈착 이벤트 로그. 시점별 누적.

| 컬럼명 | 타입 | 제약조건 | 설명 |
|---|---|---|---|
| robot_gripper_assignment_id | BIGINT | PK | |
| robot_id | BIGINT | NOT NULL, FK → robot | |
| gripper_id | BIGINT | NOT NULL, FK → gripper | |
| user_id | UUID | NOT NULL, FK → user | 작업 수행자 |
| work_type | BOOLEAN | NOT NULL | `true` = 부착, `false` = 탈착 |
| created_at | TIMESTAMPTZ | NOT NULL, DEFAULT now() | 이벤트 시각 |

#### 4.14 robot_status
로봇별 1:1 최신 상태. 갱신 시 행을 UPDATE.

| 컬럼명 | 타입 | 제약조건 | 설명 |
|---|---|---|---|
| robot_id | BIGINT | PK, FK → robot | |
| robot_gripper_assignment_id | BIGINT | NULL, FK → robot_gripper_assignment | 현재 부착된 그리퍼의 부착 이벤트 (그리퍼 미부착 시 NULL) |
| user_id | UUID | NOT NULL, FK → user | 마지막 갱신자 |
| connection_status | BOOLEAN | NOT NULL | 통신 연결 상태 |
| operation_status | VARCHAR | NOT NULL, CHECK | (`IDLE` / `RUNNING` / `PAUSED` / `STOPPED` / `ERROR` / `MAINTENANCE`) |
| free_drive_active | BOOLEAN | NOT NULL, DEFAULT false | Free Drive(수동 가이드) 모드 활성 |
| free_drive_started_at | TIMESTAMPTZ | NULL | Free Drive 활성 시각 (active=true ↔ NOT NULL) |
| free_drive_started_by | UUID | NULL, FK → user | Free Drive 활성 사용자 (active=true ↔ NOT NULL) |
| free_drive_expires_at | TIMESTAMPTZ | NULL | Free Drive 자동 만료 시각 |
| updated_at | TIMESTAMPTZ | NOT NULL, DEFAULT now() | |

제약·인덱스:
- CHECK `ck_robot_free_drive_consistency`: `free_drive_active=true` ↔ `started_at`·`started_by` 모두 NOT NULL
- 부분 인덱스 `ix_robot_status_free_drive_expiry`: `(free_drive_expires_at) WHERE free_drive_active=true` (만료 워커 폴링용)

#### 4.15 gripper_status
그리퍼별 1:1 최신 상태.

| 컬럼명 | 타입 | 제약조건 | 설명 |
|---|---|---|---|
| gripper_id | BIGINT | PK, FK → gripper | |
| connection_status | BOOLEAN | NOT NULL | |
| updated_by | UUID | NULL, FK → user | |
| updated_at | TIMESTAMPTZ | NOT NULL, DEFAULT now() | |

---

### 도메인 5. 레시피/작업 (Jobs)

#### 4.16 recipe
제품/시나리오 단위의 작업 정의. 사용자가 만들고 사이트 내 공유.

| 컬럼명 | 타입 | 제약조건 | 설명 |
|---|---|---|---|
| recipe_id | BIGINT | PK | |
| site_id | BIGINT | NOT NULL, FK → site | |
| name | VARCHAR | NOT NULL | (사이트 내 UNIQUE) |
| description | TEXT | NULL | |
| status | VARCHAR | NOT NULL | 상태 (DRAFT/ACTIVE/ARCHIVED 등 운영 정의) |
| smartskill | BOOLEAN | NOT NULL, DEFAULT false | SmartSkill 활용 여부 |
| created_by | UUID | NOT NULL, FK → user | |
| copy_from | BIGINT | NULL, FK → recipe (자기참조) | 복제 출처 |
| created_at | TIMESTAMPTZ | NOT NULL, DEFAULT now() | |

제약:
- `UNIQUE (site_id, name)`.
- `CHECK copy_from IS NULL OR copy_from <> recipe_id` — 자기 자신 복제 금지.

#### 4.17 step
재사용 가능한 단위 동작 단계. 6축 모터 값과 액션 종류를 담는다.

| 컬럼명 | 타입 | 제약조건 | 설명 |
|---|---|---|---|
| step_id | BIGINT | PK | |
| name | VARCHAR | NOT NULL | |
| action_type | VARCHAR | NOT NULL | 액션 종류 (운영 정의: PICK/MOVE/PLACE/HOME 등) |
| motion_type | VARCHAR | NULL, CHECK | (`MOVEL` / `MOVEJ`) — 모션 단계가 아닐 때 NULL |
| motor1 ~ motor6 | INT | NULL | 6축 각도/위치 값 |
| created_at | TIMESTAMPTZ | NOT NULL, DEFAULT now() | |

#### 4.18 recipe_step
레시피 ↔ 단계 다대다 매핑 + 순서.

| 컬럼명 | 타입 | 제약조건 | 설명 |
|---|---|---|---|
| recipe_id | BIGINT | PK, FK → recipe | |
| step_id | BIGINT | PK, FK → step | |
| step_order | INT | NOT NULL | 순서 (레시피 내 UNIQUE) |
| created_at | TIMESTAMPTZ | NOT NULL, DEFAULT now() | |

제약: `UNIQUE (recipe_id, step_order)` — 한 레시피 내 같은 순번 중복 금지.

#### 4.19 robot_recipe
특정 로봇이 특정 레시피를 실행한 이벤트. 실행 단위 식별자 역할.

| 컬럼명 | 타입 | 제약조건 | 설명 |
|---|---|---|---|
| robot_recipe_id | BIGINT | PK | |
| robot_id | BIGINT | NOT NULL, FK → robot | |
| recipe_id | BIGINT | NOT NULL, FK → recipe | |
| user_id | UUID | NOT NULL, FK → user | 실행 요청자 |
| created_at | TIMESTAMPTZ | NOT NULL, DEFAULT now() | 실행 시작 시각 |

---

### 도메인 6. 로그 (Executions / Monitoring)

#### 4.20 user_log
사용자/시스템 활동 로그. 그룹 범위로 누적.

| 컬럼명 | 타입 | 제약조건 | 설명 |
|---|---|---|---|
| log_id | BIGINT | PK | |
| group_id | BIGINT | NOT NULL, FK → group | 그룹 범위 |
| user_id | UUID | NOT NULL, FK → user | 행위 주체(또는 대상) |
| log_type | VARCHAR | NOT NULL | 로그 유형 |
| title | VARCHAR | NOT NULL | |
| content | TEXT | NULL | |
| severity | VARCHAR | NOT NULL, CHECK | (`INFO` / `WARN` / `ERROR` / `CRITICAL`) |
| created_at | TIMESTAMPTZ | NOT NULL, DEFAULT now() | |

#### 4.21 recipe_log
레시피 실행 단위(`robot_recipe`) 단계별 로그.

| 컬럼명 | 타입 | 제약조건 | 설명 |
|---|---|---|---|
| log_id | BIGINT | PK | |
| robot_recipe_id | BIGINT | NOT NULL, FK → robot_recipe | 어느 실행에 속하는지 |
| user_id | UUID | NOT NULL, FK → user | |
| title | VARCHAR | NOT NULL | |
| content | TEXT | NULL | |
| severity | VARCHAR | NOT NULL, CHECK | (`INFO` / `WARN` / `ERROR` / `CRITICAL`) |
| created_at | TIMESTAMPTZ | NOT NULL, DEFAULT now() | |

---

### 도메인 7. 알림 (Alerts)

#### 4.22 alert
알림 본체. polymorphic 참조로 user_log 또는 recipe_log를 가리킬 수 있다.

| 컬럼명 | 타입 | 제약조건 | 설명 |
|---|---|---|---|
| alert_id | BIGINT | PK | |
| user_id | UUID | NOT NULL, FK → user | 알림을 발생시킨 사용자(또는 시스템 대표 사용자) |
| log_id | BIGINT | NULL | 연관 로그 ID (polymorphic — 앱 레벨 무결성) |
| log_type | VARCHAR | NULL, CHECK | 디스크리미네이터 (`USER_LOG` / `RECIPE_LOG`) |
| alert_type | VARCHAR | NOT NULL | 알림 유형 (운영 정의) |
| severity | VARCHAR | NOT NULL, CHECK | (`INFO` / `WARN` / `ERROR` / `CRITICAL`) |
| title | VARCHAR | NOT NULL | |
| content | TEXT | NULL | |
| created_at | TIMESTAMPTZ | NOT NULL, DEFAULT now() | |

설명:
- `log_id` ↔ `log_type` 쌍이 함께 존재해야 의미가 있다. log_type이 NULL이면 stand-alone 알림.
- DB 레벨 FK가 없으므로 어플리케이션이 log_type에 맞는 로그 테이블에서 ID 존재성을 검증해야 한다 (`USER_LOG` → `user_log.log_id`, `RECIPE_LOG` → `recipe_log.log_id`).

#### 4.23 alert_receiver
알림 ↔ 수신자 다대다. 사용자별로 read 상태를 따로 가진다.

| 컬럼명 | 타입 | 제약조건 | 설명 |
|---|---|---|---|
| alert_receiver_id | BIGINT | PK | |
| alert_id | BIGINT | NOT NULL, FK → alert | |
| user_id | UUID | NOT NULL, FK → user | 수신자 |
| is_read | BOOLEAN | NOT NULL, DEFAULT false | 읽음 여부 |
| read_at | TIMESTAMPTZ | NULL | 읽은 시각 |

제약:
- `UNIQUE (alert_id, user_id)` — 같은 알림은 한 수신자에게 1행.
- `CHECK (is_read=false AND read_at IS NULL) OR (is_read=true AND read_at IS NOT NULL)` — 읽음/시각 정합성.

---

## 5. 상태값 표준 (Enum 후보)

DDL은 CHECK 제약으로 강제하며, 값 집합은 다음과 같다.

| 컬럼 | 허용 값 |
|---|---|
| `user.authority` | `admin`, `manager`, `operator` |
| `device.device_type` | `MOBILE`, `PC`, `TABLET` |
| `device.status` | `PENDING`, `APPROVED`, `BLOCKED`, `REVOKED` |
| `mfa_factor.factor_type` | `TOTP` |
| `gripper.status` | `CONNECTED`, `DISCONNECTED`, `ERROR` |
| `step.motion_type` | `MOVEL`, `MOVEJ`, NULL |
| `robot_status.operation_status` | `IDLE`, `RUNNING`, `PAUSED`, `STOPPED`, `ERROR` |
| `user_log.severity` / `recipe_log.severity` / `alert.severity` | `INFO`, `WARN`, `ERROR`, `CRITICAL` |
| `alert.log_type` | `USER_LOG`, `RECIPE_LOG`, NULL |

## 6. 인덱스·제약 일람 (요약)

| 종류 | 대상 | 정의 |
|---|---|---|
| UNIQUE | `group(site_id, name)` | 사이트 내 그룹명 |
| UNIQUE | `user(site_id, employee_number)` | 사이트 내 사번 |
| UNIQUE | `device(install_id)` | 디바이스 install ID |
| UNIQUE | `login_session(session_token_hash)` | 토큰 해시 |
| UNIQUE | `mfa_recovery_code(code_hash)` | 복구 코드 해시 |
| UNIQUE (partial) | `robot_model(manufacturer, model_name) WHERE deleted_at IS NULL` | 활성 모델만 UNIQUE |
| UNIQUE (partial) | `gripper_model(manufacturer, model_name) WHERE deleted_at IS NULL` | 활성 모델만 UNIQUE |
| UNIQUE | `robot(group_id, name)` | 그룹 내 로봇명 |
| UNIQUE (partial) | `robot.serial_number WHERE deleted_at IS NULL` | 활성 로봇 시리얼 |
| UNIQUE (partial) | `gripper.serial_number WHERE deleted_at IS NULL` | 활성 그리퍼 시리얼 |
| UNIQUE | `recipe(site_id, name)` | 사이트 내 레시피명 |
| UNIQUE | `recipe_step(recipe_id, step_order)` | 레시피 내 단계 순서 |
| UNIQUE | `alert_receiver(alert_id, user_id)` | 알림-수신자 1:1 |
| CHECK | (각 도메인 enum 값) | 5장 표 참조 |
| CHECK | `device` approved/blocked 쌍 정합성 | |
| CHECK | `device` APPROVED 시 WebAuthn 자격증명 NOT NULL | |
| CHECK | `recipe.copy_from <> recipe_id` | 자기 복제 금지 |
| CHECK | `alert_receiver` 읽음/시각 정합성 | |

## 7. 주요 변경점 (이전 버전 대비)

- **단순화 / 제거**: SmartSkill 블록코딩, AI Agent (대화·메시지·작업 제안·임베딩), Voice command 로그, 다중 사이트 멤버십(`siteMembers`), RBAC 보조 테이블, RobotFeature 매트릭스, 안전 한계(`robotSafetyLimits`), 프리셋 위치(`robotPresetPositions`), I/O 매핑(`robotIoSignals` / `externalDevices` / `ioSignalMappings`), 알림 채널·배송(`notificationChannels` / `notificationDeliveries`), 작업자 To-do(`workerTasks`), Audit log·IP rule·Email token·Idempotency key — 1차 MVP 범위 축소로 일괄 제거.
- **식별자 정책 변경**: 모든 PK가 UUID v7 단일이었던 이전 버전 대비 운영 데이터(`site`, `group`, `robot_model`, `gripper_model`, `robot`, `gripper`, `recipe` 등)는 BIGINT, 보안/외부 노출 데이터(`user`, `device`, `login_session`, `mfa_*`)는 UUID v7 혼합으로 단순화.
- **레시피 모델 도입**: `Job` / `JobStep` / `Waypoint` / `CoordinateFrame` 등 4단계 분리 모델 → `recipe` / `step` / `recipe_step` / `robot_recipe` 4-테이블 정규화로 압축.
- **로봇 상태 통합**: `RobotCurrentStatus`(상태) + 그리퍼 부착 정보 분리 → `robot_status` 1행에 그리퍼 부착 이벤트(`robot_gripper_assignment_id`)를 직접 참조하는 형태로 통합.
- **WebAuthn 통합**: 별도 `mfaFactors` 행으로 관리하던 WebAuthn 자격증명을 `device` 테이블 본체에 흡수 (`webauthn_credential_id`, `webauthn_public_key`).
- **알림 polymorphic 참조**: `alert.log_id` + `alert.log_type` (`USER_LOG` / `RECIPE_LOG`)로 단일 알림 테이블이 두 종류의 로그를 참조 가능하도록 설계 (DB 레벨 FK 없음, 앱 레벨 무결성).

## 8. 참고

- 스키마 원본: [`omni-kit.sql`](./omni-kit.sql)
- 인터랙티브 ERD: [`erd-viewer.html`](./erd-viewer.html) — 현재 `dbdiagram.dbml` 기반(이전 버전 스키마). 차후 신규 스키마로 동기화 예정.
- API 매핑: [`API명세서.md`](./API명세서.md)
- 기능 매핑: [`기능명세서.md`](./기능명세서.md)
