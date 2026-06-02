package com.omnikit.mfa.service;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.omnikit.auth.dto.LoginResponse;
import com.omnikit.auth.entity.User;
import com.omnikit.auth.entity.UserGroup;
import com.omnikit.auth.repository.UserGroupRepository;
import com.omnikit.auth.repository.UserRepository;
import com.omnikit.auth.security.AccessTokenDenylist;
import com.omnikit.common.exception.DomainException;
import com.omnikit.common.exception.ErrorCode;
import com.omnikit.common.jwt.JwtTokenProvider;
import com.omnikit.common.security.UuidGenerator;
import com.omnikit.mfa.config.MfaProperties;
import com.omnikit.mfa.crypto.MfaCrypto;
import com.omnikit.mfa.dto.MfaChallengeVerifyRequest;
import com.omnikit.mfa.entity.MfaFactor;
import com.omnikit.mfa.entity.MfaRecoveryCode;
import com.omnikit.mfa.repository.MfaFactorRepository;
import com.omnikit.mfa.repository.MfaRecoveryCodeRepository;
import com.omnikit.site.entity.Group;
import com.omnikit.site.entity.Site;
import com.omnikit.site.repository.GroupRepository;
import com.omnikit.site.repository.SiteRepository;
import jakarta.servlet.http.HttpServletRequest;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.time.Duration;
import java.time.OffsetDateTime;
import java.util.Base64;
import java.util.Comparator;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.TimeUnit;
import java.util.stream.Collectors;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/** AUTH-018 — public login MFA challenge verification. */
@Service
@RequiredArgsConstructor
@Slf4j
public class MfaChallengeService {

    private static final String KEY_PREFIX = "mfa:challenge:";
    private static final int MAX_FAILED_COUNT = 5;

    private final StringRedisTemplate redisTemplate;
    private final ObjectMapper objectMapper;
    private final MfaProperties mfaProperties;
    private final MfaFactorRepository factorRepository;
    private final MfaRecoveryCodeRepository recoveryCodeRepository;
    private final UserRepository userRepository;
    private final SiteRepository siteRepository;
    private final UserGroupRepository userGroupRepository;
    private final GroupRepository groupRepository;
    private final JwtTokenProvider jwtTokenProvider;
    private final AccessTokenDenylist accessTokenDenylist;
    private final MfaCrypto mfaCrypto;
    private final MfaTotp mfaTotp;
    private final MfaRecoveryCodes recoveryCodes;

    public boolean hasActiveTotp(UUID userId) {
        return factorRepository.existsByUserIdAndEnabledTrue(userId);
    }

    public String createChallenge(User user, Site site) {
        String challengeId = UuidGenerator.v7().toString();
        ChallengeState state = new ChallengeState(
                user.getUserId(),
                site.getSiteId(),
                site.getSiteCode(),
                0);
        redisTemplate.opsForValue().set(
                key(challengeId),
                writeState(state),
                Duration.ofSeconds(mfaProperties.effectiveChallengeTtlSeconds()));
        return challengeId;
    }

    @Transactional
    public AuthenticationResult verifyChallenge(MfaChallengeVerifyRequest req, HttpServletRequest servletRequest) {
        // TODO: @RateLimit(key='MFA_VERIFY_IP') 적용 (이지언 인프라 AOP 도착 시).
        ChallengeState state = readState(req.challengeId());
        User user = userRepository.findById(state.userId())
                .orElseThrow(() -> new DomainException(ErrorCode.MFA_002));
        Site site = siteRepository.findById(state.siteId())
                .orElseThrow(() -> new DomainException(ErrorCode.MFA_002));
        if (!user.getStatus().canLogin() || !site.getSiteCode().equals(state.siteCode())) {
            throw new DomainException(ErrorCode.MFA_002);
        }

        List<MfaFactor> factors = factorRepository.findAllByUserIdAndEnabledTrueOrderByCreatedAtDesc(user.getUserId());
        if (factors.isEmpty()) {
            throw new DomainException(ErrorCode.MFA_003, "active TOTP factor required");
        }

        if (verifyTotp(factors, req.code()) || verifyRecoveryCode(user.getUserId(), req.code())) {
            redisTemplate.delete(key(req.challengeId()));
            return loginResponse(user, site, servletRequest);
        }

        recordFailure(req.challengeId(), state);
        throw new DomainException(ErrorCode.MFA_001);
    }

    private boolean verifyTotp(List<MfaFactor> factors, String code) {
        OffsetDateTime now = OffsetDateTime.now();
        for (MfaFactor factor : factors) {
            String secret = mfaCrypto.decrypt(factor.getSecretEncrypted());
            MfaTotp.Match match = mfaTotp.verify(secret, code, factor.getLastUsedCounter());
            if (match.success()) {
                factor.recordUsage(now, match.counter());
                return true;
            }
        }
        return false;
    }

