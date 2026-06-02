package com.omnikit.device.service;

import com.omnikit.alert.service.AlertService;
import com.omnikit.auth.entity.User;
import com.omnikit.auth.repository.LoginSessionRepository;
import com.omnikit.auth.repository.UserRepository;
import com.omnikit.auth.security.AuthPrincipal;
import com.omnikit.common.exception.DomainException;
import com.omnikit.common.exception.ErrorCode;
import com.omnikit.device.dto.ClientDeviceListResponse;
import com.omnikit.device.dto.ClientDeviceResponse;
import com.omnikit.device.dto.DeviceActionRequest;
import com.omnikit.device.entity.Device;
import com.omnikit.device.entity.DeviceStatus;
import com.omnikit.device.entity.DeviceType;
import com.omnikit.device.repository.DeviceRepository;
import java.time.Duration;
import java.time.OffsetDateTime;
import java.util.Collection;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/** CLIENT-003/004/005/006/011/012/013 — WebAuthn device whitelist management. */
@Service
@RequiredArgsConstructor
@Slf4j
public class ClientDeviceService {

    private static final String CONFIRM_APPROVE = "APPROVE_DEVICE";
    private static final String CONFIRM_BLOCK = "BLOCK_DEVICE";
    private static final String CONFIRM_UNBLOCK = "UNBLOCK_DEVICE";
    private static final String CONFIRM_UNLOCK = "UNLOCK_DEVICE";
    private static final String CONFIRM_REVOKE = "REVOKE_DEVICE";

    private final DeviceRepository deviceRepository;
    private final UserRepository userRepository;
    private final LoginSessionRepository loginSessionRepository;
    private final AlertService alertService;
    private final StringRedisTemplate redisTemplate;

    private static final String REAPPROVAL_COOLDOWN_PREFIX = "reapproval:cooldown:";
    private static final Duration REAPPROVAL_COOLDOWN = Duration.ofSeconds(10);

    /** 로컬 개발용 우회 — AuthSessionGuard 와 동일한 플래그. true 면 device 미존재 시 CLIENT_001 만 던져 frontend 가 null 처리 가능. */
    @Value("${omnikit.security.dev-skip-device-check:false}")
    private boolean devSkipDeviceCheck;

    @Transactional(readOnly = true)
    public ClientDeviceResponse current(AuthPrincipal me) {
        // 정상 흐름: 현재 세션의 WebAuthn credential 로 device 찾기.
        if (me.webauthnCredentialId() != null && !me.webauthnCredentialId().isBlank()) {
            Device device = deviceRepository.findByWebauthnCredentialId(me.webauthnCredentialId())
                    .orElseThrow(() -> new DomainException(ErrorCode.CLIENT_001));
            requireSameSite(device, me);
            return toResponse(device, usersById(List.of(device)));
        }
        // 승인 대기 화면은 아직 WebAuthn 토큰이 없으므로, 본인이 등록한 장치 상태만 조회할 수 있게 한다.
        Device latestRegistered = deviceRepository.findFirstByRegisteredByAndSiteIdOrderByCreatedAtDesc(
                        me.userId(), me.siteId())
                .orElse(null);
        if (latestRegistered != null) {
            return toResponse(latestRegistered, usersById(List.of(latestRegistered)));
        }
        // operator 는 장치 없이 모바일 사용 가능 정책이므로, 등록 장치가 없으면 정상적으로 null 을 반환한다.
        if (me.isOperator()) {
            return null;
        }
        // 부트스트랩 — 첫 admin 이 사이트에 APPROVED device 가 0개일 때 본인이 방금 등록한 device 조회 허용.
        // (AuthSessionGuard 도 동일 조건에서 path 를 허용하므로 여기까지 도달함.)
        if (me.isAdmin() && deviceRepository.countBySiteIdAndStatus(me.siteId(), DeviceStatus.APPROVED) == 0) {
            Device latest = deviceRepository.findFirstByRegisteredByAndSiteIdOrderByCreatedAtDesc(me.userId(), me.siteId())
                    .orElseThrow(() -> new DomainException(ErrorCode.CLIENT_001));
            return toResponse(latest, usersById(List.of(latest)));
        }
        if (devSkipDeviceCheck) {
            // dev mode: WebAuthn 없이 로그인 — 사이트 내 APPROVED device 첫 번째를 반환해 기기 검증 우회.
            List<Device> approved = deviceRepository.findAllBySiteIdAndStatusOrderByCreatedAtDesc(
                    me.siteId(), DeviceStatus.APPROVED);
            if (!approved.isEmpty()) {
                Device dev = approved.get(0);
                return toResponse(dev, usersById(List.of(dev)));
            }
            throw new DomainException(ErrorCode.CLIENT_001);
        }
        throw new DomainException(ErrorCode.CLIENT_005, "WebAuthn-authenticated session required");
    }

