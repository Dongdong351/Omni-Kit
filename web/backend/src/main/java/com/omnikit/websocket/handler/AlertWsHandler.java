package com.omnikit.websocket.handler;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.omnikit.common.jwt.JwtClaims;
import com.omnikit.websocket.SessionKicker;
import com.omnikit.websocket.WsEnvelope;
import com.omnikit.websocket.dto.AlertEvent;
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
 * WS-003 {@code alert.created} 핸들러.
 *
 * <p>경로: {@code /ws/alerts}.
 *
 * <p>수신 권한은 {@code alert_receiver} 매칭 사용자만 (정책 AL-2). 1차 MVP는 알림 도메인이 손지유 책임이라
 * 본 핸들러는 {@code receiverUserIds} 집합을 받아 그 사용자 세션만 푸시한다.
 */
@Component
@RequiredArgsConstructor
@Slf4j
public class AlertWsHandler extends TextWebSocketHandler {

    public static final String SESSION_ATTR_CLAIMS = "claims";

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

    /** {@code receiverUserIds} 가 비어 있으면 모든 인증 세션에 broadcast (1차 MVP). */
    public void publish(Set<UUID> receiverUserIds, AlertEvent event) {
        if (sessions.isEmpty()) return;
        try {
            String payload = objectMapper.writeValueAsString(WsEnvelope.of("alert.created", event));
            for (WebSocketSession s : sessions.values()) {
                if (!s.isOpen()) continue;
                if (!shouldReceive(s, receiverUserIds)) continue;
                try {
                    s.sendMessage(new TextMessage(payload));
                } catch (Exception e) {
                    log.warn("ws alert send failed session={}: {}", s.getId(), e.getMessage());
                }
            }
        } catch (Exception e) {
            log.warn("ws alert serialize failed: {}", e.getMessage());
        }
    }

    private boolean shouldReceive(WebSocketSession s, Set<UUID> receivers) {
        if (receivers == null || receivers.isEmpty()) return true;
        Object claimsAttr = s.getAttributes().get(SESSION_ATTR_CLAIMS);
        if (!(claimsAttr instanceof JwtClaims claims)) return false;
        return receivers.contains(claims.userId());
    }
}
