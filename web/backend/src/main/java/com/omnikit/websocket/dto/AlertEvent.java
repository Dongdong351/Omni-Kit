package com.omnikit.websocket.dto;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.omnikit.common.json.JsonStringId;
import java.time.OffsetDateTime;

/**
 * WS-003 {@code alert.created} 페이로드 (정책 AL-2 polymorphic 펼침 후).
 */
@JsonInclude(JsonInclude.Include.ALWAYS)
public record AlertEvent(
        @JsonStringId Long alertId,
        String senderId,        // "SYSTEM" 또는 UUID 문자열
        String senderName,
        String alertType,
        String severity,
        String title,
        String content,
        @JsonStringId Long logId,
        String logType,
        @JsonStringId Long siteId,
        @JsonStringId Long robotId,
        @JsonStringId Long executionId,
        @JsonStringId Long recipeId,
        Integer stepOrder,
        String errorCode,
        OffsetDateTime createdAt) {
}