    @Transactional(readOnly = true)
    public ClientDeviceListResponse list(AuthPrincipal me, String status, String deviceType) {
        requireAdmin(me);
        DeviceStatus parsedStatus = parseStatus(status);
        DeviceType parsedType = parseDeviceType(deviceType);

        List<Device> devices;
        if (parsedStatus != null && parsedType != null) {
            devices = deviceRepository.findAllBySiteIdAndStatusAndDeviceTypeOrderByCreatedAtDesc(
                    me.siteId(), parsedStatus, parsedType);
        } else if (parsedStatus != null) {
            devices = deviceRepository.findAllBySiteIdAndStatusOrderByCreatedAtDesc(me.siteId(), parsedStatus);
        } else if (parsedType != null) {
            devices = deviceRepository.findAllBySiteIdAndDeviceTypeOrderByCreatedAtDesc(me.siteId(), parsedType);
        } else {
            devices = deviceRepository.findAllBySiteIdOrderByCreatedAtDesc(me.siteId());
        }

        Map<UUID, User> users = usersById(devices);
        return new ClientDeviceListResponse(devices.stream()
                .map(d -> toResponse(d, users))
                .toList());
    }

    @Transactional
    public ClientDeviceResponse approve(UUID deviceId, DeviceActionRequest req, AuthPrincipal me) {
        requireAdmin(me);
        requireConfirm(req.confirmText(), CONFIRM_APPROVE);

        Device device = findSiteDevice(deviceId, me);
        device.approve(me.userId(), OffsetDateTime.now());

        // TODO: user_log INSERT (log_type='DEVICE', title='APPROVE', severity='INFO')
        log.info("CLIENT-011 approve deviceId={} siteId={} by={}", deviceId, me.siteId(), me.userId());
        return toResponse(device, usersById(List.of(device)));
    }

    @Transactional
    public ClientDeviceResponse block(UUID deviceId, DeviceActionRequest req, AuthPrincipal me) {
        requireAdmin(me);
        requireConfirm(req.confirmText(), CONFIRM_BLOCK);

        Device device = findSiteDevice(deviceId, me);
        ensureNotLastApprovedDevice(device);
        device.block(me.userId(), OffsetDateTime.now());

        // TODO: user_log INSERT (log_type='DEVICE', title='BLOCK', severity='WARN')
        log.info("CLIENT-005 block deviceId={} siteId={} by={}", deviceId, me.siteId(), me.userId());
        return toResponse(device, usersById(List.of(device)));
    }

    @Transactional
    public ClientDeviceResponse unblock(UUID deviceId, DeviceActionRequest req, AuthPrincipal me) {
        requireAdmin(me);
        requireConfirm(req.confirmText(), CONFIRM_UNBLOCK);

        Device device = findSiteDevice(deviceId, me);
        device.unblock(OffsetDateTime.now(), me.userId());

        // TODO: user_log INSERT (log_type='DEVICE', title='UNBLOCK', severity='INFO')
        log.info("CLIENT-006 unblock deviceId={} siteId={} by={}", deviceId, me.siteId(), me.userId());
        return toResponse(device, usersById(List.of(device)));
    }

