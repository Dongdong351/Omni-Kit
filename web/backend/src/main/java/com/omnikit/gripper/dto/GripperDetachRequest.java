package com.omnikit.gripper.dto;

import jakarta.validation.constraints.NotBlank;

/**
 * GRIPPER-008 요청. {@code confirmText="DETACH_GRIPPER"} · {@code Idempotency-Key} 필수.
 */
public record GripperDetachRequest(
        @NotBlank String confirmText) {
}
