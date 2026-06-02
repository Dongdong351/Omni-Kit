package com.omnikit.site.dto;

import java.time.OffsetDateTime;

/** SITE-021/022/023 response item. */
public record SiteGroupResponse(
        String groupId,
        String siteId,
        String name,
        String description,
        OffsetDateTime createdAt,
        OffsetDateTime updatedAt,
        long managerCount,
        long workerCount) {
}
