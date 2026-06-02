package com.omnikit.auth.dto;

import java.time.OffsetDateTime;

/** AUTH-012 응답. */
public record UpdateMeResponse(
        String userId,
        String name,
        OffsetDateTime updatedAt) {
}
