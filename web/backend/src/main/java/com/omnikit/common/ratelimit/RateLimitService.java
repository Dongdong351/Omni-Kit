package com.omnikit.common.ratelimit;

import com.omnikit.common.exception.DomainException;
import com.omnikit.common.exception.ErrorCode;
import java.time.Duration;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.stereotype.Service;

/**
 * Redis 카운터 기반 fixed-window rate limit (정책 P-CMN-13).
 *
 * <p>{@code key:rate:{name}:{owner}}. 첫 호출에서 카운터 1로 SET + windowSeconds TTL, 이후 INCR. INCR 결과가
 * maxRequests 초과 시 {@code SYS_002}({@code 503 Service Unavailable} — 1차 MVP 임시; 운영 시 {@code 429} 전환 고려).
 */
@Service
@RequiredArgsConstructor
@Slf4j
public class RateLimitService {

    private final StringRedisTemplate redis;

    /** {@code owner} 는 보통 userId/IP/세션 식별자. null 이면 anonymous 로 처리. */
    public void enforce(String name, String owner, int windowSeconds, int maxRequests) {
        String key = "rate:" + name + ":" + (owner == null ? "anon" : owner);
        Long count;
        try {
            count = redis.opsForValue().increment(key);
            if (count != null && count == 1L) {
                redis.expire(key, Duration.ofSeconds(windowSeconds));
            }
        } catch (Exception e) {
            log.warn("rate limit redis error name={} owner={}: {} — fail-open", name, owner, e.getMessage());
            return; // Redis 장애 시 fail-open (가용성 우선, 1차 MVP)
        }
        if (count != null && count > maxRequests) {
            throw new DomainException(ErrorCode.SYS_002,
                    "Rate limit exceeded for " + name + " (" + count + "/" + maxRequests + " per " + windowSeconds + "s)");
        }
    }
}
