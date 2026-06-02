package com.omnikit.auth.dto;

import java.time.OffsetDateTime;

/** AUTH-011 응답 (정책 user-5-b 주소 컬럼 부재). */
public record MeResponse(
        String userId,
        String employeeNumber,
        String name,
        String authority,
        String status,
        String siteId,
        String siteCode,
        String siteName,
        OffsetDateTime createdAt) {
}
