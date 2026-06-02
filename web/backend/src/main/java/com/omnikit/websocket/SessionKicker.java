package com.omnikit.websocket;

import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Component;
import org.springframework.web.socket.CloseStatus;
import org.springframework.web.socket.WebSocketSession;

/**
 * 단일 세션 정책(2026-05-15) — 사용자별 활성 WebSocket 세션 트래커.
 *
 * <p>각 {@code *WsHandler} 가 {@code afterConnectionEstablished} 에서 {@link #register} 호출,
 * {@code afterConnectionClosed} 에서 {@link #unregister} 호출. 신규 로그인 시 {@link #kick} 으로
 * 해당 사용자의 모든 활성 연결을 {@code CloseStatus(4401)} 로 종료.
 *
 * <p>{@code CloseStatus 4401} 은 사설 코드 (4xxx 는 RFC 6455 에서 application-defined). 4401 의 의미는
 * "다른 기기에서 로그인되어 종료" — 프런트는 이 코드를 보면 즉시 로그인 페이지로 보낸다.
 *
 * <p>1차 MVP — 단일 JVM 메모리. 다중 인스턴스로 가는 시점에 Redis pub/sub 등으로 broadcast 필요.
 */
@Component
@Slf4j
public class SessionKicker {

    /** 4xxx 사설 close code — "session superseded by new login". */
    public static final CloseStatus SUPERSEDED = new CloseStatus(4401, "session superseded");

    private final Map<UUID, Set<WebSocketSession>> sessions = new ConcurrentHashMap<>();

    public void register(UUID userId, WebSocketSession session) {
        if (userId == null || session == null) return;
        sessions.computeIfAbsent(userId, k -> ConcurrentHashMap.newKeySet()).add(session);
    }

    public void unregister(UUID userId, WebSocketSession session) {
        if (userId == null || session == null) return;
        Set<WebSocketSession> set = sessions.get(userId);
        if (set == null) return;
        set.remove(session);
        if (set.isEmpty()) sessions.remove(userId);
    }

    /**
     * 사용자의 모든 활성 WS 연결을 강제 종료. 신규 로그인 직후 호출.
     * 비동기 호출자가 close 실패에 영향받지 않도록 예외는 로그만 남김.
     */
    public void kick(UUID userId, String reason) {
        if (userId == null) return;
        Set<WebSocketSession> set = sessions.remove(userId);
        if (set == null || set.isEmpty()) return;
        log.info("WS session kick userId={} reason={} count={}", userId, reason, set.size());
        for (WebSocketSession s : set) {
            try {
                if (s.isOpen()) s.close(SUPERSEDED);
            } catch (Exception e) {
                log.warn("WS kick failed sessionId={}: {}", s.getId(), e.getMessage());
            }
        }
    }

    /** 테스트·디버그용. */
    int activeUserCount() {
        return sessions.size();
    }
}
