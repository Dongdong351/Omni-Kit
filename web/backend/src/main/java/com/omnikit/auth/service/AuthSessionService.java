package com.omnikit.auth.service;

import com.omnikit.auth.dto.LoginResponse;
import com.omnikit.auth.dto.RevokeSessionRequest;
import com.omnikit.auth.dto.SessionListResponse;
import com.omnikit.auth.dto.SessionResponse;
import com.omnikit.auth.entity.LoginSession;
import com.omnikit.auth.entity.User;
import com.omnikit.auth.entity.UserGroup;
import com.omnikit.auth.repository.LoginSessionRepository;
import com.omnikit.auth.repository.UserGroupRepository;
import com.omnikit.auth.repository.UserRepository;
import com.omnikit.auth.security.AccessTokenDenylist;
import com.omnikit.auth.security.AuthPrincipal;
import com.omnikit.common.exception.DomainException;
import com.omnikit.common.exception.ErrorCode;
import com.omnikit.common.jwt.JwtTokenProvider;
import com.omnikit.device.entity.Device;
import com.omnikit.device.entity.DeviceStatus;
import com.omnikit.device.repository.DeviceRepository;
import com.omnikit.site.entity.Group;
import com.omnikit.site.entity.Site;
import com.omnikit.site.repository.GroupRepository;
import com.omnikit.site.repository.SiteRepository;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.SecureRandom;
import java.time.OffsetDateTime;
import java.util.Base64;
import java.util.Comparator;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.stream.Collectors;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/** AUTH-004 / 005 / 006. */
@Service
@RequiredArgsConstructor
@Slf4j
public class AuthSessionService {

    private static final String CONFIRM_REVOKE = "REVOKE_SESSION";
    private static final SecureRandom SECURE_RANDOM = new SecureRandom();

    private final LoginSessionRepository loginSessionRepository;
    private final UserRepository userRepository;
    private final SiteRepository siteRepository;
    private final UserGroupRepository userGroupRepository;
    private final GroupRepository groupRepository;
    private final DeviceRepository deviceRepository;
    private final JwtTokenProvider jwtTokenProvider;
    private final AccessTokenDenylist accessTokenDenylist;

