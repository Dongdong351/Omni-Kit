package com.omnikit.site.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import java.util.List;

/** SITE-018 요청. 회원가입(AUTH-001) 이미 된 사용자의 권한/그룹을 부여한다. */
public record AddMemberRequest(
        @NotBlank String userId,
        @NotNull String authority,
        @NotNull List<String> groupIds) {

    public java.util.UUID userIdAsUuid() {
        return java.util.UUID.fromString(userId);
    }

    public List<Long> groupIdsAsLong() {
        return groupIds == null ? List.of() : groupIds.stream().map(Long::parseLong).toList();
    }
}
