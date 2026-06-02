package com.omnikit.gripper.dto;

import jakarta.validation.constraints.NotBlank;

/**
 * GRIPPER-MODEL-005 요청. {@code confirmText="DELETE_GRIPPER_MODEL"} 필수.
 */
public record GripperModelDeleteRequest(
        @NotBlank String confirmText) {
}
