package com.omnikit.websocket.dto;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.omnikit.common.json.JsonStringId;
import java.time.OffsetDateTime;

/**
 * WS {@code llm.conversation.appended} 페이로드.
 *
 * <p>로봇 {@code evt/conversation} 패스스루 — STT 사용자 발화 / LLM assistant text block.
 * 같은 {@code turnId} 로 묶어 user 1 + assistant N (append) 으로 표시(프론트 책임).
 *
 * <p>DB 미저장 — live-only. 이력은 프론트 localStorage 가 담당하므로
 * 늦게 접속한 클라이언트는 과거 대화를 받지 못한다(retain=false, 의도된 한계).
 */
@JsonInclude(JsonInclude.Include.ALWAYS)
public record LlmConversationEvent(
        @JsonStringId Long robotId,
        String role,
        String content,
        Integer turnId,
        OffsetDateTime timestamp) {
}
