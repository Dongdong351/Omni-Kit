package com.omnikit.auth.security;

import com.omnikit.auth.entity.Authority;
import java.util.List;
import java.util.UUID;

/**
 * 인증된 요청의 주체. JWT claims를 파싱한 결과 (정책 G-a).
 *
 * <p>{@code webauthnCredentialId}와 {@code deviceType}은 WebAuthn 인증(AUTH-022) 후에만 채워진다.
 * 비밀번호 로그인(AUTH-002)만 통과한 상태에서는 모두 {@code null}이며, 위험 API는 4단계 검증(정책 D8)에서 거부된다.
 */
public record AuthPrincipal(
        UUID userId,
        Long siteId,
        String siteCode,
        Authority authority,
        String employeeNumber,
        String name,
        String webauthnCredentialId,
        String deviceType,
        List<Long> groups,
        String jti,
        long issuedAt,
        long expiresAt) {

    public boolean isAdmin() {
        return authority == Authority.admin;
    }

    public boolean isManager() {
        return authority == Authority.manager;
    }

    public boolean isOperator() {
        return authority == Authority.operator;
    }

    /** 정책 D8 4단계 검증을 통과한 상태인지 (WebAuthn 인증 완료). */
    public boolean isDeviceVerified() {
        return webauthnCredentialId != null && deviceType != null;
    }
}
