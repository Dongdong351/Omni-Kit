package com.omnikit.auth.security;

import java.time.Duration;
import java.time.Instant;
import java.util.UUID;
import lombok.RequiredArgsConstructor;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.stereotype.Component;

/**
 * Access Token 거부/단일 세션 — Redis 백킹.
 *
 * <p>두 메커니즘:
 * <ol>
 *   <li><b>jti 단건 거부</b> — 명시적 revoke(로그아웃 등). 키 TTL = 원 토큰 잔여 exp.</li>
 *   <li><b>사용자별 현재 토큰(단일 세션)</b> — 사용자당 유효 access token 은 1개.
 *       토큰 발급(로그인/WebAuthn/refresh/MFA)마다 그 jti 를 "현재"로 기록하고,
 *       {@code JwtAuthFilter}/{@code JwtHandshakeInterceptor} 가 매 요청 jti 가 현재와
 *       같은지 검사. 시간 비교가 아니라 jti 동치라 <b>대기 없이 즉시·순서무관</b> 으로
 *       옛 토큰을 무효화한다(이전 epoch -1초 마진의 같은-초 충돌 결함 제거).</li>
 * </ol>
 *
 * <p>현재 토큰 키 부재 시 {@link #isCurrent}=true(fail-open): Redis 손실/기능 도입 전
 * 토큰을 잠그지 않는다(다음 발급 시 재설정). 키 TTL 은 access 토큰 수명보다 충분히
 * 길게(refresh 수명) — "부재"는 사실상 Redis 손실일 때만 발생.
 */
@Component
@RequiredArgsConstructor
public class AccessTokenDenylist {

    private static final String JTI_PREFIX = "denylist:jti:";
    private static final String CURRENT_PREFIX = "denylist:current:";
    /** revokeUser 시 어떤 실제 jti 와도 불일치하도록 넣는 sentinel. */
    private static final String REVOKED_SENTINEL = "__revoked__";

    private final StringRedisTemplate redisTemplate;

    /** {@code jti}를 거부 목록에 추가. {@code expiresAtEpoch}은 원 토큰의 exp(초). */
    public void revoke(String jti, long expiresAtEpoch) {
        if (jti == null || jti.isBlank()) {
            return;
        }
        long ttl = expiresAtEpoch - Instant.now().getEpochSecond();
        if (ttl <= 0) {
            return; // 이미 만료된 토큰 — 거부 등록 불필요
        }
        redisTemplate.opsForValue().set(JTI_PREFIX + jti, "1", Duration.ofSeconds(ttl));
    }

    public boolean isRevoked(String jti) {
        if (jti == null || jti.isBlank()) {
            return false;
        }
        return Boolean.TRUE.equals(redisTemplate.hasKey(JTI_PREFIX + jti));
    }

    /**
     * 사용자의 현재 유효 access token jti 등록(단일 세션). 토큰 발급 직후 호출.
     * 이후 발급되는 토큰이 곧 현재가 되어 이전 토큰들은 {@link #isCurrent}에서 거부된다.
     */
    public void setCurrentToken(UUID userId, String jti, long ttlSeconds) {
        if (userId == null || jti == null || jti.isBlank() || ttlSeconds <= 0) {
            return;
        }
        redisTemplate.opsForValue().set(CURRENT_PREFIX + userId, jti, Duration.ofSeconds(ttlSeconds));
    }

    /**
     * 주어진 access token 의 jti 가 사용자의 현재 토큰과 일치하면 true.
     * 키 부재 시 true(fail-open). userId/jti 누락 시 false(거부).
     */
    public boolean isCurrent(UUID userId, String jti) {
        if (userId == null || jti == null || jti.isBlank()) {
            return false;
        }
        String current = redisTemplate.opsForValue().get(CURRENT_PREFIX + userId);
        if (current == null) {
            return true; // fail-open — Redis 손실/도입 전 토큰 잠금 방지
        }
        return current.equals(jti);
    }

    /**
     * 사용자의 모든 access token 즉시 무효화(admin 강제 만료/세션 폐기).
     * 현재 토큰을 sentinel 로 덮어 어떤 실제 jti 와도 불일치시킨다.
     */
    public void revokeUser(UUID userId, long ttlSeconds) {
        if (userId == null) {
            return;
        }
        long ttl = ttlSeconds <= 0 ? 1 : ttlSeconds;
        redisTemplate.opsForValue().set(CURRENT_PREFIX + userId, REVOKED_SENTINEL, Duration.ofSeconds(ttl));
    }
}
