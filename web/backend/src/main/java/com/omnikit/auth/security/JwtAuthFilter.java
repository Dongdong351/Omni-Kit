package com.omnikit.auth.security;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.omnikit.auth.entity.Authority;
import com.omnikit.common.exception.DomainException;
import com.omnikit.common.exception.ErrorCode;
import com.omnikit.common.jwt.JwtClaims;
import com.omnikit.common.jwt.JwtTokenProvider;
import com.omnikit.common.response.ApiResponse;
import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import java.io.IOException;
import java.util.Set;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.stereotype.Component;
import org.springframework.web.filter.OncePerRequestFilter;

/**
 * Bearer JWT 인증 필터.
 *
 * <p>요청 경로가 {@link #PUBLIC_PATHS} 또는 {@link #PUBLIC_PREFIXES}에 매치되면 토큰 검증을 건너뛴다.
 * 그 외 경로는 {@code Authorization: Bearer <token>} 헤더가 필수이며, 검증 실패 시 401/403으로 응답한다.
 *
 * <p>본 필터는 정책 D8 4단계 device 검증 중 1단계(JWT 파싱·서명·만료·denylist)만 담당한다.
 * 위험 API의 device.site_id·status·device_type 검증은 별도 인터셉터/가드에서 수행한다.
 */
@Component
@RequiredArgsConstructor
public class JwtAuthFilter extends OncePerRequestFilter {

    private static final String HEADER = "Authorization";
    private static final String BEARER = "Bearer ";

    /** 토큰 없이 호출 가능한 경로 (정확 매치). */
    private static final Set<String> PUBLIC_PATHS = Set.of(
            "/api/v1/auth/signup",
            "/api/v1/auth/login",
            "/api/v1/auth/refresh",
            "/api/v1/auth/mfa/challenge/verify",
            "/api/v1/auth/webauthn/authentication/options",
            "/api/v1/auth/webauthn/authentication/verify",
            "/actuator/health",
            "/actuator/info"
    );

    /** 토큰 없이 호출 가능한 경로 (prefix). */
    // WebSocket handshake 는 브라우저가 Authorization 헤더를 못 보내므로 JwtAuthFilter 우회.
    // /ws/* 의 토큰 검증은 JwtHandshakeInterceptor 가 ?ticket=<JWT> query 로 처리한다.
    private static final Set<String> PUBLIC_PREFIXES = Set.of("/ws/");

    private final JwtTokenProvider jwtTokenProvider;
    private final AccessTokenDenylist denylist;
    private final ObjectMapper objectMapper;

    @Override
    protected boolean shouldNotFilter(HttpServletRequest request) {
        String path = request.getRequestURI();
        if (PUBLIC_PATHS.contains(path)) {
            return true;
        }
        for (String prefix : PUBLIC_PREFIXES) {
            if (path.startsWith(prefix)) {
                // /ws/* 는 항상 우회 (브라우저 WebSocket 이 Authorization 헤더를 보낼 수 없음).
                if ("/ws/".equals(prefix)) {
                    return true;
                }
                String header = request.getHeader(HEADER);
                return header == null || !header.startsWith(BEARER);
            }
        }
        // CORS preflight
        return "OPTIONS".equalsIgnoreCase(request.getMethod());
    }

    @Override
    protected void doFilterInternal(HttpServletRequest request, HttpServletResponse response, FilterChain chain)
            throws ServletException, IOException {
        String header = request.getHeader(HEADER);
        if (header == null || !header.startsWith(BEARER)) {
            writeError(response, ErrorCode.AUTH_002, "Missing Bearer token");
            return;
        }
        String token = header.substring(BEARER.length()).trim();

        try {
            JwtClaims claims = jwtTokenProvider.parse(token);

            if (denylist.isRevoked(claims.jti())) {
                writeError(response, ErrorCode.AUTH_013, "Token revoked");
                return;
            }
            // 단일 세션 — 사용자의 "현재 토큰" jti 와 다르면 거부(새 로그인이 이전 토큰 무효화).
            if (!denylist.isCurrent(claims.userId(), claims.jti())) {
                logger.info("AUTH_031 takeover-denied userId=" + claims.userId()
                        + " jti=" + claims.jti() + " path=" + request.getRequestURI());
                writeError(response, ErrorCode.AUTH_031, "Session superseded by new login");
                return;
            }

            AuthPrincipal principal = new AuthPrincipal(
                    claims.userId(),
                    claims.siteId(),
                    claims.siteCode(),
                    Authority.valueOf(claims.authority()),
                    claims.employeeNumber(),
                    claims.name(),
                    claims.webauthnCredentialId(),
                    claims.deviceType(),
                    claims.groups(),
                    claims.jti(),
                    claims.iat(),
                    claims.exp());
            AuthContext.set(principal);

            chain.doFilter(request, response);
        } catch (DomainException e) {
            writeError(response, e.getErrorCode(), e.getMessage());
        } finally {
            AuthContext.clear();
        }
    }

    private void writeError(HttpServletResponse response, ErrorCode code, String message) throws IOException {
        HttpStatus status = code.httpStatus();
        response.setStatus(status.value());
        response.setContentType(MediaType.APPLICATION_JSON_VALUE);
        response.setCharacterEncoding("UTF-8");
        objectMapper.writeValue(response.getWriter(), ApiResponse.error(code.code(), message));
    }
}
