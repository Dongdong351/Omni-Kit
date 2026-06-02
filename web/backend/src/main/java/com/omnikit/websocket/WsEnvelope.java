package com.omnikit.websocket;

import com.fasterxml.jackson.annotation.JsonInclude;
import java.time.OffsetDateTime;

/**
 * WebSocket 공통 이벤트 봉투 (정책 §12).
 *
 * <pre>
 * { "eventType": "robot.status.updated", "data": {...}, "sentAt": "..." }
 * </pre>
 */
@JsonInclude(JsonInclude.Include.ALWAYS)
public record WsEnvelope<T>(String eventType, T data, OffsetDateTime sentAt) {

    public static <T> WsEnvelope<T> of(String eventType, T data) {
        return new WsEnvelope<>(eventType, data, OffsetDateTime.now());
    }
}
