package com.omnikit.robot.dto;

import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;

/**
 * ROBOT-015 요청. {@code confirmText="ENABLE_FREE_DRIVE"} 필수, {@code Idempotency-Key} 필수.
 */
public record FreeDriveEnableRequest(
        @NotBlank String confirmText,
        @Size(max = 500) String reason,
        @Min(1) Integer timeoutSeconds) {
}
