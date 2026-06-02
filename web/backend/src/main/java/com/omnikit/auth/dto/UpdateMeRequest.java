package com.omnikit.auth.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;

/** AUTH-012 요청 — {@code name}만 변경 가능 (정책 user-5-b). */
public record UpdateMeRequest(
        @NotBlank @Size(max = 64) String name) {
}
