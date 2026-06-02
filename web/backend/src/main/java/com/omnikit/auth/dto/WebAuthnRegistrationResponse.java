package com.omnikit.auth.dto;

import java.time.OffsetDateTime;

/** AUTH-020 response. */
public record WebAuthnRegistrationResponse(
        String clientDeviceId,
        String siteId,
        String siteCode,
        String credentialIdMasked,
        String deviceName,
        String deviceType,
        String status,
        OffsetDateTime registeredAt,
        String approvalGuide) {
}
