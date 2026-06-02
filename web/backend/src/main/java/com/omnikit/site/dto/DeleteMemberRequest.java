package com.omnikit.site.dto;

import jakarta.validation.constraints.NotBlank;

/** SITE-019 요청 — 비활성화 vs 영구 삭제 선택 (정책 user-2-d). */
public record DeleteMemberRequest(
        /** "INACTIVE" 또는 "DELETED" (기본 INACTIVE). */
        String newStatus,
        @NotBlank String confirmText,
        String reason) {

    public String resolvedStatus() {
        if (newStatus == null || newStatus.isBlank()) {
            return "INACTIVE";
        }
        return newStatus.toUpperCase();
    }
}
