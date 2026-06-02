package com.omnikit.mfa.dto;

import jakarta.validation.constraints.NotBlank;

public record ConfirmTotpRequest(
        @NotBlank String factorId,
        @NotBlank String code) {
}
