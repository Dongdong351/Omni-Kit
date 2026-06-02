package com.omnikit.auth.security;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

import com.omnikit.auth.entity.Authority;
import com.omnikit.common.exception.DomainException;
import com.omnikit.common.exception.ErrorCode;
import com.omnikit.device.entity.Device;
import com.omnikit.device.entity.DeviceType;
import com.omnikit.device.repository.DeviceRepository;
import java.time.OffsetDateTime;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.mock.web.MockHttpServletRequest;
import org.springframework.mock.web.MockHttpServletResponse;

class AuthSessionGuardTest {

    private DeviceRepository deviceRepository;
    private AuthSessionGuard guard;

    @BeforeEach
    void setUp() {
        deviceRepository = mock(DeviceRepository.class);
        guard = new AuthSessionGuard(deviceRepository);
    }

    @AfterEach
    void tearDown() {
        AuthContext.clear();
    }

    @Test
    void adminWithoutVerifiedDeviceIsRejectedForProtectedApi() {
        AuthContext.set(principal(Authority.admin, null));

        assertThatThrownBy(() -> preHandle("GET", "/api/v1/robots/1/status"))
                .isInstanceOf(DomainException.class)
                .extracting("errorCode")
                .isEqualTo(ErrorCode.CLIENT_005);
    }

    @Test
    void adminWithApprovedDeviceCanAccessProtectedApi() {
        String credentialId = "credential-admin";
        AuthContext.set(principal(Authority.admin, credentialId));
        when(deviceRepository.findByWebauthnCredentialId(credentialId))
                .thenReturn(Optional.of(device(DeviceType.PC, true, credentialId)));

        assertThat(preHandle("GET", "/api/v1/robots/1/status")).isTrue();
    }

    @Test
    void bootstrapRegistrationPathDoesNotRequireVerifiedDevice() {
        AuthContext.set(principal(Authority.admin, null));

        assertThat(preHandle("POST", "/api/v1/auth/webauthn/registration/options")).isTrue();
    }

    @Test
    void managerWithPendingDeviceIsRejected() {
        String credentialId = "credential-manager";
        AuthContext.set(principal(Authority.manager, credentialId));
        when(deviceRepository.findByWebauthnCredentialId(credentialId))
                .thenReturn(Optional.of(device(DeviceType.PC, false, credentialId)));

        assertThatThrownBy(() -> preHandle("GET", "/api/v1/robots/1/status"))
                .isInstanceOf(DomainException.class)
                .extracting("errorCode")
                .isEqualTo(ErrorCode.CLIENT_005);
    }

    @Test
    void operatorCannotAccessPathsOutsideMobileWhitelist() {
        AuthContext.set(principal(Authority.operator, null));

        assertThatThrownBy(() -> preHandle("GET", "/api/v1/waypoints"))
                .isInstanceOf(DomainException.class)
                .extracting("errorCode")
                .isEqualTo(ErrorCode.MOBILE_002);
    }

    @Test
    void operatorWithMobileDeviceCanStopRobot() {
        String credentialId = "credential-mobile";
        AuthContext.set(principal(Authority.operator, credentialId));
        when(deviceRepository.findByWebauthnCredentialId(credentialId))
                .thenReturn(Optional.of(device(DeviceType.MOBILE, true, credentialId)));

        assertThat(preHandle("POST", "/api/v1/robots/1/stop")).isTrue();
    }

    @Test
    void operatorWithPcDeviceCannotUseMobileApi() {
        String credentialId = "credential-pc";
        AuthContext.set(principal(Authority.operator, credentialId));
        when(deviceRepository.findByWebauthnCredentialId(credentialId))
                .thenReturn(Optional.of(device(DeviceType.PC, true, credentialId)));

        assertThatThrownBy(() -> preHandle("POST", "/api/v1/robots/1/stop"))
                .isInstanceOf(DomainException.class)
                .extracting("errorCode")
                .isEqualTo(ErrorCode.MOBILE_002);
    }

    private boolean preHandle(String method, String path) {
        MockHttpServletRequest request = new MockHttpServletRequest(method, path);
        return guard.preHandle(request, new MockHttpServletResponse(), new Object());
    }

    private AuthPrincipal principal(Authority authority, String credentialId) {
        return new AuthPrincipal(
                UUID.randomUUID(),
                1L,
                "TEST",
                authority,
                "1001",
                "테스트",
                credentialId,
                credentialId == null ? null : "PC",
                List.of(),
                "jti",
                OffsetDateTime.now().minusMinutes(1).toEpochSecond(),
                OffsetDateTime.now().plusMinutes(15).toEpochSecond());
    }

    private Device device(DeviceType type, boolean approved, String credentialId) {
        UUID userId = UUID.randomUUID();
        Device device = Device.builder()
                .deviceId(UUID.randomUUID())
                .siteId(1L)
                .installId("install-" + credentialId)
                .deviceName("테스트 장치")
                .deviceType(type)
                .registeredBy(userId)
                .build();
        device.attachCredential(credentialId, "public-key", 0);
        if (approved) {
            device.approve(userId, OffsetDateTime.now());
        }
        return device;
    }
}
