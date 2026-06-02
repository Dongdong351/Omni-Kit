package com.omnikit.mfa.dto;

public record SetupTotpResponse(
        String factorId,
        String otpauthUri,
        String secret) {
}
