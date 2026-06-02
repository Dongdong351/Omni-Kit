package com.omnikit.auth.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;

/**
 * AUTH-001 회원가입 요청 (정책 user-1-a 5필드).
 */
public record SignupRequest(
        @NotBlank @Size(max = 64) String siteCode,
        @NotBlank @Size(max = 32) String employeeNumber,
        @NotBlank @Size(min = 8, max = 100) String password,
        @NotBlank @Size(min = 8, max = 100) String passwordConfirm,
        @NotBlank @Size(max = 64) String name) {
}
