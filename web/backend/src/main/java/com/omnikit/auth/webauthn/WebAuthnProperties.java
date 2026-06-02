package com.omnikit.auth.webauthn;

import org.springframework.boot.context.properties.ConfigurationProperties;

@ConfigurationProperties(prefix = "auth.webauthn")
public record WebAuthnProperties(
        String rpId,
        String rpName,
        String rpOrigin,
        long challengeTtlSeconds) {
}
