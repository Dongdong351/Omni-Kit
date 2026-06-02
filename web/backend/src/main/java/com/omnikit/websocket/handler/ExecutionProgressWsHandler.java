package com.omnikit.websocket.handler;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.omnikit.common.jwt.JwtClaims;
import com.omnikit.websocket.SessionKicker;
import com.omnikit.websocket.WsEnvelope;
import com.omnikit.websocket.dto.ExecutionProgressEvent;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Component;
import org.springframework.web.socket.CloseStatus;
import org.springframework.web.socket.TextMessage;
import org.springframework.web.socket.WebSocketSession;
import org.springframework.web.socket.handler.TextWebSocketHandler;

/**
 * WS-002 {@code execution.progress.updated} 핸들러.
 *
 * <p>경로:
 * <ul>
 *   <li>{@code /ws/executions/{executionId}}</li>
 *   <li>{@code /ws/executions?executionIds=1,2,3}</li>
 * </ul>
 *
 * <p>권한 필터:
 * <ul>
 *   <li>admin: 사이트 모든 실행 이벤트</li>
 *   <li>manager: 수신 안 함 (1차 MVP)</li>
 *   <li>operator: 본인이 실행한 경우만 (executionTriggeredBy == JWT.sub)</li>
 * </ul>
 */
@Component
@RequiredArgsConstructor
@Slf4j
public class ExecutionProgressWsHandler extends TextWebSocketHandler {

    public static final String SESSION_ATTR_CLAIMS = "claims";
    public static final String SESSION_ATTR_EXECUTION_IDS = "executionIds";

    private final ObjectMapper objectMapper;
    private final SessionKicker sessionKicker;
    private final Map<String, WebSocketSession> sessions = new ConcurrentHashMap<>();

    @Override
    public void afterConnectionEstablished(WebSocketSession session) {
        sessions.put(session.getId(), session);
        Object claimsAttr = session.getAttributes().get(SESSION_ATTR_CLAIMS);
        if (claimsAttr instanceof JwtClaims claims) {
            sessionKicker.register(claims.userId(), session);
        }
    }

    @Override
    public void afterConnectionClosed(WebSocketSession session, CloseStatus status) {
        sessions.remove(session.getId());
        Object claimsAttr = session.getAttributes().get(SESSION_ATTR_CLAIMS);
        if (claimsAttr instanceof JwtClaims claims) {
            sessionKicker.unregister(claims.userId(), session);
        }
    }

    /** {@code triggeredBy} 는 실행자 UUID — operator 필터링에 사용. */
    public void publish(long executionId, UUID triggeredBy, ExecutionProgressEvent event) {
        if (sessions.isEmpty()) return;
        try {
            String payload = objectMapper.writeValueAsString(WsEnvelope.of("execution.progress.updated", event));
            for (WebSocketSession s : sessions.values()) {
                if (!s.isOpen()) continue;
                if (!shouldReceive(s, executionId, triggeredBy)) continue;
                try {
                    s.sendMessage(new TextMessage(payload));
                } catch (Exception e) {
                    log.warn("ws exec send failed session={}: {}", s.getId(), e.getMessage());
                }
            }
        } catch (Exception e) {
            log.warn("ws exec serialize failed: {}", e.getMessage());
        }
    }

    private boolean shouldReceive(WebSocketSession s, long executionId, UUID triggeredBy) {
        Object claimsAttr = s.getAttributes().get(SESSION_ATTR_CLAIMS);
        if (claimsAttr instanceof JwtClaims claims) {
            switch (claims.authority()) {
                case "manager" -> { return false; }
                case "operator" -> {
                    if (triggeredBy == null || !triggeredBy.equals(claims.userId())) return false;
                }
                default -> {}
            }
        }
        Object subAttr = s.getAttributes().get(SESSION_ATTR_EXECUTION_IDS);
        if (subAttr instanceof Set<?> subs && !subs.isEmpty()) {
            return subs.contains(executionId);
        }
        return true;
    }
}