    @Transactional
    public ClientDeviceResponse clearLockout(UUID deviceId, DeviceActionRequest req, AuthPrincipal me) {
        requireAdmin(me);
        requireConfirm(req.confirmText(), CONFIRM_UNLOCK);

        Device device = findSiteDevice(deviceId, me);
        if (!device.isLocked(OffsetDateTime.now())) {
            throw new DomainException(ErrorCode.CLIENT_007);
        }
        device.clearFailedAttempts();

        // TODO: user_log INSERT (log_type='DEVICE', title='UNLOCK', severity='WARN')
        log.info("CLIENT-012 unlock deviceId={} siteId={} by={}", deviceId, me.siteId(), me.userId());
        return toResponse(device, usersById(List.of(device)));
    }

    @Transactional
    public ClientDeviceResponse revoke(UUID deviceId, DeviceActionRequest req, AuthPrincipal me) {
        requireAdmin(me);
        requireConfirm(req.confirmText(), CONFIRM_REVOKE);

        Device device = findSiteDevice(deviceId, me);
        ensureNotLastApprovedDevice(device);
        device.revoke();

        // TODO: user_log INSERT (log_type='DEVICE', title='REVOKE', severity='WARN')
        log.info("CLIENT-013 revoke deviceId={} siteId={} by={}", deviceId, me.siteId(), me.userId());
        return toResponse(device, usersById(List.of(device)));
    }

    /**
     * 사용자가 자신의 REVOKED 기기에 대해 재승인을 요청한다.
     * status: REVOKED → REVOKED_PENDING_REAPPROVAL.
     * 호출 즉시 같은 site 의 admin 들에게 알림 발송 (DEVICE_REGISTRATION 재사용, 제목/본문에 "재인증" 명시).
     * admin 의 approve() 호출 시 APPROVED 로 복귀하고 approvedAt 이 갱신됨.
     * message: admin 에게 전달할 사유 (선택, 최대 500자). alert.content 끝에 합쳐 표시.
     */
    @Transactional
    public ClientDeviceResponse requestReapproval(UUID deviceId, String message, AuthPrincipal me) {
        Device device = deviceRepository.findById(deviceId)
                .orElseThrow(() -> new DomainException(ErrorCode.CLIENT_001));
        if (!device.getSiteId().equals(me.siteId())) {
            throw new DomainException(ErrorCode.CLIENT_005, "다른 사업장의 기기는 요청 불가");
        }
        if (!device.getRegisteredBy().equals(me.userId())) {
            throw new DomainException(ErrorCode.AUTH_009, "본인이 등록한 기기만 재승인 요청 가능");
        }

        // 10초 쿨다운 — Redis TTL 키로 alert spam 방지. 빈 키면 첫 호출, 존재하면 거부.
        String cooldownKey = REAPPROVAL_COOLDOWN_PREFIX + deviceId;
        Boolean acquired = redisTemplate.opsForValue()
                .setIfAbsent(cooldownKey, "1", REAPPROVAL_COOLDOWN);
        if (!Boolean.TRUE.equals(acquired)) {
            Long ttl = redisTemplate.getExpire(cooldownKey);
            long remaining = ttl == null ? REAPPROVAL_COOLDOWN.getSeconds() : Math.max(1, ttl);
            throw new DomainException(ErrorCode.SYS_003,
                    "재요청은 " + remaining + "초 후 다시 시도해주세요.");
        }

        boolean isResend = device.getStatus() == DeviceStatus.REVOKED_PENDING_REAPPROVAL;
        device.requestReapproval();  // REVOKED → PENDING_REAPPROVAL, 또는 이미 PENDING_REAPPROVAL 이면 no-op

        User registrant = userRepository.findById(me.userId())
                .orElseThrow(() -> new DomainException(ErrorCode.AUTH_001));
        // 매 호출마다 새 알림 발사 — 사용자가 메시지를 수정해 다시 보낼 수 있음.
        alertService.notifyAdminsOfReapproval(device, registrant, message);

        log.info("CLIENT-014 request-reapproval deviceId={} siteId={} by={} resend={}",
                deviceId, me.siteId(), me.userId(), isResend);
        return toResponse(device, usersById(List.of(device)));
    }

