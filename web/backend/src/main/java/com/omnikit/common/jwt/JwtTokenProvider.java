package com.omnikit.common.jwt;

import com.omnikit.common.exception.DomainException;
import com.omnikit.common.exception.ErrorCode;
import io.jsonwebtoken.Claims;
import io.jsonwebtoken.JwtException;
import io.jsonwebtoken.Jwts;
import io.jsonwebtoken.security.Keys;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.time.Instant;
import java.util.Date;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.UUID;
import javax.crypto.SecretKey;
import org.springframework.boot.context.properties.EnableConfigurationProperties;
import org.springframework.stereotype.Component;

/**
 * JWT Access Token 발급·검증 (정책 user-G-a — 11개 표준 claims).
 *
 * <p>HS256 + HttpOnly Refresh Token Rotation. {@code webauthnCredentialId}와
 * {@code deviceType}은 WebAuthn 인증(AUTH-022) 후에만 채워지며, 비밀번호만 로그인(AUTH-002)
 * 시점에는 {@code null} → 위험 API(정책 D8 4단계 검증) 호출 시 거부.
 */
@Component
@EnableConfigurationProperties(JwtProperties.class)
public class JwtTokenProvider {

    private final SecretKey signingKey;
    private final JwtProperties properties;

    public JwtTokenProvider(JwtProperties properties) {
        this.properties = properties;
        byte[] keyBytes = properties.secret().getBytes(StandardCharsets.UTF_8);
        if (keyBytes.length < 32) {
            throw new IllegalStateException("auth.jwt.secret must be at least 32 bytes (256 bits) for HS256");
        }
        this.signingKey = Keys.hmacShaKeyFor(keyBytes);
    }

    public IssuedToken issueAccessToken(JwtClaimsInput input) {
        Instant now = Instant.now();
        Instant exp = now.plus(Duration.ofSeconds(properties.accessTokenExpiresInSeconds()));
        String jti = UUID.randomUUID().toString();

        Map<String, Object> claims = new HashMap<>();
        claims.put("siteId", input.siteId());
        claims.put("siteCode", input.siteCode());
        claims.put("authority", input.authority());
        claims.put("employeeNumber", input.employeeNumber());
        claims.put("name", input.name());
        claims.put("webauthnCredentialId", input.webauthnCredentialId());
        claims.put("deviceType", input.deviceType());
        claims.put("groups", input.groups());

        String token = Jwts.builder()
                .subject(input.userId().toString())
                .issuer(properties.issuer())
                .issuedAt(Date.from(now))
                .expiration(Date.from(exp))
                .id(jti)
                .claims(claims)
                .signWith(signingKey, Jwts.SIG.HS256)
                .compact();

        return new IssuedToken(token, jti, now.getEpochSecond(), exp.getEpochSecond());
    }

    public JwtClaims parse(String token) {
        try {
            Claims claims = Jwts.parser()
                    .verifyWith(signingKey)
                    .requireIssuer(properties.issuer())
                    .build()
                    .parseSignedClaims(token)
                    .getPayload();

            // JJWT parses JSON numbers as Integer (not Long) — explicitly convert to Long.
            @SuppressWarnings("unchecked")
            List<?> rawGroups = (List<?>) claims.get("groups", List.class);
            List<Long> groups = rawGroups == null ? List.of() : rawGroups.stream()
                    .filter(Objects::nonNull)
                    .map(v -> ((Number) v).longValue())
                    .toList();

            return new JwtClaims(
                    UUID.fromString(claims.getSubject()),
                    claims.get("siteId", Number.class).longValue(),
                    claims.get("siteCode", String.class),
                    claims.get("authority", String.class),
                    claims.get("employeeNumber", String.class),
                    claims.get("name", String.class),
                    claims.get("webauthnCredentialId", String.class),
                    claims.get("deviceType", String.class),
                    groups,
                    claims.getId(),
                    claims.getIssuedAt().toInstant().getEpochSecond(),
                    claims.getExpiration().toInstant().getEpochSecond());
        } catch (JwtException | IllegalArgumentException e) {
            throw new DomainException(ErrorCode.AUTH_002, "Invalid or expired JWT");
        }
    }

    public long accessTokenExpiresInSeconds() {
        return properties.accessTokenExpiresInSeconds();
    }

    public long refreshTokenExpiresInSeconds() {
        return properties.refreshTokenExpiresInSeconds();
    }

    public record JwtClaimsInput(
            UUID userId,
            Long siteId,
            String siteCode,
            String authority,
            String employeeNumber,
            String name,
            String webauthnCredentialId,
            String deviceType,
            List<Long> groups) {
    }

    public record IssuedToken(String token, String jti, long issuedAt, long expiresAt) {
    }
}
