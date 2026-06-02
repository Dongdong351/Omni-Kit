package com.omnikit.gripper.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;

/**
 * GRIPPER-007 요청. {@code confirmText="ATTACH_GRIPPER"} · {@code Idempotency-Key} 필수.
 */
public record GripperAttachRequest(
        @NotNull Long gripperId,
        @NotBlank String confirmText) {
}