    private Device findSiteDevice(UUID deviceId, AuthPrincipal me) {
        Device device = deviceRepository.findById(deviceId)
                .orElseThrow(() -> new DomainException(ErrorCode.CLIENT_001));
        requireSameSite(device, me);
        return device;
    }

    private void ensureNotLastApprovedDevice(Device device) {
        if (device.getStatus() == DeviceStatus.APPROVED
                && deviceRepository.countBySiteIdAndStatus(device.getSiteId(), DeviceStatus.APPROVED) <= 1) {
            throw new DomainException(ErrorCode.CLIENT_008);
        }
    }

    private ClientDeviceResponse toResponse(Device device, Map<UUID, User> users) {
        return new ClientDeviceResponse(
                device.getDeviceId().toString(),
                device.getSiteId().toString(),
                device.getStatus().name(),
                device.getDeviceType().name(),
                device.getDeviceName(),
                null,
                null,
                null,
                shortId(device.getInstallId()),
                shortId(device.getWebauthnCredentialId()),
                userRef(users.get(device.getRegisteredBy())),
                userRef(users.get(device.getApprovedBy())),
                device.getApprovedAt(),
                userRef(users.get(device.getBlockedBy())),
                device.getBlockedAt(),
                device.getSignatureCount(),
                device.getFailedAttemptCount(),
                device.getFirstFailedAttemptAt(),
                loginSessionRepository.findMaxLastSeenAtByDeviceId(device.getDeviceId()),
                device.getCreatedAt(),
                device.getUpdatedAt());
    }

    private Map<UUID, User> usersById(Collection<Device> devices) {
        Map<UUID, User> users = new HashMap<>();
        List<UUID> ids = devices.stream()
                .flatMap(d -> java.util.stream.Stream.of(d.getRegisteredBy(), d.getApprovedBy(), d.getBlockedBy()))
                .filter(java.util.Objects::nonNull)
                .distinct()
                .toList();
        if (ids.isEmpty()) {
            return users;
        }
        for (User user : userRepository.findAllById(ids)) {
            users.put(user.getUserId(), user);
        }
        return users;
    }

    private ClientDeviceResponse.UserRef userRef(User user) {
        if (user == null) {
            return null;
        }
        return new ClientDeviceResponse.UserRef(
                user.getUserId().toString(),
                user.getEmployeeNumber(),
                user.getName());
    }

    private String shortId(String value) {
        if (value == null || value.isBlank()) {
            return null;
        }
        return value.length() <= 8 ? value : value.substring(0, 8);
    }

    private void requireSameSite(Device device, AuthPrincipal me) {
        if (!device.getSiteId().equals(me.siteId())) {
            throw new DomainException(ErrorCode.CLIENT_001);
        }
    }

    private void requireAdmin(AuthPrincipal me) {
        if (!me.isAdmin()) {
            throw new DomainException(ErrorCode.AUTH_009, "admin only");
        }
    }

    private void requireConfirm(String actual, String expected) {
        if (!expected.equals(actual)) {
            throw new DomainException(ErrorCode.SEC_001, "confirmText must be " + expected);
        }
    }

    private DeviceStatus parseStatus(String value) {
        if (value == null || value.isBlank()) {
            return null;
        }
        try {
            return DeviceStatus.valueOf(value);
        } catch (IllegalArgumentException e) {
            throw new DomainException(ErrorCode.SYS_003, "invalid status: " + value);
        }
    }

    private DeviceType parseDeviceType(String value) {
        if (value == null || value.isBlank()) {
            return null;
        }
        try {
            return DeviceType.valueOf(value);
        } catch (IllegalArgumentException e) {
            throw new DomainException(ErrorCode.SYS_003, "invalid deviceType: " + value);
        }
    }
}
