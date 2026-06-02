package com.omnikit.auth.dto;

import java.util.List;

/**
 * AUTH-002 응답 (정책 user-D 그룹 매핑 + 정책 G-a JWT claims).
 *
 * <p>비밀번호 로그인만 통과한 시점이므로 {@code clientDevice}는 항상 {@code null}.
 * 승인된 장치 정보는 AUTH-022 WebAuthn 인증 검증 응답에서만 채운다.
 */
public record LoginResponse(
        String userId,
        String siteId,
        String siteCode,
        String siteName,
        String authority,
        List<GroupSummary> groups,
        String name,
        boolean mfaRequired,
        String mfaChallengeId,
        String accessToken,
        Long accessTokenExpiresIn,
        Object clientDevice) {

    public record GroupSummary(String groupId, String groupName) {}
}
