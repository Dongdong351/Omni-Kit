package com.omnikit.gripper.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;

/**
 * GRIPPER-006 요청. {@code serialNumber} 는 {@code "SIM-"} 접두사 권장 (1차 MVP 강제).
 */
public record GripperSimulatedCreateRequest(
        @NotNull Long gripperModelId,
        @NotBlank @Size(max = 100) String serialNumber,
        String firmwareVersion,
        @NotBlank String isExternalGrip,
        @NotBlank String isFingerInward) {
}
