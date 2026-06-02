package com.omnikit.websocket.interceptor;

import com.omnikit.auth.security.AccessTokenDenylist;
import com.omnikit.common.jwt.JwtClaims;
import com.omnikit.common.jwt.JwtTokenProvider;
import com.omnikit.websocket.handler.AlertWsHandler;
import com.omnikit.websocket.handler.ExecutionProgressWsHandler;
import com.omnikit.websocket.handler.RobotStatusWsHandler;
import jakarta.servlet.http.HttpServletRequest;
import java.util.Arrays;
import java.util.HashSet;
import java.util.LinkedHashSet;
import java.util.Map;
import java.util.Set;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.http.HttpHeaders;
import org.springframework.http.server.ServerHttpRequest;
import org.springframework.http.server.ServerHttpResponse;
import org.springframework.http.server.ServletServerHttpRequest;
import org.springframework.stereotype.Component;
import org.springframework.web.socket.WebSocketHandler;
import org.springframework.web.socket.server.HandshakeInterceptor;

/**
 * Upgrade 시점에 JWT 를 검증하고 세션 attribute 에 claims·구독 필터를 채운다.
 *
 * <p>1차 MVP: 헤더 {@code Authorization: Bearer ...} 또는 쿠키 기반(추후) 또는 ticket(추후). 인증 실패는 403 반환.
 *
 * <p>구독 필터 추출:
 * <ul>
 *   <li>{@code /ws/robots/{robotId}/status} → 단일 robotId</li>
 *   <li>{@code /ws/robots/status?robotIds=1,2,3} → 다중</li>
 *   <li>{@code /ws/executions/{executionId}} → 단일</li>
 *   <li>{@code /ws/executions?executionIds=...} → 다중</li>
 * </ul>
 */
@Component
@RequiredArgsConstructor
@Slf4j
public class JwtHandshakeInterceptor implements HandshakeInterceptor {

    private static final String BEARER = "Bearer ";

    private final JwtTokenProvider jwtTokenProvider;
    private final AccessTokenDenylist denylist;

    @Override
    public boolean beforeHandshake(ServerHttpRequest request, ServerHttpResponse response,
                                   WebSocketHandler wsHandler, Map<String, Object> attributes) {
        String token = extractToken(request);
        if (token == null) {
            response.setStatusCode(org.springframework.http.HttpStatus.UNAUTHORIZED);
            return false;
        }
        JwtClaims claims;
        try {
            claims = jwtTokenProvider.parse(token);
        } catch (Exception e) {
            log.debug("ws handshake jwt invalid: {}", e.getMessage());
            response.setStatusCode(org.springframework.http.HttpStatus.UNAUTHORIZED);
            return false;
        }
        // 단일 세션 takeover — 다른 기기에서 새로 로그인된 사용자의 옛 토큰으로 WS 재연결 차단.
        // HTTP 측 JwtAuthFilter 와 동일 규칙.
        if (denylist.isRevoked(claims.jti()) || !denylist.isCurrent(claims.userId(), claims.jti())) {
            response.setStatusCode(org.springframework.http.HttpStatus.UNAUTHORIZED);
            return false;
        }
        attributes.put(RobotStatusWsHandler.SESSION_ATTR_CLAIMS, claims);
        attributes.put(ExecutionProgressWsHandler.SESSION_ATTR_CLAIMS, claims);
        attributes.put(AlertWsHandler.SESSION_ATTR_CLAIMS, claims);

        String uri = request.getURI().getPath();
        String query = request.getURI().getQuery();

        // /ws/robots/{robotId}/status
        if (uri != null && uri.matches("^/ws/robots/\\d+/status$")) {
            String idStr = uri.replaceAll("^/ws/robots/(\\d+)/status$", "$1");
            attributes.put(RobotStatusWsHandler.SESSION_ATTR_ROBOT_IDS, Set.of(Long.parseLong(idStr)));
        } else if (uri != null && uri.equals("/ws/robots/status")) {
            Set<Long> ids = parseLongCsv(query, "robotIds");
            if (!ids.isEmpty()) attributes.put(RobotStatusWsHandler.SESSION_ATTR_ROBOT_IDS, ids);
        }

        // /ws/robots/{robotId}/conversation — LLM 대화 (robot.status 와 동일 구독필터 키 재사용)
        if (uri != null && uri.matches("^/ws/robots/\\d+/conversation$")) {
            String idStr = uri.replaceAll("^/ws/robots/(\\d+)/conversation$", "$1");
            attributes.put(RobotStatusWsHandler.SESSION_ATTR_ROBOT_IDS, Set.of(Long.parseLong(idStr)));
        } else if (uri != null && uri.equals("/ws/robots/conversation")) {
            Set<Long> ids = parseLongCsv(query, "robotIds");
            if (!ids.isEmpty()) attributes.put(RobotStatusWsHandler.SESSION_ATTR_ROBOT_IDS, ids);
        }

        // /ws/executions/{executionId}
        if (uri != null && uri.matches("^/ws/executions/\\d+$")) {
            String idStr = uri.replaceAll("^/ws/executions/(\\d+)$", "$1");
            attributes.put(ExecutionProgressWsHandler.SESSION_ATTR_EXECUTION_IDS,
                    Set.of(Long.parseLong(idStr)));
        } else if (uri != null && uri.equals("/ws/executions")) {
            Set<Long> ids = parseLongCsv(query, "executionIds");
            if (!ids.isEmpty()) attributes.put(ExecutionProgressWsHandler.SESSION_ATTR_EXECUTION_IDS, ids);
        }

        return true;
    }

    @Override
    public void afterHandshake(ServerHttpRequest request, ServerHttpResponse response,
                               WebSocketHandler wsHandler, Exception exception) {
    }

    private String extractToken(ServerHttpRequest request) {
        // Authorization 헤더
        String authHeader = request.getHeaders().getFirst(HttpHeaders.AUTHORIZATION);
        if (authHeader != null && authHeader.startsWith(BEARER)) {
            return authHeader.substring(BEARER.length()).trim();
        }
        // ticket 쿼리 (1차 MVP — 정식 ticket 발급 EP 도입 시 강화)
        if (request instanceof ServletServerHttpRequest s) {
            HttpServletRequest http = s.getServletRequest();
            String ticket = http.getParameter("ticket");
            if (ticket != null && !ticket.isBlank()) return ticket;
        }
        return null;
    }

    private static Set<Long> parseLongCsv(String query, String key) {
        if (query == null) return new HashSet<>();
        Set<Long> result = new LinkedHashSet<>();
        for (String part : query.split("&")) {
            String[] kv = part.split("=", 2);
            if (kv.length == 2 && kv[0].equals(key)) {
                Arrays.stream(kv[1].split(","))
                        .map(String::trim)
                        .filter(s -> !s.isEmpty())
                        .forEach(s -> {
                            try {
                                result.add(Long.parseLong(s));
                            } catch (NumberFormatException ignored) {
                            }
                        });
            }
        }
        return result;
    }
}
