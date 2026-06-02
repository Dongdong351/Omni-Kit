package com.omnikit.site.dto;

import java.time.OffsetDateTime;

/** SITE-010 응답. 프런트 SiteSummary 와 정합 (siteName/status/activeMemberCount). */
public record SiteDetailResponse(
        String siteId,
        String siteCode,
        String siteName,
        String address,
        String contactNumber,
        String status,
        OffsetDateTime createdAt,
        long activeMemberCount,
        long groupCount) {
}
