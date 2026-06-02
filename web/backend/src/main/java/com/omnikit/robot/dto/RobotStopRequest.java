package com.omnikit.robot.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;

/**
 * ROBOT-006 요청. {@code confirmText} 는 {@code "STOP_ROBOT"} 과 일치해야 한다 (정책 P-CMN-07 / 2차 확인).
 * 불일치/누락은 {@code SEC_001} 로 거부. {@code reason} 은 감사 로그에 포함되며 비어 있어도 허용.
 */
public record RobotStopRequest(
        @Size(max = 500) String reason,
        @NotBlank String confirmText) {
}
