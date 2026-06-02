package com.omnikit.mfa.dto;

import java.time.OffsetDateTime;

public record MfaFactorResponse(
        String factorId,
        String factorType,
        String displayName,
        boolean enabled,
        OffsetDateTime createdAt,
        OffsetDateTime lastUsedAt) {
}
