package com.omnikit.common.exception;

import org.springframework.http.HttpStatus;

/**
 * 도메인 에러 코드 카탈로그 (API명세서 §1 에러 코드 목록 기준).
 *
 * <p>HTTP API 응답의 {@code error.code}로 직렬화된다. 도메인 에러 코드(RB-*, GR-* 등)는 별도 체계로,
 * {@code user_log.content.errorCode} JSON에 저장 (정책 AL-2).
 */
public enum ErrorCode {

    // ===== AUTH =====
    AUTH_001("Invalid credentials", HttpStatus.UNAUTHORIZED),
    AUTH_002("Unauthorized", HttpStatus.UNAUTHORIZED),
    AUTH_003("Employee number already exists in site", HttpStatus.CONFLICT),
    AUTH_004("Session not found", HttpStatus.NOT_FOUND),
    AUTH_005("Session revoked", HttpStatus.UNAUTHORIZED),
    AUTH_006("Password and confirmation mismatch", HttpStatus.BAD_REQUEST),
    AUTH_009("Forbidden role", HttpStatus.FORBIDDEN),
    AUTH_010("IP access denied", HttpStatus.FORBIDDEN),
    AUTH_011("Account disabled", HttpStatus.FORBIDDEN),
    AUTH_012("CSRF token invalid", HttpStatus.FORBIDDEN),
    AUTH_013("Token denied", HttpStatus.UNAUTHORIZED),
    AUTH_023("WebAuthn challenge expired", HttpStatus.BAD_REQUEST),
    AUTH_024("WebAuthn attestation invalid", HttpStatus.BAD_REQUEST),
    AUTH_025("WebAuthn credential or browser install already registered", HttpStatus.CONFLICT),
    AUTH_026("WebAuthn RP id or origin mismatch", HttpStatus.BAD_REQUEST),
    AUTH_027("WebAuthn signature invalid", HttpStatus.UNAUTHORIZED),
    AUTH_028("WebAuthn signature counter regression", HttpStatus.UNAUTHORIZED),
    AUTH_029("Account temporarily locked (short window)", HttpStatus.LOCKED),
    AUTH_030("Account locked (long window)", HttpStatus.LOCKED),
    AUTH_031("Session superseded by new login", HttpStatus.UNAUTHORIZED),

    // ===== MFA =====
    MFA_001("Invalid MFA code", HttpStatus.UNAUTHORIZED),
    MFA_002("MFA challenge expired or rejected", HttpStatus.UNAUTHORIZED),
    MFA_003("MFA factor not found", HttpStatus.NOT_FOUND),
    MFA_004("Cannot remove last admin MFA factor", HttpStatus.CONFLICT),

    // ===== SITE =====
    SITE_001("Site not found", HttpStatus.NOT_FOUND),
    SITE_003("User not found in site", HttpStatus.NOT_FOUND),
    SITE_004("Group has dependent references", HttpStatus.CONFLICT),
    SITE_005("Admin transfer conflict", HttpStatus.CONFLICT),
    SITE_006("admin assignment is forbidden (use SITE-020 admin-transfer)", HttpStatus.CONFLICT),
    SITE_007("Group already has a manager (deprecated)", HttpStatus.CONFLICT),
    SITE_008("Worker group not found/required", HttpStatus.NOT_FOUND),
    SITE_009("Operator cannot belong to multiple groups", HttpStatus.CONFLICT),
    SITE_010("site_code cannot be changed", HttpStatus.CONFLICT),

    // ===== ROBOT =====
    ROBOT_001("Robot not found", HttpStatus.NOT_FOUND),
    ROBOT_002("Robot command rejected", HttpStatus.CONFLICT),
    ROBOT_003("No running execution on robot", HttpStatus.CONFLICT),
    ROBOT_005("Robot already linked or duplicate name", HttpStatus.CONFLICT),
    ROBOT_006("Robot model not found", HttpStatus.NOT_FOUND),
    ROBOT_008("Robot target unreachable", HttpStatus.CONFLICT),
    ROBOT_009("Free drive not supported", HttpStatus.CONFLICT),
    ROBOT_010("Free drive precondition failed", HttpStatus.CONFLICT),
    ROBOT_011("Free drive already active", HttpStatus.CONFLICT),
    ROBOT_012("Free drive not active", HttpStatus.CONFLICT),
    ROBOT_013("Gripper not attached", HttpStatus.CONFLICT),
    ROBOT_014("Robot not in maintenance mode", HttpStatus.CONFLICT),
    ROBOT_015("Robot not in fault state", HttpStatus.CONFLICT),

