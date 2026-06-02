package com.omnikit.auth.dto;

import jakarta.validation.constraints.NotBlank;

/**
 * AUTH-002 로그인 요청 (정책 user-1-a — 3필드).
 */
public record LoginRequest(
        @NotBlank String siteCode,
        @NotBlank String employeeNumber,
        @NotBlank String password) {
}
