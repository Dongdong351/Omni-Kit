package com.omnikit.site.dto;

import jakarta.validation.constraints.Size;

/** SITE-025 요청. 모두 선택 필드이지만 1개 이상 필수 (서비스에서 검증). */
public record UpdateSiteRequest(
        @Size(max = 128) String name,
        @Size(max = 256) String address,
        @Size(max = 32) String contactNumber) {

    public boolean isEmpty() {
        return blank(name) && blank(address) && blank(contactNumber);
    }

    private static boolean blank(String s) {
        return s == null || s.isBlank();
    }
}
