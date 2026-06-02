package com.omnikit.gripper.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;
import java.time.OffsetDateTime;

/**
 * GRIPPER-003 요청. {@code site_id} 는 JWT 에서 자동 결정.
 */
public record GripperCreateRequest(
        @NotNull Long gripperModelId,
        @NotBlank @Size(max = 100) String serialNumber,
        String firmwareVersion,
        @NotBlank String isExternalGrip,
        @NotBlank String isFingerInward,
        OffsetDateTime registeredAt) {
}
