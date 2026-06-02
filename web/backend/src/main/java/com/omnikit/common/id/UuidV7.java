package com.omnikit.common.id;

import java.util.UUID;
import java.util.concurrent.ThreadLocalRandom;

/**
 * UUID v7 생성 유틸리티.
 *
 * <p>구조: 48-bit unix_ts_ms | 4-bit version(7) | 12-bit rand_a | 2-bit variant(10) | 62-bit rand_b
 * 시간 순 정렬 보장 + LRU dedup 캐시 친화적.
 * MQTT messageId 및 correlationId 생성에 사용.
 */
public final class UuidV7 {

    private UuidV7() {}

    public static UUID generate() {
        ThreadLocalRandom rng = ThreadLocalRandom.current();
        long tsMs  = System.currentTimeMillis();
        long randA = rng.nextLong() & 0xFFFL;                  // 12 random bits
        long randB = rng.nextLong() & 0x3FFFFFFFFFFFFFFFL;    // 62 random bits

        // MSB: [48-bit ts][0111 version][12-bit rand_a]
        long msb = (tsMs << 16) | 0x7000L | randA;
        // LSB: [10 variant][62-bit rand_b]
        long lsb = Long.MIN_VALUE | randB;

        return new UUID(msb, lsb);
    }

    public static String generateString() {
        return generate().toString();
    }
}
