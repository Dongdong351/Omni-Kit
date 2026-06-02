package com.omnikit.site.dto;

import java.time.OffsetDateTime;

/** SITE-025 응답. 프런트 SiteSummary 와 정합. */
public record UpdateSiteResponse(
        String siteId,
        String siteCode,
        String siteName,
        String address,
        String contactNumber,
        OffsetDateTime updatedAt) {
}
