package com.omnikit.common.idempotency;

/**
 * Idempotency 스코프 (정책 P-CMN-02 — {@code idempotencyKeys.scope} CHECK enum).
 *
 * <p>키 유일성은 {@code (userId, scope, idempotencyKey)} 단위. 다른 사용자·다른 스코프는 충돌하지 않는다.
 */
public enum IdempotencyScope {
    ROBOT_COMMAND,
    GRIPPER_COMMAND,
    ROBOT_STOP,
    JOB_EXECUTE,
    FREE_DRIVE_TOGGLE,
    AGENT_ACCEPT,
    PRESET_RECALL,
    ANNOUNCEMENT_SEND,
    ROBOT_MAINTENANCE_ENTER,
    ROBOT_MAINTENANCE_EXIT,
    ROBOT_FAULT_MARK,
    ROBOT_FAULT_CLEAR,
    ROBOT_RECOVER,
    GRIPPER_ATTACH,
    GRIPPER_DETACH
}
