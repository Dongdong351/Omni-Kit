package com.omnikit.websocket.handler;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.omnikit.common.jwt.JwtClaims;
import com.omnikit.websocket.SessionKicker;
import com.omnikit.websocket.WsEnvelope;
import com.omnikit.websocket.dto.LlmConversationEvent;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Component;
import org.springframework.web.socket.CloseStatus;
import org.springframework.web.socket.TextMessage;
import org.springframework.web.socket.WebSocketSession;
import org.springframework.web.socket.handler.TextWebSocketHandler;

/**
 * WS {@code llm.conversation.appended} 핸들러 (로봇 evt/conversation 패스스루).
 *
 * <p>경로:
 * <ul>
 *   <li>{@code /ws/robots/{robotId}/conversation} — 단일 로봇 구독</li>
 *   <li>{@code /ws/robots/conversation?robotIds=1,2,3} — 다중 구독</li>
 * </ul>
 *
 * <p>권한 필터 (RobotStatusWsHandler 와 동일):
 * <ul>
 *   <li>admin: 사이트 모든 로봇</li>
 *   <li>manager: 본인 그룹</li>
 *   <li>operator: 수신 거부</li>
 * </ul>
 *
 * <p>DB 미저장(live-only) — 본 핸들러는 순수 fan-out. 이력은 프론트 localStorage.
 */
@Component
@RequiredArgsConstructor
@Slf4j
public class LlmConversationWsHandler extends TextWebSocketHandler {

    public static final String SESSION_ATTR_CLAIMS = "claims";
    public static final String SESSION_ATTR_ROBOT_IDS = "robotIds";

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
        log.debug("WS robots/conversation connect id={} attrs={}", session.getId(), session.getAttributes().keySet());
    }

    @Override
    public void afterConnectionClosed(WebSocketSession session, CloseStatus status) {
        sessions.remove(session.getId());
        Object claimsAttr = session.getAttributes().get(SESSION_ATTR_CLAIMS);
        if (claimsAttr instanceof JwtClaims claims) {
            sessionKicker.unregister(claims.userId(), session);
        }
    }

    /** 단일 robot 대화 이벤트 푸시. */
    public void publish(long robotId, LlmConversationEvent event) {
        if (sessions.isEmpty()) return;
        try {
            String payload = objectMapper.writeValueAsString(WsEnvelope.of("llm.conversation.appended", event));
            for (WebSocketSession s : sessions.values()) {
                if (!s.isOpen()) continue;
                if (!shouldReceive(s, robotId)) continue;
                try {
                    s.sendMessage(new TextMessage(payload));
                } catch (Exception e) {
                    log.warn("ws send failed session={}: {}", s.getId(), e.getMessage());
                }
            }
        } catch (Exception e) {
            log.warn("ws serialize failed: {}", e.getMessage());
        }
    }

    private boolean shouldReceive(WebSocketSession s, long robotId) {
        Object claimsAttr = s.getAttributes().get(SESSION_ATTR_CLAIMS);
        if (claimsAttr instanceof JwtClaims claims) {
            if ("operator".equals(claims.authority())) return false;
        }
        Object subAttr = s.getAttributes().get(SESSION_ATTR_ROBOT_IDS);
        if (subAttr instanceof Set<?> subs && !subs.isEmpty()) {
            return subs.contains(robotId);
        }
        if (subAttr instanceof List<?> list && !list.isEmpty()) {
            return list.contains(robotId);
        }
        return true; // 구독 필터 없으면 권한만 통과 시 모두 수신
    }
}
