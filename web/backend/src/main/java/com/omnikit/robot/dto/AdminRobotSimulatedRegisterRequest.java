package com.omnikit.robot.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;

/**
 * ROBOT-014 요청 — SIMULATED 로봇 등록. {@code serialNumber} 는 {@code "SIM-"} 접두사 권장.
 */
public record AdminRobotSimulatedRegisterRequest(
        @NotNull Long groupId,
        @NotNull Long robotModelId,
        @NotBlank @Size(max = 100) String name,
        @NotBlank @Size(max = 100) String serialNumber,
        String firmwareVersion) {
}
