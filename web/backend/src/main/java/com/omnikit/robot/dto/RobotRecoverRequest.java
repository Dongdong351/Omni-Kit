package com.omnikit.robot.dto;

import jakarta.validation.constraints.NotBlank;

/**
 * ROBOT-022 요청. {@code confirmText="RECOVER_ROBOT"} 필수. {@code Idempotency-Key} 필수.
 *
 * <p>{@code reason} 은 선택 — 감사 로그에 기록(예: "job aborted", "post e-stop").
 */
public record RobotRecoverRequest(
        @NotBlank String confirmText,
        String reason) {
}
