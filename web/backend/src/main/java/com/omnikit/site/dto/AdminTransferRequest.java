package com.omnikit.site.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotEmpty;
import java.util.List;

/** SITE-020 요청. confirmText="TRANSFER_ADMIN" 필수. */
public record AdminTransferRequest(
        @NotBlank String targetUserId,
        @NotEmpty List<String> fallbackGroupIds,
        @NotBlank String confirmText) {

    public java.util.UUID targetUserIdAsUuid() {
        return java.util.UUID.fromString(targetUserId);
    }

    public List<Long> fallbackGroupIdsAsLong() {
        return fallbackGroupIds.stream().map(Long::parseLong).toList();
    }
}
