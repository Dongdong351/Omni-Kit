package com.omnikit.common.jwt;

import org.springframework.boot.context.properties.ConfigurationProperties;

@ConfigurationProperties(prefix = "auth.jwt")
public record JwtProperties(
        String secret,
        long accessTokenExpiresInSeconds,
        long refreshTokenExpiresInSeconds,
        String issuer) {
}
