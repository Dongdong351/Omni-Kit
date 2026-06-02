package com.omnikit.robot.dto;

import jakarta.validation.constraints.NotBlank;

/** ROBOT-021 요청. {@code confirmText="CLEAR_FAULT"} 필수. {@code Idempotency-Key} 필수. */
public record RobotFaultClearRequest(
        @NotBlank String confirmText) {
}
