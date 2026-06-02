package com.omnikit.support;

import com.omnikit.common.jwt.JwtTokenProvider;
import com.omnikit.common.jwt.JwtTokenProvider.JwtClaimsInput;
import java.util.List;
import java.util.UUID;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Component;

/**
 * 테스트 전용 JWT 발급 헬퍼.
 *
 * <p>손지유의 AuthController 가 부재한 상태라 테스트는 {@link JwtTokenProvider} 를 직접 호출해
 * 토큰을 만든다. 4단계 device 검증은 stub({@link com.omnikit.common.auth.AuthSupport}) 에서 통과.
 */
@Component
@RequiredArgsConstructor
public class TestJwtIssuer {

    private final JwtTokenProvider jwtTokenProvider;

    public String admin(UUID userId, long siteId, String siteCode) {
        return issue(userId, siteId, siteCode, "admin", "ADM" + userId.toString().substring(0, 4), "관리자", List.of());
    }

    public String manager(UUID userId, long siteId, String siteCode, List<Long> groupIds) {
        return issue(userId, siteId, siteCode, "manager", "MGR" + userId.toString().substring(0, 4), "매니저", groupIds);
    }

    public String operator(UUID userId, long siteId, String siteCode, List<Long> groupIds) {
        return issue(userId, siteId, siteCode, "operator", "OPR" + userId.toString().substring(0, 4), "오퍼레이터", groupIds);
    }

    public String issue(UUID userId, long siteId, String siteCode, String authority,
                        String employeeNumber, String name, List<Long> groups) {
        return jwtTokenProvider.issueAccessToken(new JwtClaimsInput(
                userId, siteId, siteCode, authority, employeeNumber, name,
                /* webauthnCredentialId */ null, /* deviceType */ null, groups)).token();
    }

    public String bearer(String token) {
        return "Bearer " + token;
    }
}
