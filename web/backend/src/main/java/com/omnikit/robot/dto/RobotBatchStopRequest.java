package com.omnikit.robot.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotEmpty;
import jakarta.validation.constraints.Size;
import java.util.List;

/**
 * ROBOT-013 요청 — 일괄 정지. {@code confirmText="STOP_SELECTED_ROBOTS"} 필수.
 */
public record RobotBatchStopRequest(
        @NotEmpty List<Long> robotIds,
        @Size(max = 500) String reason,
        @NotBlank String confirmText) {
}
