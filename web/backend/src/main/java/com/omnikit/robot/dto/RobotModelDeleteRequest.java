package com.omnikit.robot.dto;

import jakarta.validation.constraints.NotBlank;

/**
 * MODEL-005 요청. {@code confirmText="DELETE_ROBOT_MODEL"} 필수.
 */
public record RobotModelDeleteRequest(
        @NotBlank String confirmText) {
}
