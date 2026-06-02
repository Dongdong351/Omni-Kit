package com.omnikit.auth.dto;

import jakarta.validation.constraints.NotBlank;

public record RevokeSessionRequest(
        @NotBlank String confirmText,
        String reason) {
}
