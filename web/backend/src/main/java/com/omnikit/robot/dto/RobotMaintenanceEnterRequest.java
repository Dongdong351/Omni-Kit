package com.omnikit.robot.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;

/**
 * ROBOT-018 요청. {@code confirmText="ENTER_MAINTENANCE"} 필수. {@code Idempotency-Key} 필수.
 */
public record RobotMaintenanceEnterRequest(
        @NotBlank String confirmText,
        @Size(max = 500) String reason) {
}
