package com.omnikit.gripper.dto;

import jakarta.validation.constraints.NotBlank;

/**
 * GRIPPER-005 요청. {@code confirmText="DELETE_GRIPPER"} 필수.
 */
public record GripperDeleteRequest(
        @NotBlank String confirmText) {
}
