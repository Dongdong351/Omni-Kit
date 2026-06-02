package com.omnikit.common.idempotency;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.omnikit.common.exception.DomainException;
import com.omnikit.common.exception.ErrorCode;
import java.time.Duration;
import java.util.UUID;
import java.util.function.Supplier;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.stereotype.Service;

/**
 * Idempotency-Key 처리 (정책 P-CMN-02).
 *
 * <p>SQL 테이블 부재 → Redis 단일 진실 출처. 키 구조:
 * <pre>
 *   idempotency:{scope}:{userId}:{key}        → 캐시된 응답 JSON 또는 lock marker
 *   idempotency:lock:{scope}:{userId}:{key}   → in-progress (SETNX, 30s TTL)
 * </pre>
 *
 * <p>1차 MVP는 본문 해시 비교 생략 — 같은 키 + 같은 사용자는 무조건 캐시 응답 반환. 본문 변조 검출은
 * 2차 MVP 강화 항목 (인프라 #13).
 */
@Service
@RequiredArgsConstructor
@Slf4j
public class IdempotencyService {

    private static final Duration LOCK_TTL = Duration.ofSeconds(30);
    private static final Duration RESPONSE_TTL = Duration.ofMinutes(10);

    private final StringRedisTemplate redis;
    private final ObjectMapper objectMapper;

    /**
     * Idempotent 실행. 키가 비어 있으면 {@code SEC_002}, 동일 키가 in-progress 이면 {@code SEC_003},
     * 동일 키가 이미 완료되었으면 캐시된 응답 반환.
     */
    public <T> T execute(IdempotencyScope scope, UUID userId, String key, Class<T> responseType, Supplier<T> action) {
        if (key == null || key.isBlank()) {
            throw new DomainException(ErrorCode.SEC_002);
        }

        String cacheKey = cacheKey(scope, userId, key);
        String lockKey = lockKey(scope, userId, key);

        // 1. 캐시 hit
        String cached = redis.opsForValue().get(cacheKey);
        if (cached != null) {
            return deserialize(cached, responseType);
        }

        // 2. lock 획득
        Boolean acquired = redis.opsForValue().setIfAbsent(lockKey, "1", LOCK_TTL);
        if (!Boolean.TRUE.equals(acquired)) {
            throw new DomainException(ErrorCode.SEC_003);
        }

        try {
            // 2-1. lock 획득 후 다시 캐시 hit 확인 (race)
            cached = redis.opsForValue().get(cacheKey);
            if (cached != null) {
                return deserialize(cached, responseType);
            }

            T result = action.get();
            try {
                redis.opsForValue().set(cacheKey, objectMapper.writeValueAsString(result), RESPONSE_TTL);
            } catch (JsonProcessingException e) {
                log.warn("idempotency response serialize failed scope={} key={}: {}", scope, key, e.getMessage());
            }
            return result;
        } finally {
            redis.delete(lockKey);
        }
    }

    private <T> T deserialize(String json, Class<T> type) {
        try {
            return objectMapper.readValue(json, type);
        } catch (JsonProcessingException e) {
            throw new IllegalStateException("idempotency cache deserialize failed", e);
        }
    }

    private String cacheKey(IdempotencyScope scope, UUID userId, String key) {
        return "idempotency:" + scope.name() + ":" + userId + ":" + key;
    }

    private String lockKey(IdempotencyScope scope, UUID userId, String key) {
        return "idempotency:lock:" + scope.name() + ":" + userId + ":" + key;
    }
}