    // ===== JOB / RECIPE =====
    JOB_001("Job not found", HttpStatus.NOT_FOUND),
    JOB_002("Invalid job data", HttpStatus.BAD_REQUEST),
    JOB_003("Job validation failed", HttpStatus.BAD_REQUEST),
    JOB_004("Invalid motion parameter", HttpStatus.BAD_REQUEST),
    JOB_005("Job name already exists in site", HttpStatus.CONFLICT),
    JOB_006("Job not executable in current state", HttpStatus.CONFLICT),
    EXEC_001("Execution not found", HttpStatus.NOT_FOUND),

    // ===== GRIPPER MODEL =====
    GRIPPER_MODEL_001("Gripper model not found", HttpStatus.NOT_FOUND),
    GRIPPER_MODEL_002("Gripper model already exists", HttpStatus.CONFLICT),
    GRIPPER_MODEL_003("Invalid gripper model data", HttpStatus.BAD_REQUEST),

    // ===== GRIPPER =====
    GRIPPER_001("Gripper not found", HttpStatus.NOT_FOUND),
    GRIPPER_002("Gripper serial number already exists", HttpStatus.CONFLICT),
    GRIPPER_003("Invalid gripper data", HttpStatus.BAD_REQUEST),
    GRIPPER_004("Gripper already attached to this robot", HttpStatus.CONFLICT),
    GRIPPER_005("Gripper attached to another robot", HttpStatus.CONFLICT),

    // ===== SEC =====
    SEC_003("Duplicate request in progress", HttpStatus.CONFLICT),

    // ===== CLIENT (Device) =====
    CLIENT_001("Client device not found", HttpStatus.NOT_FOUND),
    CLIENT_007("Device is not locked", HttpStatus.CONFLICT),
    CLIENT_005("Device check failed", HttpStatus.FORBIDDEN),
    CLIENT_006("Device type not allowed for this path", HttpStatus.FORBIDDEN),
    CLIENT_008("Cannot reduce site's last APPROVED device", HttpStatus.CONFLICT),
    CLIENT_009("Cannot approve BLOCKED device directly", HttpStatus.CONFLICT),
    CLIENT_010("Device already in target status", HttpStatus.CONFLICT),

    // ===== ALERT / ANNOUNCEMENT =====
    ALERT_001("Alert not found", HttpStatus.NOT_FOUND),
    ANNOUNCEMENT_001("Announcement permission denied", HttpStatus.FORBIDDEN),
    ANNOUNCEMENT_002("Target operator not in site", HttpStatus.UNPROCESSABLE_ENTITY),
    ANNOUNCEMENT_003("Rate limit exceeded", HttpStatus.TOO_MANY_REQUESTS),
    ANNOUNCEMENT_004("Invalid announcement content", HttpStatus.BAD_REQUEST),
    ANNOUNCEMENT_005("Manager can only send to own group", HttpStatus.FORBIDDEN),

    // ===== MOBILE =====
    MOBILE_002("Mobile device API not allowed", HttpStatus.FORBIDDEN),

    // ===== Security / common =====
    SEC_001("confirmText required", HttpStatus.BAD_REQUEST),
    SEC_002("Idempotency-Key required", HttpStatus.BAD_REQUEST),
    RESOURCE_001("Resource is in use", HttpStatus.CONFLICT),
    SYS_001("Internal server error", HttpStatus.INTERNAL_SERVER_ERROR),
    SYS_002("Service unavailable", HttpStatus.SERVICE_UNAVAILABLE),
    SYS_003("Invalid input", HttpStatus.BAD_REQUEST);

    private final String defaultMessage;
    private final HttpStatus httpStatus;

    ErrorCode(String defaultMessage, HttpStatus httpStatus) {
        this.defaultMessage = defaultMessage;
        this.httpStatus = httpStatus;
    }

    public String code() {
        return name();
    }

    public String defaultMessage() {
        return defaultMessage;
    }

    public HttpStatus httpStatus() {
        return httpStatus;
    }
}
