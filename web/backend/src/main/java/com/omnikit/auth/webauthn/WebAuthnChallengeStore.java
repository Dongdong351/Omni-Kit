package com.omnikit.auth.webauthn;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.omnikit.common.exception.DomainException;
import com.omnikit.common.exception.ErrorCode;
import java.time.Duration;
import java.util.UUID;
import lombok.RequiredArgsConstructor;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.stereotype.Component;

@Component
@RequiredArgsConstructor
public class WebAuthnChallengeStore {

    private static final String REG_ID_PREFIX = "webauthn:reg:id:";
    private static final String REG_USER_PREFIX = "webauthn:reg:user:";
    private static final String AUTH_PREFIX = "webauthn:auth:";

    private final StringRedisTemplate redisTemplate;
    private final ObjectMapper objectMapper;
    private final WebAuthnProperties properties;

    public String saveRegistration(UUID userId, RegistrationChallenge value) {
        String challengeId = UUID.randomUUID().toString();
        String payload = write(value.withChallengeId(challengeId));
        Duration ttl = Duration.ofSeconds(properties.challengeTtlSeconds());
        redisTemplate.opsForValue().set(REG_ID_PREFIX + challengeId, payload, ttl);
        redisTemplate.opsForValue().set(REG_USER_PREFIX + userId, challengeId, ttl);
        return challengeId;
    }

    public RegistrationChallenge consumeRegistration(UUID userId, String challengeId) {
        String resolvedChallengeId = challengeId;
        if (resolvedChallengeId == null || resolvedChallengeId.isBlank()) {
            resolvedChallengeId = redisTemplate.opsForValue().get(REG_USER_PREFIX + userId);
        }
        if (resolvedChallengeId == null || resolvedChallengeId.isBlank()) {
            throw new DomainException(ErrorCode.AUTH_023);
        }
        String key = REG_ID_PREFIX + resolvedChallengeId;
        String payload = redisTemplate.opsForValue().get(key);
        redisTemplate.delete(key);
        redisTemplate.delete(REG_USER_PREFIX + userId);
        if (payload == null) {
            throw new DomainException(ErrorCode.AUTH_023);
        }
        return read(payload, RegistrationChallenge.class);
    }

    public String saveAuthentication(AuthenticationChallenge value) {
        String challengeId = UUID.randomUUID().toString();
        String payload = write(value.withChallengeId(challengeId));
        redisTemplate.opsForValue().set(AUTH_PREFIX + challengeId, payload,
                Duration.ofSeconds(properties.challengeTtlSeconds()));
        return challengeId;
    }

    public AuthenticationChallenge consumeAuthentication(String challengeId) {
        if (challengeId == null || challengeId.isBlank()) {
            throw new DomainException(ErrorCode.AUTH_023);
        }
        String key = AUTH_PREFIX + challengeId;
        String payload = redisTemplate.opsForValue().get(key);
        redisTemplate.delete(key);
        if (payload == null) {
            throw new DomainException(ErrorCode.AUTH_023);
        }
        return read(payload, AuthenticationChallenge.class);
    }

    private String write(Object value) {
        try {
            return objectMapper.writeValueAsString(value);
        } catch (JsonProcessingException e) {
            throw new DomainException(ErrorCode.SYS_001, "Failed to serialize WebAuthn challenge", e);
        }
    }

    private <T> T read(String payload, Class<T> type) {
        try {
            return objectMapper.readValue(payload, type);
        } catch (JsonProcessingException e) {
            throw new DomainException(ErrorCode.AUTH_023, "Invalid WebAuthn challenge payload", e);
        }
    }

    public record RegistrationChallenge(
            String challengeId,
            String requestJson,
            UUID userId,
            Long siteId,
            String siteCode,
            UUID deviceId,
            String requestedInstallId,
            String requestedDeviceName,
            String requestedDeviceType) {

        RegistrationChallenge withChallengeId(String nextChallengeId) {
            return new RegistrationChallenge(nextChallengeId, requestJson, userId, siteId, siteCode,
                    deviceId, requestedInstallId, requestedDeviceName, requestedDeviceType);
        }
    }

    public record AuthenticationChallenge(
            String challengeId,
            String requestJson,
            UUID userId,
            Long siteId,
            String siteCode,
            String siteName,
            String employeeNumber,
            String authority,
            String name) {

        AuthenticationChallenge withChallengeId(String nextChallengeId) {
            return new AuthenticationChallenge(nextChallengeId, requestJson, userId, siteId, siteCode,
                    siteName, employeeNumber, authority, name);
        }
    }
}
