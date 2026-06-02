package com.omnikit.common.id;

import java.security.SecureRandom;

/**
 * 1차 MVP BIGINT PK 발급 — {@code (epoch_ms << 20) | random20bit}.
 *
 * <p>~10^15 범위로 64-bit 안에 안전. 운영팀이 시퀀스 도입 시 본 유틸만 교체. 시간 순 정렬 보장.
 *
 * <p>로봇·그리퍼·로봇모델·그리퍼모델 등 BIGINT PK 가 필요한 모든 엔티티의 공통 발급기.
 */
public final class IdGenerator {

    private static final SecureRandom RANDOM = new SecureRandom();

    private IdGenerator() {}

    public static long nextId() {
        long ts = System.currentTimeMillis();
        long rand = RANDOM.nextInt(1 << 20);
        return (ts << 20) | rand;
    }
}
