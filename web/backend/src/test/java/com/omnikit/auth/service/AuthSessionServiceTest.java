package com.omnikit.auth.service;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import com.omnikit.auth.dto.RevokeSessionRequest;
import com.omnikit.auth.dto.SessionResponse;
import com.omnikit.auth.entity.Authority;
import com.omnikit.auth.entity.LoginSession;
import com.omnikit.auth.entity.User;
import com.omnikit.auth.repository.LoginSessionRepository;
import com.omnikit.auth.repository.UserGroupRepository;
import com.omnikit.auth.repository.UserRepository;
import com.omnikit.auth.security.AccessTokenDenylist;
import com.omnikit.auth.security.AuthPrincipal;
import com.omnikit.common.exception.DomainException;
import com.omnikit.common.exception.ErrorCode;
import com.omnikit.common.jwt.JwtTokenProvider;
import com.omnikit.device.entity.Device;
import com.omnikit.device.entity.DeviceType;
import com.omnikit.device.repository.DeviceRepository;
import com.omnikit.site.repository.GroupRepository;
import com.omnikit.site.repository.SiteRepository;
import java.time.OffsetDateTime;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

class AuthSessionServiceTest {

    private LoginSessionRepository loginSessionRepository;
    private UserRepository userRepository;
    private DeviceRepository deviceRepository;
    private AccessTokenDenylist accessTokenDenylist;
    private AuthSessionService service;

    @BeforeEach
    void setUp() {
        loginSessionRepository = mock(LoginSessionRepository.class);
        userRepository = mock(UserRepository.class);
        deviceRepository = mock(DeviceRepository.class);
        accessTokenDenylist = mock(AccessTokenDenylist.class);
        service = new AuthSessionService(
                loginSessionRepository,
                userRepository,
                mock(SiteRepository.class),
                mock(UserGroupRepository.class),
                mock(GroupRepository.class),
                deviceRepository,
                mock(JwtTokenProvider.class),
                accessTokenDenylist);
    }

    @Test
    void adminRevokeImmediatelyInvalidatesTargetUsersExistingAccessTokens() {
        UUID sessionId = UUID.randomUUID();
        UUID targetUserId = UUID.randomUUID();
        UUID deviceId = UUID.randomUUID();
        LoginSession session = session(sessionId, targetUserId, deviceId);
        User target = user(targetUserId, 1L, Authority.manager);
        Device device = device(deviceId, targetUserId, 1L);

        when(loginSessionRepository.findById(sessionId)).thenReturn(Optional.of(session));
        when(userRepository.findById(targetUserId)).thenReturn(Optional.of(target));
        when(deviceRepository.findById(deviceId)).thenReturn(Optional.of(device));

        SessionResponse response = service.revoke(
                sessionId,
                new RevokeSessionRequest("REVOKE_SESSION", "관리자 강제 만료"),
                adminPrincipal(1L));

        assertThat(response.revokedAt()).isNotNull();
        assertThat(session.getRevokedAt()).isNotNull();
        // 단일 세션: admin revoke 시 서비스가 대상 사용자의 모든 토큰을 무효화(revokeUser)
        // 해야 한다. Redis 동작은 통합테스트 영역이므로 여기선 위임 계약만 검증.
        verify(accessTokenDenylist).revokeUser(eq(targetUserId), anyLong());
    }

    @Test
    void nonAdminCannotRevokeSession() {
        assertThatThrownBy(() -> service.revoke(
                UUID.randomUUID(),
                new RevokeSessionRequest("REVOKE_SESSION", "권한 없음"),
                managerPrincipal(1L)))
                .isInstanceOf(DomainException.class)
                .extracting("errorCode")
                .isEqualTo(ErrorCode.AUTH_009);
    }

    @Test
    void adminCannotRevokeAnotherSiteSession() {
        UUID sessionId = UUID.randomUUID();
        UUID targetUserId = UUID.randomUUID();
        UUID deviceId = UUID.randomUUID();
        LoginSession session = session(sessionId, targetUserId, deviceId);
        User target = user(targetUserId, 2L, Authority.manager);

        when(loginSessionRepository.findById(sessionId)).thenReturn(Optional.of(session));
        when(userRepository.findById(targetUserId)).thenReturn(Optional.of(target));

        assertThatThrownBy(() -> service.revoke(
                sessionId,
                new RevokeSessionRequest("REVOKE_SESSION", "다른 사이트"),
                adminPrincipal(1L)))
                .isInstanceOf(DomainException.class)
                .extracting("errorCode")
                .isEqualTo(ErrorCode.AUTH_009);

        assertThat(session.getRevokedAt()).isNull();
    }

    private LoginSession session(UUID sessionId, UUID userId, UUID deviceId) {
        return LoginSession.builder()
                .clientSessionId(sessionId)
                .userId(userId)
                .deviceId(deviceId)
                .sessionTokenHash("hash-" + sessionId)
                .userAgent("JUnit")
                .expiresAt(OffsetDateTime.now().plusDays(1))
                .build();
    }

    private User user(UUID userId, Long siteId, Authority authority) {
        return User.builder()
                .userId(userId)
                .siteId(siteId)
                .employeeNumber("EMP-" + userId.toString().substring(0, 8))
                .name("테스트 사용자")
                .passwordHash("hash")
                .authority(authority)
                .build();
    }

    private Device device(UUID deviceId, UUID userId, Long siteId) {
        return Device.builder()
                .deviceId(deviceId)
                .siteId(siteId)
                .installId("install-" + deviceId)
                .deviceName("테스트 장치")
                .deviceType(DeviceType.PC)
                .registeredBy(userId)
                .build();
    }

    private AuthPrincipal adminPrincipal(Long siteId) {
        return principal(Authority.admin, siteId);
    }

    private AuthPrincipal managerPrincipal(Long siteId) {
        return principal(Authority.manager, siteId);
    }

    private AuthPrincipal principal(Authority authority, Long siteId) {
        return new AuthPrincipal(
                UUID.randomUUID(),
                siteId,
                "TEST",
                authority,
                "ADMIN",
                "관리자",
                null,
                null,
                List.of(),
                "jti",
                OffsetDateTime.now().minusMinutes(1).toEpochSecond(),
                OffsetDateTime.now().plusMinutes(15).toEpochSecond());
    }
}
