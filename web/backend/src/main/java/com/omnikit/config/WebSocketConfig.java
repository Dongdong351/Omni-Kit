package com.omnikit.config;

import com.omnikit.websocket.handler.AlertWsHandler;
import com.omnikit.websocket.handler.ExecutionProgressWsHandler;
import com.omnikit.websocket.handler.LlmConversationWsHandler;
import com.omnikit.websocket.handler.RobotStatusWsHandler;
import com.omnikit.websocket.interceptor.JwtHandshakeInterceptor;
import lombok.RequiredArgsConstructor;
import org.springframework.context.annotation.Configuration;
import org.springframework.web.socket.config.annotation.EnableWebSocket;
import org.springframework.web.socket.config.annotation.WebSocketConfigurer;
import org.springframework.web.socket.config.annotation.WebSocketHandlerRegistry;

/**
 * WS-001/002/003 핸들러 등록
 */
@Configuration
@EnableWebSocket
@RequiredArgsConstructor
public class WebSocketConfig implements WebSocketConfigurer {

    private final RobotStatusWsHandler robotStatusWsHandler;
    private final ExecutionProgressWsHandler executionProgressWsHandler;
    private final AlertWsHandler alertWsHandler;
    private final LlmConversationWsHandler llmConversationWsHandler;
    private final JwtHandshakeInterceptor jwtHandshakeInterceptor;

    @Override
    public void registerWebSocketHandlers(WebSocketHandlerRegistry registry) {

        registry.addHandler(
                        robotStatusWsHandler,
                        "/ws/robots/{robotId}/status",
                        "/ws/robots/status")
                .addInterceptors(jwtHandshakeInterceptor)
                .setAllowedOriginPatterns(
                        "http://localhost:*",
                        "https://localhost:*",
                        "https://omnikit.example.com",
                        "https://*.p.ssafy.io");

        registry.addHandler(
                        executionProgressWsHandler,
                        "/ws/executions/{executionId}",
                        "/ws/executions")
                .addInterceptors(jwtHandshakeInterceptor)
                .setAllowedOriginPatterns(
                        "http://localhost:*",
                        "https://localhost:*",
                        "https://omnikit.example.com",
                        "https://*.p.ssafy.io");

        registry.addHandler(alertWsHandler, "/ws/alerts")
                .addInterceptors(jwtHandshakeInterceptor)
                .setAllowedOriginPatterns(
                        "http://localhost:*",
                        "https://localhost:*",
                        "https://omnikit.example.com",
                        "https://*.p.ssafy.io");

        registry.addHandler(
                        llmConversationWsHandler,
                        "/ws/robots/{robotId}/conversation",
                        "/ws/robots/conversation")
                .addInterceptors(jwtHandshakeInterceptor)
                .setAllowedOriginPatterns(
                        "http://localhost:*",
                        "https://localhost:*",
                        "https://omnikit.example.com",
                        "https://*.p.ssafy.io");
    }
}