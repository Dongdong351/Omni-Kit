package com.omnikit.robot.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;

/**
 * ROBOT-008 요청 — 표시명만 수정 가능 (다른 메타는 ROBOT-011 admin 전용).
 */
public record RobotUpdateRequest(
        @NotBlank @Size(max = 100) String name) {
}
