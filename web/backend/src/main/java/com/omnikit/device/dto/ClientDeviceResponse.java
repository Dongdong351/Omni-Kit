package com.omnikit.device.dto;

import java.time.OffsetDateTime;

/** CLIENT-003/004/005/006/011/012/013 response item. */
public record ClientDeviceResponse(
        String clientDeviceId,
        String siteId,
        String status,
        String deviceType,
        String deviceName,
        String osName,
        String browserName,
        String appVersion,
        String installIdShort,
        String credentialIdShort,
        UserRef registeredBy,
        UserRef approvedBy,
        OffsetDateTime approvedAt,
        UserRef blockedBy,
        OffsetDateTime blockedAt,
        int signatureCount,
        int failedAttemptCount,
        OffsetDateTime firstFailedAttemptAt,
        OffsetDateTime lastSeenAt,
        OffsetDateTime registeredAt,
        OffsetDateTime updatedAt) {

    public record UserRef(String userId, String employeeNumber, String name) {}
}
