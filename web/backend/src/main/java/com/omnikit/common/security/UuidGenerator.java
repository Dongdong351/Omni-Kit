package com.omnikit.common.security;

import java.util.UUID;

/**
 * UUID 발급 유틸. SQL은 {@code UUID DEFAULT uuidv7()}로 정의되어 있으나,
 * Hibernate INSERT 시 application에서 ID를 명시 발급해 동시성 race를 줄인다.
 *
 * <p>1차 MVP는 표준 {@link UUID#randomUUID()} (v4)로 충분. 시간 정렬이 필요한 경우
 * {@code com.github.f4b6a3:uuid-creator}의 {@code UuidCreator.getTimeOrderedEpoch()}로
 * 1줄 교체 가능 (build.gradle 의존성만 추가).
 */
public final class UuidGenerator {

    private UuidGenerator() {}

    public static UUID v7() {
        return UUID.randomUUID();
    }
}