    private boolean verifyRecoveryCode(UUID userId, String code) {
        String hash = recoveryCodes.hash(code);
        if (hash == null) {
            return false;
        }
        MfaRecoveryCode recoveryCode = recoveryCodeRepository.findByCodeHashAndUsedAtIsNull(hash)
                .orElse(null);
        if (recoveryCode == null || !recoveryCode.getUserId().equals(userId)) {
            return false;
        }
        recoveryCode.markUsed(OffsetDateTime.now());
        return true;
    }

    private void recordFailure(String challengeId, ChallengeState state) {
        int failedCount = state.failedCount() + 1;
        String redisKey = key(challengeId);
        if (failedCount >= MAX_FAILED_COUNT) {
            redisTemplate.delete(redisKey);
            throw new DomainException(ErrorCode.MFA_002);
        }
        Long ttl = redisTemplate.getExpire(redisKey, TimeUnit.SECONDS);
        if (ttl == null || ttl <= 0) {
            redisTemplate.delete(redisKey);
            throw new DomainException(ErrorCode.MFA_002);
        }
        redisTemplate.opsForValue().set(
                redisKey,
                writeState(new ChallengeState(state.userId(), state.siteId(), state.siteCode(), failedCount)),
                Duration.ofSeconds(ttl));
    }

    private ChallengeState readState(String challengeId) {
        String json = redisTemplate.opsForValue().get(key(challengeId));
        if (json == null) {
            throw new DomainException(ErrorCode.MFA_002);
        }
        try {
            return objectMapper.readValue(json, ChallengeState.class);
        } catch (JsonProcessingException e) {
            redisTemplate.delete(key(challengeId));
            throw new DomainException(ErrorCode.MFA_002, "invalid MFA challenge");
        }
    }

    private String writeState(ChallengeState state) {
        try {
            return objectMapper.writeValueAsString(state);
        } catch (JsonProcessingException e) {
            throw new DomainException(ErrorCode.SYS_001, "Failed to serialize MFA challenge", e);
        }
    }

    private AuthenticationResult loginResponse(User user, Site site, HttpServletRequest servletRequest) {
        List<Long> groupIds = userGroupRepository.findAllByUserId(user.getUserId()).stream()
                .map(UserGroup::getGroupId)
                .sorted()
                .toList();
        Map<Long, String> groupNames = groupIds.isEmpty()
                ? Map.of()
                : groupRepository.findAllById(groupIds).stream()
                        .collect(Collectors.toMap(Group::getGroupId, Group::getName));
        List<LoginResponse.GroupSummary> groups = groupIds.stream()
                .sorted(Comparator.naturalOrder())
                .map(id -> new LoginResponse.GroupSummary(id.toString(), groupNames.getOrDefault(id, "")))
                .toList();

        JwtTokenProvider.IssuedToken token = jwtTokenProvider.issueAccessToken(
                new JwtTokenProvider.JwtClaimsInput(
                        user.getUserId(),
                        site.getSiteId(),
                        site.getSiteCode(),
                        user.getAuthority().name(),
                        user.getEmployeeNumber(),
                        user.getName(),
                        null,
                        null,
                        groupIds));

        // 단일 세션 — admin MFA 로그인 토큰도 "현재 토큰"으로 등록(이전 토큰 즉시 무효).
        accessTokenDenylist.setCurrentToken(
                user.getUserId(), token.jti(), jwtTokenProvider.refreshTokenExpiresInSeconds());
        // MFA 검증 후엔 admin 만 도달 — WebAuthn 어설션 단계에서 device-바운드 세션이 기록되므로
        // 여기 access-only row 는 만들지 않는다. (admin/manager 세션 로그는 device_id 포함 일관성)

        LoginResponse response = new LoginResponse(
                user.getUserId().toString(),
                site.getSiteId().toString(),
                site.getSiteCode(),
                site.getName(),
                user.getAuthority().name(),
                groups,
                user.getName(),
                false,
                null,
                token.token(),
                jwtTokenProvider.accessTokenExpiresInSeconds(),
                null);
        return new AuthenticationResult(response, null);
    }

    private String sha256(String value) {
        try {
            MessageDigest digest = MessageDigest.getInstance("SHA-256");
            return Base64.getUrlEncoder().withoutPadding()
                    .encodeToString(digest.digest(value.getBytes(StandardCharsets.UTF_8)));
        } catch (Exception e) {
            throw new DomainException(ErrorCode.SYS_001, "Failed to hash session token", e);
        }
    }

    private String key(String challengeId) {
        return KEY_PREFIX + challengeId;
    }

    private record ChallengeState(UUID userId, Long siteId, String siteCode, int failedCount) {
    }

    public record AuthenticationResult(LoginResponse loginResponse, String refreshToken) {
    }
}
