package com.omnikit.site.dto;

import java.time.OffsetDateTime;
import java.util.List;

/** SITE-011 응답 항목. */
public record SiteMemberResponse(
        String userId,
        String employeeNumber,
        String name,
        String authority,
        String status,
        List<GroupRef> groups,
        OffsetDateTime createdAt) {

    public record GroupRef(String groupId, String groupName) {}
}
