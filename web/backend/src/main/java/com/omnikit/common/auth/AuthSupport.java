package com.omnikit.common.auth;

import com.omnikit.common.exception.DomainException;
import com.omnikit.common.exception.ErrorCode;
import com.omnikit.common.jwt.JwtClaims;
import com.omnikit.common.jwt.JwtTokenProvider;
import jakarta.servlet.http.HttpServletRequest;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Component;

/**
 * Authorization 헤더에서 JWT 를 추출·파싱한다 (최소 stub).
 *
 * <p>본격적인 4단계 device 검증(정책 D8)·denylist·계정 상태 확인은 손지유 담당
 * {@code AuthSessionGuard}가 처리한다. 본 헬퍼는 이지언 도메인이 인증 컨텍스트가 필요할 때
 * 최소한의 서명·만료 검증만 수행하는 임시 보조 도구.
 */
@Component
@RequiredArgsConstructor
public class AuthSupport {

    private static final String HEADER = "Authorization";
    private static final String BEARER = "Bearer ";

    private final JwtTokenProvider jwtTokenProvider;

    public JwtClaims required(HttpServletRequest request) {
        String header = request.getHeader(HEADER);
        if (header == null || !header.startsWith(BEARER)) {
            throw new DomainException(ErrorCode.AUTH_002, "Authorization header missing");
        }
        return jwtTokenProvider.parse(header.substring(BEARER.length()).trim());
    }
}
