package com.omnikit.robot.dto;

import jakarta.validation.constraints.NotBlank;

/**
 * ROBOT-019 요청. {@code confirmText="EXIT_MAINTENANCE"} 필수. {@code Idempotency-Key} 필수.
 */
public record RobotMaintenanceExitRequest(
        @NotBlank String confirmText) {
}
