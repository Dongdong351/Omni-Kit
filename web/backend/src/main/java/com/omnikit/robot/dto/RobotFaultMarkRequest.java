package com.omnikit.robot.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;

/** ROBOT-020 요청. {@code confirmText="MARK_FAULT"} 필수. {@code Idempotency-Key} 필수. */
public record RobotFaultMarkRequest(
        @NotBlank String confirmText,
        @Size(max = 500) String reason) {
}
