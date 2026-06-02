package com.omnikit.site.dto;

import jakarta.validation.constraints.NotEmpty;
import jakarta.validation.constraints.NotNull;
import java.util.List;

/** SITE-012 요청. authority는 admin 임명 거부 (SITE_006). */
public record UpdateMemberAuthorityRequest(
        @NotNull String authority,
        @NotNull List<String> groupIds) {

    public List<Long> groupIdsAsLong() {
        return groupIds == null ? List.of() : groupIds.stream().map(Long::parseLong).toList();
    }
}