    @Transactional
    public RefreshResult refresh(String refreshToken) {
        if (refreshToken == null || refreshToken.isBlank()) {
            throw new DomainException(ErrorCode.AUTH_002, "refresh_token cookie required");
        }
        LoginSession session = loginSessionRepository.findBySessionTokenHash(sha256(refreshToken))
                .orElseThrow(() -> new DomainException(ErrorCode.AUTH_004));
        OffsetDateTime now = OffsetDateTime.now();
        if (!session.isActive(now)) {
            throw new DomainException(ErrorCode.AUTH_005);
        }

        User user = userRepository.findById(session.getUserId())
                .orElseThrow(() -> new DomainException(ErrorCode.AUTH_001));
        Site site = siteRepository.findById(user.getSiteId())
                .orElseThrow(() -> new DomainException(ErrorCode.SITE_001));
        Device device = null;
        if (session.getDeviceId() != null) {
            device = deviceRepository.findById(session.getDeviceId())
                    .orElseThrow(() -> new DomainException(ErrorCode.CLIENT_001));
            if (device.getStatus() != DeviceStatus.APPROVED || !device.getSiteId().equals(site.getSiteId())) {
                throw new DomainException(ErrorCode.CLIENT_005);
            }
        }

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
                        device == null ? null : device.getWebauthnCredentialId(),
                        device == null ? null : device.getDeviceType().name(),
                        groupIds));

        // 단일 세션 — 회전된 새 access token 을 현재로 (직전 토큰 즉시 무효).
        accessTokenDenylist.setCurrentToken(
                user.getUserId(), token.jti(), jwtTokenProvider.refreshTokenExpiresInSeconds());

        String nextRefreshToken = randomToken();
        session.rotateTokenHash(sha256(nextRefreshToken), now.plusSeconds(jwtTokenProvider.refreshTokenExpiresInSeconds()));
        session.touch(now);

        LoginResponse body = new LoginResponse(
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
        return new RefreshResult(body, nextRefreshToken);
    }

    @Transactional(readOnly = true)
    public SessionListResponse sessions(AuthPrincipal me, String userId, boolean activeOnly) {
        // 세션 관리 페이지는 프런트 라우팅에서 admin 전용으로 차단됨 — 백엔드는 site_id 기준으로 통합 반환.
        // 단, JWT 의 authority claim 은 토큰 발급 시점의 값이라 권한 변경 직후엔 stale 할 수 있어
        // DB 의 현재 권한도 함께 확인한다 (manager→admin 승급 후 재로그인 안 한 경우 대비).
        boolean adminByJwt = me.isAdmin();
        boolean adminByDb = userRepository.findById(me.userId())
                .map(u -> u.getAuthority() == com.omnikit.auth.entity.Authority.admin)
                .orElse(false);
        boolean isAdmin = adminByJwt || adminByDb;

        List<LoginSession> sessions;
        if (isAdmin) {
            List<User> siteUsers = userRepository.findAllBySiteId(me.siteId());
            List<UUID> userIds = userId == null
                    ? siteUsers.stream().map(User::getUserId).toList()
                    : siteUsers.stream()
                            .map(User::getUserId)
                            .filter(id -> id.toString().equals(userId))
                            .toList();
            sessions = userIds.isEmpty()
                    ? List.of()
                    : loginSessionRepository.findAllByUserIdIn(userIds);
        } else {
            sessions = loginSessionRepository.findAllByUserId(me.userId());
        }
        log.info("SESSIONS list me={} authJwt={} authDb={} isAdmin={} siteId={} found={} userFilter={} activeOnly={}",
                me.userId(), adminByJwt, adminByDb, isAdmin, me.siteId(), sessions.size(), userId, activeOnly);
        OffsetDateTime now = OffsetDateTime.now();
        List<SessionResponse> items = sessions.stream()
                .filter(session -> !activeOnly || session.isActive(now))
                .map(this::toResponse)
                .toList();
        return new SessionListResponse(items);
    }

    @Transactional
    public SessionResponse revoke(UUID sessionId, RevokeSessionRequest req, AuthPrincipal me) {
        if (!me.isAdmin()) {
            throw new DomainException(ErrorCode.AUTH_009, "admin only");
        }
        if (!CONFIRM_REVOKE.equals(req.confirmText())) {
            throw new DomainException(ErrorCode.SEC_001, "confirmText must be REVOKE_SESSION");
        }
        LoginSession session = loginSessionRepository.findById(sessionId)
                .orElseThrow(() -> new DomainException(ErrorCode.AUTH_004));
        User user = userRepository.findById(session.getUserId())
                .orElseThrow(() -> new DomainException(ErrorCode.AUTH_001));
        if (!user.getSiteId().equals(me.siteId())) {
            throw new DomainException(ErrorCode.AUTH_009, "session belongs to another site");
        }
        OffsetDateTime now = OffsetDateTime.now();
        session.revoke(now, req.reason() == null ? "ADMIN_REVOKE" : req.reason());
        accessTokenDenylist.revokeUser(session.getUserId(), jwtTokenProvider.refreshTokenExpiresInSeconds());
        return toResponse(session);
    }

    private SessionResponse toResponse(LoginSession session) {
        User user = userRepository.findById(session.getUserId()).orElse(null);
        Device device = session.getDeviceId() == null
                ? null
                : deviceRepository.findById(session.getDeviceId()).orElse(null);
        return new SessionResponse(
                session.getClientSessionId().toString(),
                session.getUserId().toString(),
                user == null ? "" : user.getEmployeeNumber(),
                user == null ? "" : user.getName(),
                user == null ? "" : user.getAuthority().name(),
                device == null ? "operator는 인증이 불필요합니다." : device.getDeviceName(),
                session.getLastSeenAt(),
                session.getExpiresAt(),
                session.getRevokedAt());
    }

    private String randomToken() {
        byte[] bytes = new byte[32];
        SECURE_RANDOM.nextBytes(bytes);
        return Base64.getUrlEncoder().withoutPadding().encodeToString(bytes);
    }

    private String sha256(String value) {
        try {
            MessageDigest digest = MessageDigest.getInstance("SHA-256");
            return Base64.getUrlEncoder().withoutPadding()
                    .encodeToString(digest.digest(value.getBytes(StandardCharsets.UTF_8)));
        } catch (Exception e) {
            throw new DomainException(ErrorCode.SYS_001, "Failed to hash refresh token", e);
        }
    }

    public record RefreshResult(LoginResponse loginResponse, String refreshToken) {}
}
