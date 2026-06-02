package com.omnikit.common.security;

import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import java.io.IOException;
import org.springframework.core.Ordered;
import org.springframework.core.annotation.Order;
import org.springframework.stereotype.Component;
import org.springframework.web.filter.OncePerRequestFilter;

/**
 * 보안 헤더 필터 (정책 P-CMN-11).
 *
 * <p>모든 HTTP 응답에 다음 헤더를 추가한다:
 * <ul>
 *   <li>{@code Strict-Transport-Security}: HTTPS 강제 (1년)</li>
 *   <li>{@code X-Frame-Options}: clickjacking 방지</li>
 *   <li>{@code X-Content-Type-Options}: MIME sniffing 차단</li>
 *   <li>{@code Referrer-Policy}: cross-origin referrer 누설 차단</li>
 *   <li>{@code Content-Security-Policy}: 1차 MVP 최소 정책 (default-src 'self')</li>
 * </ul>
 *
 * <p>운영 Nginx 가 같은 헤더를 추가하더라도 본 필터로 backend-level 안전망 유지.
 */
@Component
@Order(Ordered.HIGHEST_PRECEDENCE + 100)
public class SecurityHeadersFilter extends OncePerRequestFilter {

    @Override
    protected void doFilterInternal(HttpServletRequest request, HttpServletResponse response, FilterChain chain)
            throws ServletException, IOException {
        response.setHeader("Strict-Transport-Security", "max-age=31536000; includeSubDomains");
        response.setHeader("X-Frame-Options", "DENY");
        response.setHeader("X-Content-Type-Options", "nosniff");
        response.setHeader("Referrer-Policy", "no-referrer");
        response.setHeader("Content-Security-Policy", "default-src 'self'");
        chain.doFilter(request, response);
    }
}
