package com.omnikit.robot.dto;

import jakarta.validation.constraints.Size;

/**
 * ROBOT-016 요청. {@code confirmText} 미요구 (disable 은 항상 안전 방향).
 */
public record FreeDriveDisableRequest(
        @Size(max = 500) String reason) {
}
