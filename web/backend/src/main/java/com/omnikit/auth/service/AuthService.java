package com.omnikit.auth.service;

import com.omnikit.auth.dto.LoginRequest;
import com.omnikit.auth.dto.LoginResponse;
import com.omnikit.auth.dto.SignupRequest;
import com.omnikit.auth.dto.SignupResponse;
import com.omnikit.auth.entity.Authority;
import com.omnikit.auth.entity.User;
import com.omnikit.auth.entity.UserStatus;
import com.omnikit.auth.repository.UserGroupRepository;
import com.omnikit.auth.repository.UserRepository;
import com.omnikit.auth.security.AccessTokenDenylist;
import com.omnikit.common.exception.DomainException;
import com.omnikit.common.exception.ErrorCode;
import com.omnikit.common.jwt.JwtTokenProvider;
import com.omnikit.common.security.UuidGenerator;
import com.omnikit.mfa.service.MfaChallengeService;
import com.omnikit.site.entity.Group;
import com.omnikit.site.entity.Site;
import com.omnikit.site.repository.GroupRepository;
import com.omnikit.site.repository.SiteRepository;
import jakarta.servlet.http.HttpServletRequest;
import java.util.Comparator;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/**
 * AUTH-001 회원가입 + AUTH-002 비밀번호 로그인.
 *
 * <p>WebAuthn 등록(AUTH-019/020)·인증(AUTH-021/022)은 별도 서비스다.
 * 정책 2026-05-20: 모든 role 이 WebAuthn 어설션 단계에서만 device-바운드 LoginSession 생성.
 * 패스워드 단계에서는 row 생성 안 함.
 */
@Service
@RequiredArgsConstructor
@Slf4j
public class AuthService {

    private final SiteRepository siteRepository;
    private final UserRepository userRepository;
    private final UserGroupRepository userGroupRepository;
    private final GroupRepository groupRepository;
    private final PasswordEncoder passwordEncoder;
    private final JwtTokenProvider jwtTokenProvider;
    private final MfaChallengeService mfaChallengeService;
    private final AccessTokenDenylist accessTokenDenylist;

    /**
     * AUTH-001 회원가입.
     *
     * <ul>
     *   <li>siteCode lookup → 없으면 SITE_001 (404)</li>
     *   <li>password ≠ passwordConfirm → AUTH_006 (400)</li>
     *   <li>(site_id, employee_number) 중복 → AUTH_003 (409)</li>
     *   <li>자동 가입: {@code authority='operator'}, {@code status='ACTIVE'} (정책 user-C)</li>
     * </ul>
     */
    @Transactional
    public SignupResponse signup(SignupRequest req) {
        if (!req.password().equals(req.passwordConfirm())) {
            throw new DomainException(ErrorCode.AUTH_006);
        }

        Site site = siteRepository.findBySiteCode(req.siteCode())
                .orElseThrow(() -> new DomainException(ErrorCode.SITE_001, "siteCode not found"));

        if (userRepository.existsBySiteIdAndEmployeeNumber(site.getSiteId(), req.employeeNumber())) {
            throw new DomainException(ErrorCode.AUTH_003);
        }

        UUID userId = UuidGenerator.v7();
        User user = User.builder()
                .userId(userId)
                .siteId(site.getSiteId())
                .employeeNumber(req.employeeNumber())
                .name(req.name())
                .passwordHash(passwordEncoder.encode(req.password()))
                .authority(Authority.operator)
                .status(UserStatus.ACTIVE)
                .build();
        userRepository.save(user);

        log.info("AUTH-001 signup ok userId={} site={}-{}", userId, site.getSiteCode(), req.employeeNumber());

        return new SignupResponse(
                userId.toString(),
                site.getSiteCode(),
                site.getSiteId().toString(),
                user.getEmployeeNumber(),
                user.getName(),
                user.getAuthority().name(),
                user.getStatus().name());
    }

