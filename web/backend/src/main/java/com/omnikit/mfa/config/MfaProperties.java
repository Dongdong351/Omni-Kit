package com.omnikit.mfa.config;

import org.springframework.boot.context.properties.ConfigurationProperties;

@ConfigurationProperties(prefix = "auth.mfa")
public record MfaProperties(
        String encryptionKey,
        long challengeTtlSeconds) {

    public long effectiveChallengeTtlSeconds() {
        return challengeTtlSeconds <= 0 ? 300 : challengeTtlSeconds;
    }
}
