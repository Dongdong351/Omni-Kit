package com.omnikit.common.jwt;

import java.util.List;
import java.util.UUID;

/**
 * Access Token JWT 표준 11개 claims (정책 user-G-a).
 *
 * <pre>
 *   sub                   user.user_id            (subject)
 *   iat                   issued-at               (epoch seconds)
 *   exp                   expires                 (epoch seconds)
 *   jti                   token id                (denylist 용)
 *   siteId                user.site_id            (BIGINT)
 *   siteCode              site.site_code          (JOIN)
 *   authority             user.authority          (admin/manager/operator)
 *   employeeNumber        user.employee_number
 *   name                  user.name
 *   webauthnCredentialId  device.webauthn_credential_id (WebAuthn 인증 후만, null 가능)
 *   deviceType            device.device_type            (MOBILE/PC/TABLET, null 가능)
 *   groups                user_group → group_id[] BIGINT 배열
 * </pre>
 *
 * <p>매 API 요청 시 서명 검증만으로 권한·스코프 판단 — DB 조회 0회 (정책 user-G-a).
 */
public record JwtClaims(
        UUID userId,
        Long siteId,
        String siteCode,
        String authority,
        String employeeNumber,
        String name,
        String webauthnCredentialId,
        String deviceType,
        List<Long> groups,
        String jti,
        long iat,
        long exp) {
}
