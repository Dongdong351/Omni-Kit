package com.omnikit.robot.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;

/**
 * ROBOT-009 요청 — admin 전용 soft delete. {@code confirmText="DELETE_ROBOT"} 필수.
 */
public record RobotDeleteRequest(
        @NotBlank String confirmText,
        @Size(max = 500) String reason) {
}
