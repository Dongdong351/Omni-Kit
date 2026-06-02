package com.omnikit.alert.service;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;

import com.omnikit.alert.entity.Alert;
import com.omnikit.alert.entity.AlertReceiver;
import com.omnikit.alert.repository.AlertReceiverRepository;
import com.omnikit.alert.repository.AlertRepository;
import com.omnikit.auth.entity.Authority;
import com.omnikit.auth.entity.User;
import com.omnikit.auth.entity.UserStatus;
import com.omnikit.auth.repository.UserGroupRepository;
import com.omnikit.auth.repository.UserRepository;
import com.omnikit.device.entity.Device;
import com.omnikit.device.entity.DeviceType;
import com.omnikit.site.repository.GroupRepository;
import com.omnikit.websocket.dto.AlertEvent;
import com.omnikit.websocket.handler.AlertWsHandler;
import java.time.OffsetDateTime;
import java.util.ArrayList;
import java.util.List;
import java.util.Set;
import java.util.UUID;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import org.springframework.data.redis.core.StringRedisTemplate;

class AlertServiceTest {

    private AlertRepository alertRepository;
    private AlertReceiverRepository alertReceiverRepository;
    private UserRepository userRepository;
    private AlertWsHandler alertWsHandler;
    private AlertService service;

    @BeforeEach
    void setUp() {
        alertRepository = mock(AlertRepository.class);
        alertReceiverRepository = mock(AlertReceiverRepository.class);
        userRepository = mock(UserRepository.class);
        alertWsHandler = mock(AlertWsHandler.class);
        service = new AlertService(
                alertRepository,
                alertReceiverRepository,
                userRepository,
                mock(UserGroupRepository.class),
                mock(GroupRepository.class),
                alertWsHandler,
                mock(StringRedisTemplate.class));
    }

    @Test
    void pendingDeviceRegistrationNotifiesAllActiveSiteAdmins() {
        UUID registrantId = UUID.randomUUID();
        UUID adminA = UUID.randomUUID();
        UUID adminB = UUID.randomUUID();
        User registrant = user(registrantId, 1L, Authority.manager, "2001", "매니저");
        List<User> admins = List.of(
                user(adminA, 1L, Authority.admin, "1001", "관리자A"),
                user(adminB, 1L, Authority.admin, "1002", "관리자B"));
        Device device = pendingDevice(registrantId, 1L);

        when(userRepository.findAllBySiteIdAndAuthorityAndStatus(1L, Authority.admin, UserStatus.ACTIVE))
                .thenReturn(admins);
        when(alertRepository.findMaxAlertId()).thenReturn(10L);
        when(alertRepository.save(any(Alert.class))).thenAnswer(invocation -> invocation.getArgument(0));
        when(alertReceiverRepository.findMaxAlertReceiverId()).thenReturn(20L);

        service.notifyAdminsOfPendingDevice(device, registrant, null);

        ArgumentCaptor<Alert> alertCaptor = ArgumentCaptor.forClass(Alert.class);
        verify(alertRepository).save(alertCaptor.capture());
        Alert alert = alertCaptor.getValue();
        assertThat(alert.getAlertId()).isEqualTo(11L);
        assertThat(alert.getSenderId()).isEqualTo(registrantId.toString());
        assertThat(alert.getAlertType()).isEqualTo("DEVICE_REGISTRATION");
        assertThat(alert.getSeverity()).isEqualTo("WARN");
        assertThat(alert.getContent()).contains("매니저(2001)님", "PC 기기", "승인 대기");

        @SuppressWarnings({ "rawtypes", "unchecked" })
        ArgumentCaptor<Iterable<AlertReceiver>> receiversCaptor = ArgumentCaptor.forClass((Class) Iterable.class);
        verify(alertReceiverRepository).saveAll(receiversCaptor.capture());
        List<AlertReceiver> receivers = new ArrayList<>();
        receiversCaptor.getValue().forEach(receivers::add);
        assertThat(receivers).hasSize(2);
        assertThat(receivers).extracting(AlertReceiver::getUserId).containsExactly(adminA, adminB);

        verify(alertWsHandler).publish(eq(Set.of(adminA, adminB)), any(AlertEvent.class));
    }

    @Test
    void approvedDeviceRegistrationDoesNotNotifyAdmins() {
        UUID adminId = UUID.randomUUID();
        Device device = pendingDevice(adminId, 1L);
        device.approve(adminId, OffsetDateTime.now());

        service.notifyAdminsOfPendingDevice(device, user(adminId, 1L, Authority.admin, "1001", "관리자"), null);

        verifyNoInteractions(alertRepository);
        verifyNoInteractions(alertReceiverRepository);
        verifyNoInteractions(alertWsHandler);
    }

    @Test
    void noActiveAdminSkipsNotificationWithoutError() {
        UUID registrantId = UUID.randomUUID();
        User registrant = user(registrantId, 1L, Authority.manager, "2001", "매니저");
        when(userRepository.findAllBySiteIdAndAuthorityAndStatus(1L, Authority.admin, UserStatus.ACTIVE))
                .thenReturn(List.of());

        service.notifyAdminsOfPendingDevice(pendingDevice(registrantId, 1L), registrant, null);

        verify(alertRepository, never()).save(any());
        verify(alertReceiverRepository, never()).saveAll(any());
        verifyNoInteractions(alertWsHandler);
    }

    private User user(UUID userId, Long siteId, Authority authority, String employeeNumber, String name) {
        return User.builder()
                .userId(userId)
                .siteId(siteId)
                .employeeNumber(employeeNumber)
                .name(name)
                .passwordHash("hash")
                .authority(authority)
                .status(UserStatus.ACTIVE)
                .build();
    }

    private Device pendingDevice(UUID userId, Long siteId) {
        Device device = Device.builder()
                .deviceId(UUID.randomUUID())
                .siteId(siteId)
                .installId("install-" + UUID.randomUUID())
                .deviceName("테스트 PC")
                .deviceType(DeviceType.PC)
                .registeredBy(userId)
                .build();
        device.attachCredential("credential-" + device.getDeviceId(), "public-key", 0);
        return device;
    }
}
