package com.omnikit.mqtt;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.omnikit.common.id.UuidV7;

import java.time.OffsetDateTime;
import java.time.ZoneOffset;

/**
 * MQTT 공통 메시지 Envelope.
 *
 * <p>모든 cmd/* 발행과 evt/* 수신에 공통으로 사용되는 외부 래퍼.
 * messageId: UUID v7 — Paho 어댑터 LRU 1024 dedup 캐시 키.
 * correlationId: HTTP Idempotency-Key 또는 executionId — evt/* 응답 추적용.
 *
 * @param messageId     UUID v7. 재전송 시 동일 ID 유지 (dedup 목적).
 * @param timestamp     발행 시각 (ISO 8601, UTC). 선택 필드 — null 허용.
 * @param correlationId 요청 추적 ID. 해당 없는 메시지는 null.
 * @param payload       토픽별 페이로드.
 */
@JsonInclude(JsonInclude.Include.NON_NULL)
public record MqttEnvelope<T>(
        String messageId,
        OffsetDateTime timestamp,
        String correlationId,
        T payload) {

    /**
     * 신규 메시지 생성 — messageId/timestamp 자동 발급.
     *
     * @param correlationId 추적 ID (없으면 null)
     * @param payload       토픽별 페이로드
     */
    public static <T> MqttEnvelope<T> of(String correlationId, T payload) {
        return new MqttEnvelope<>(
                UuidV7.generateString(),
                OffsetDateTime.now(ZoneOffset.UTC),
                correlationId,
                payload);
    }

    /**
     * correlationId 없는 메시지 (heartbeat, 일부 cmd/*).
     */
    public static <T> MqttEnvelope<T> of(T payload) {
        return of(null, payload);
    }
}
