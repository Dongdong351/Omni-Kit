package com.omnikit.mfa.dto;

public record ConfirmTotpResponse(
        String factorId,
        boolean enabled) {
}
