package com.omnikit.auth.dto;

import java.time.OffsetDateTime;

public record SessionResponse(
        String sessionId,
        String userId,
        String employeeNumber,
        String name,
        String authority,
        String deviceName,
        OffsetDateTime lastUsedAt,
        OffsetDateTime expiresAt,
        OffsetDateTime revokedAt) {
}