    /**
     * AUTH-002 비밀번호 로그인.
     *
     * <ul>
     *   <li>siteCode lookup → 없으면 AUTH_001 (계정 존재 노출 방지)</li>
     *   <li>(site_id, employee_number) lookup → 없으면 AUTH_001</li>
     *   <li>{@code user.status != ACTIVE} → AUTH_001 (INACTIVE/DELETED 차단)</li>
     *   <li>BCrypt password 불일치 → AUTH_001</li>
     * </ul>
     *
     * <p>비밀번호 로그인 응답의 {@code clientDevice}는 항상 {@code null}. 위험 API 호출 시
     * JWT {@code webauthnCredentialId} 검증(정책 D8 4단계)에서 거부된다. 세션관리에는
     * access-only 세션으로 표시된다.
     */
    @Transactional
    public LoginResult login(LoginRequest req, HttpServletRequest servletRequest) {
        Site site = siteRepository.findBySiteCode(req.siteCode())
                .orElseThrow(() -> new DomainException(ErrorCode.AUTH_001));

        User user = userRepository.findBySiteIdAndEmployeeNumber(site.getSiteId(), req.employeeNumber())
                .orElseThrow(() -> new DomainException(ErrorCode.AUTH_001));

        if (!user.getStatus().canLogin()) {
            throw new DomainException(ErrorCode.AUTH_001);
        }

        if (!passwordEncoder.matches(req.password(), user.getPasswordHash())) {
            // TODO: user_log INSERT (log_type='LOGIN', title='LOGIN_FAILED', severity='WARN')
            throw new DomainException(ErrorCode.AUTH_001);
        }

        List<Long> groupIds = userGroupRepository.findAllByUserId(user.getUserId()).stream()
                .map(ug -> ug.getGroupId())
                .sorted()
                .toList();

        Map<Long, String> groupNames = groupIds.isEmpty()
                ? Map.of()
                : groupRepository.findAllById(groupIds).stream()
                        .collect(java.util.stream.Collectors.toMap(Group::getGroupId, Group::getName));

        List<LoginResponse.GroupSummary> groups = groupIds.stream()
                .sorted(Comparator.naturalOrder())
                .map(id -> new LoginResponse.GroupSummary(id.toString(), groupNames.getOrDefault(id, "")))
                .toList();

        if (user.getAuthority() == Authority.admin && mfaChallengeService.hasActiveTotp(user.getUserId())) {
            String challengeId = mfaChallengeService.createChallenge(user, site);
            LoginResponse response = new LoginResponse(
                    user.getUserId().toString(),
                    site.getSiteId().toString(),
                    site.getSiteCode(),
                    site.getName(),
                    user.getAuthority().name(),
                    groups,
                    user.getName(),
                    true,
                    challengeId,
                    null,
                    null,
                    null);
            return new LoginResult(response, null);
        }

        JwtTokenProvider.IssuedToken token = jwtTokenProvider.issueAccessToken(
                new JwtTokenProvider.JwtClaimsInput(
                        user.getUserId(),
                        site.getSiteId(),
                        site.getSiteCode(),
                        user.getAuthority().name(),
                        user.getEmployeeNumber(),
                        user.getName(),
                        null,        // webauthnCredentialId — WebAuthn 인증 후 AUTH-022에서 채움
                        null,        // deviceType         — 동일
                        groupIds));

        // 단일 세션 — 비밀번호 로그인 토큰도 "현재 토큰"으로 등록(이전 토큰 즉시 무효).
        accessTokenDenylist.setCurrentToken(
                user.getUserId(), token.jti(), jwtTokenProvider.refreshTokenExpiresInSeconds());

        // 세션 row 정책 (정책 2026-05-20 — 모든 role 하드웨어 락 강제):
        // admin/manager/operator 모두 WebAuthn 어설션 단계에서 device-바운드 세션이 기록된다.
        // 패스워드 단계는 짧은 transient state — 여기서 row 생성하지 않음. 모든 LoginSession 은 device_id 포함.

        // TODO: user_log INSERT (log_type='LOGIN', title='LOGIN_SUCCESS', severity='INFO')
        log.info("AUTH-002 login ok userId={} site={}-{}", user.getUserId(),
                site.getSiteCode(), user.getEmployeeNumber());

        LoginResponse response = new LoginResponse(
                user.getUserId().toString(),
                site.getSiteId().toString(),
                site.getSiteCode(),
                site.getName(),
                user.getAuthority().name(),
                groups,
                user.getName(),
                false,         // mfaRequired — 2차 MVP에서 admin TOTP 적용 시 true
                null,          // mfaChallengeId
                token.token(),
                jwtTokenProvider.accessTokenExpiresInSeconds(),
                null);         // clientDevice — WebAuthn 인증 후 AUTH-022에서만 채움
        return new LoginResult(response, null);
    }

    public record LoginResult(LoginResponse loginResponse, String refreshToken) {
    }
}
