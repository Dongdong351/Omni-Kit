package com.omnikit.auth.service;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.omnikit.alert.service.AlertService;
import com.omnikit.auth.entity.Authority;
import com.omnikit.auth.repository.LoginSessionRepository;
import com.omnikit.auth.repository.UserGroupRepository;
import com.omnikit.auth.repository.UserRepository;
import com.omnikit.auth.security.AccessTokenDenylist;
import com.omnikit.auth.security.AuthPrincipal;
import com.omnikit.auth.webauthn.WebAuthnChallengeStore;
import com.omnikit.common.jwt.JwtTokenProvider;
import com.omnikit.device.entity.Device;
import com.omnikit.device.entity.DeviceStatus;
import com.omnikit.device.entity.DeviceType;
import com.omnikit.device.repository.DeviceRepository;
import com.omnikit.site.repository.GroupRepository;
import com.omnikit.site.repository.SiteRepository;
import com.omnikit.websocket.SessionKicker;
import com.yubico.webauthn.RelyingParty;
import java.time.OffsetDateTime;
import java.util.List;
import java.util.UUID;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

class WebAuthnServiceBootstrapTest {

    private DeviceRepository deviceRepository;
    private WebAuthnService service;

    @BeforeEach
    void setUp() {
        deviceRepository = mock(DeviceRepository.class);
        service = new WebAuthnService(
                mock(RelyingParty.class),
                mock(WebAuthnChallengeStore.class),
                mock(ObjectMapper.class),
                deviceRepository,
                mock(SiteRepository.class),
                mock(UserRepository.class),
                mock(UserGroupRepository.class),
                mock(GroupRepository.class),
                mock(LoginSessionRepository.class),
                mock(JwtTokenProvider.class),
                mock(AccessTokenDenylist.class),
                mock(SessionKicker.class),
                mock(AlertService.class));
    }

    @Test
    void adminDeviceIsAutoApprovedWhenSiteHasNoApprovedDevice() {
        UUID adminId = UUID.randomUUID();
        Device device = pendingDevice(adminId, 1L);
        when(deviceRepository.countBySiteIdAndStatus(1L, DeviceStatus.APPROVED)).thenReturn(0L);

        service.applyBootstrapApprovalIfEligible(device, principal(Authority.admin, adminId, 1L));

        assertThat(device.getStatus()).isEqualTo(DeviceStatus.APPROVED);
        assertThat(device.getApprovedBy()).isEqualTo(adminId);
        assertThat(device.getApprovedAt()).isNotNull();
    }

    @Test
    void adminDeviceRemainsPendingWhenApprovedDeviceAlreadyExists() {
        UUID adminId = UUID.randomUUID();
        Device device = pendingDevice(adminId, 1L);
        when(deviceRepository.countBySiteIdAndStatus(1L, DeviceStatus.APPROVED)).thenReturn(1L);

        service.applyBootstrapApprovalIfEligible(device, principal(Authority.admin, adminId, 1L));

        assertThat(device.getStatus()).isEqualTo(DeviceStatus.PENDING);
        assertThat(device.getApprovedBy()).isNull();
    }

    @Test
    void nonAdminDeviceIsNotAutoApprovedEvenWhenSiteHasNoApprovedDevice() {
        UUID managerId = UUID.randomUUID();
        Device device = pendingDevice(managerId, 1L);

        service.applyBootstrapApprovalIfEligible(device, principal(Authority.manager, managerId, 1L));

        assertThat(device.getStatus()).isEqualTo(DeviceStatus.PENDING);
        assertThat(device.getApprovedBy()).isNull();
    }

    private Device pendingDevice(UUID userId, Long siteId) {
        Device device = Device.builder()
                .deviceId(UUID.randomUUID())
                .siteId(siteId)
                .installId("install-" + UUID.randomUUID())
                .deviceName("테스트 장치")
                .deviceType(DeviceType.PC)
                .registeredBy(userId)
                .build();
        device.attachCredential("credential-" + device.getDeviceId(), "public-key", 0);
        return device;
    }

    private AuthPrincipal principal(Authority authority, UUID userId, Long siteId) {
        return new AuthPrincipal(
                userId,
                siteId,
                "TEST",
                authority,
                "1001",
                "테스트",
                null,
                null,
                List.of(),
                "jti",
                OffsetDateTime.now().minusMinutes(1).toEpochSecond(),
                OffsetDateTime.now().plusMinutes(15).toEpochSecond());
    }
}
