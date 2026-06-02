package com.omnikit.auth.dto;

import com.fasterxml.jackson.databind.JsonNode;
import com.omnikit.device.entity.DeviceType;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;

/** AUTH-020 request. */
public record WebAuthnRegistrationVerifyRequest(
        String challengeId,
        @NotNull JsonNode credential,
        @NotBlank String installId,
        @NotBlank String deviceName,
        String osName,
        String browserName,
        String appVersion,
        @NotNull DeviceType deviceType,
        /** admin 에게 전달할 요청 사유 (선택, 최대 500자). alert.content 끝에 합쳐져 표시됨. */
        @Size(max = 500) String message) {
}
