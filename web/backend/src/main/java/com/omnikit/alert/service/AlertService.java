package com.omnikit.alert.service;

import com.omnikit.alert.dto.AlertListResponse;
import com.omnikit.alert.dto.AlertResponse;
import com.omnikit.alert.dto.AnnouncementRequest;
import com.omnikit.alert.entity.Alert;
import com.omnikit.alert.entity.AlertReceiver;
import com.omnikit.alert.repository.AlertReceiverRepository;
import com.omnikit.alert.repository.AlertRepository;
import com.omnikit.auth.entity.Authority;
import com.omnikit.auth.entity.User;
import com.omnikit.auth.entity.UserGroup;
import com.omnikit.auth.entity.UserStatus;
import com.omnikit.auth.repository.UserGroupRepository;
import com.omnikit.auth.repository.UserRepository;
import com.omnikit.auth.security.AuthPrincipal;
import com.omnikit.common.exception.DomainException;
import com.omnikit.common.exception.ErrorCode;
import com.omnikit.device.entity.Device;
import com.omnikit.device.entity.DeviceStatus;
import com.omnikit.site.repository.GroupRepository;
import com.omnikit.websocket.dto.AlertEvent;
import com.omnikit.websocket.handler.AlertWsHandler;
import java.time.Duration;
import java.time.OffsetDateTime;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Objects;
import java.util.Set;
import java.util.UUID;
import java.util.regex.Pattern;
import java.util.stream.Collectors;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.data.domain.PageRequest;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
@RequiredArgsConstructor
@Slf4j
public class AlertService {

    private static final String ANNOUNCEMENT = "ANNOUNCEMENT";
    private static final String DEVICE_REGISTRATION = "DEVICE_REGISTRATION";
    private static final Duration ANNOUNCEMENT_IDEMPOTENCY_TTL = Duration.ofHours(24);
    private static final Pattern DANGEROUS_CONTENT =
            Pattern.compile("(?i)<\\s*script|<\\s*iframe|javascript\\s*:|\\son[a-z]+\\s*=");

    private final AlertRepository alertRepository;
    private final AlertReceiverRepository alertReceiverRepository;
    private final UserRepository userRepository;
    private final UserGroupRepository userGroupRepository;
    private final GroupRepository groupRepository;
    private final AlertWsHandler alertWsHandler;
    private final StringRedisTemplate redisTemplate;

    @Transactional
    public void notifyAdminsOfPendingDevice(Device device, User registeredBy, String userMessage) {
        if (device.getStatus() != DeviceStatus.PENDING) {
            return;
        }
        List<User> admins = userRepository.findAllBySiteIdAndAuthorityAndStatus(
                device.getSiteId(), Authority.admin, UserStatus.ACTIVE);
        if (admins.isEmpty()) {
            log.warn("DEVICE_REGISTRATION alert skipped — no active admin in site={}", device.getSiteId());
            return;
        }

        Long alertId = nextAlertId();
        String title = "하드웨어 인증 요청";
        String systemContent = String.format(
                "%s(%s)님이 %s 기기 '%s' 등록을 요청합니다. 승인 대기 중.",
                registeredBy.getName(),
                registeredBy.getEmployeeNumber(),
                device.getDeviceType().name(),
                device.getDeviceName());
        String content = appendUserMessage(systemContent, userMessage);
        Alert alert = alertRepository.save(new Alert(
                alertId,
                registeredBy.getUserId().toString(),
                DEVICE_REGISTRATION,
                "WARN",
                title,
                content));

        alertReceiverRepository.lockAlertReceiverTable();
        long nextReceiverId = alertReceiverRepository.findMaxAlertReceiverId() + 1;
        List<AlertReceiver> receivers = new ArrayList<>();
        for (User admin : admins) {
            receivers.add(new AlertReceiver(nextReceiverId++, alertId, admin.getUserId()));
        }
        alertReceiverRepository.saveAll(receivers);

        Set<UUID> receiverIds = admins.stream().map(User::getUserId).collect(Collectors.toSet());
        alertWsHandler.publish(receiverIds, new AlertEvent(
                alertId,
                registeredBy.getUserId().toString(),
                registeredBy.getName(),
                DEVICE_REGISTRATION,
                "WARN",
                title,
                content,
                null,
                null,
                device.getSiteId(),
                null,
                null,
                null,
                null,
                null,
                alert.getCreatedAt()));

        log.info("DEVICE_REGISTRATION alert alertId={} site={} adminCount={} deviceId={}",
                alertId, device.getSiteId(), admins.size(), device.getDeviceId());
    }

    /**
     * 폐기(REVOKED) 후 사용자가 재로그인 시 동일 기기로 재승인을 요청했을 때.
     * alertType 은 DEVICE_REGISTRATION 재사용(프런트 PriorityAlertModal 분기와 동일 라우팅).
     * 제목/본문에서 "재승인" 임을 명확히 한다.
     */
    @Transactional
    public void notifyAdminsOfReapproval(Device device, User registeredBy, String userMessage) {
        if (device.getStatus() != DeviceStatus.REVOKED_PENDING_REAPPROVAL) {
            return;
        }
        List<User> admins = userRepository.findAllBySiteIdAndAuthorityAndStatus(
                device.getSiteId(), Authority.admin, UserStatus.ACTIVE);
        if (admins.isEmpty()) {
            log.warn("DEVICE_REAPPROVAL alert skipped — no active admin in site={}", device.getSiteId());
            return;
        }

        Long alertId = nextAlertId();
        String title = "하드웨어 재인증 요청";
        String systemContent = String.format(
                "%s(%s)님이 폐기된 %s 기기 '%s' 의 재인증을 요청합니다. 승인 처리 후 사용자가 다시 로그인할 수 있습니다.",
                registeredBy.getName(),
                registeredBy.getEmployeeNumber(),
                device.getDeviceType().name(),
                device.getDeviceName());
        String content = appendUserMessage(systemContent, userMessage);
        Alert alert = alertRepository.save(new Alert(
                alertId,
                registeredBy.getUserId().toString(),
                DEVICE_REGISTRATION,
                "WARN",
                title,
                content));

        alertReceiverRepository.lockAlertReceiverTable();
        long nextReceiverId = alertReceiverRepository.findMaxAlertReceiverId() + 1;
        List<AlertReceiver> receivers = new ArrayList<>();
        for (User admin : admins) {
            receivers.add(new AlertReceiver(nextReceiverId++, alertId, admin.getUserId()));
        }
        alertReceiverRepository.saveAll(receivers);

        Set<UUID> receiverIds = admins.stream().map(User::getUserId).collect(Collectors.toSet());
        alertWsHandler.publish(receiverIds, new AlertEvent(
                alertId,
                registeredBy.getUserId().toString(),
                registeredBy.getName(),
                DEVICE_REGISTRATION,
                "WARN",
                title,
                content,
                null,
                null,
                device.getSiteId(),
                null,
                null,
                null,
                null,
                null,
                alert.getCreatedAt()));

        log.info("DEVICE_REAPPROVAL alert alertId={} site={} adminCount={} deviceId={}",
                alertId, device.getSiteId(), admins.size(), device.getDeviceId());
    }

    /**
     * 시스템 메시지 + 사용자 메시지 합치기.
     * userMessage 가 null / 공백이면 시스템 메시지만 반환.
     * 메시지가 있으면 "\n\n" 으로 구분해서 append. trim 적용.
     */
    private String appendUserMessage(String systemMessage, String userMessage) {
        if (userMessage == null) return systemMessage;
        String trimmed = userMessage.trim();
        if (trimmed.isEmpty()) return systemMessage;
        return systemMessage + "\n\n" + trimmed;
    }

    @Transactional(readOnly = true)
    public AlertListResponse myAlerts(AuthPrincipal me, String alertType, String isRead, Integer limit) {
        int max = Math.max(1, Math.min(limit == null ? 50 : limit, 100));
        Boolean readFilter = parseRead(isRead);
        String normalizedAlertType = normalizeAlertType(alertType);

        List<AlertReceiver> receivers = alertReceiverRepository.findFilteredByUserId(
                me.userId(), normalizedAlertType, readFilter, PageRequest.of(0, max));
        if (receivers.isEmpty()) {
            return new AlertListResponse(List.of());
        }

        Map<Long, Alert> alerts = alertRepository.findAllByAlertIdIn(
                        receivers.stream().map(AlertReceiver::getAlertId).toList())
                .stream()
                .collect(Collectors.toMap(Alert::getAlertId, a -> a));

        Map<String, User> senders = senderUsers(alerts.values().stream().map(Alert::getSenderId).toList());
        List<AlertResponse> items = receivers.stream()
                .map(receiver -> {
                    Alert alert = alerts.get(receiver.getAlertId());
                    if (alert == null) {
                        return null;
                    }
                    return toResponse(alert, receiver, senders.get(alert.getSenderId()));
                })
                .filter(Objects::nonNull)
                .toList();
        return new AlertListResponse(items);
    }

    @Transactional
    public AlertResponse ack(Long alertId, AuthPrincipal me) {
        AlertReceiver receiver = alertReceiverRepository.findByAlertIdAndUserId(alertId, me.userId())
                .orElseThrow(() -> new DomainException(ErrorCode.ALERT_001));
        receiver.markRead(OffsetDateTime.now());

        Alert alert = alertRepository.findById(alertId)
                .orElseThrow(() -> new DomainException(ErrorCode.ALERT_001));
        User sender = senderUsers(List.of(alert.getSenderId())).get(alert.getSenderId());
        return toResponse(alert, receiver, sender);
    }

    @Transactional
    public AlertResponse sendAnnouncement(Long siteId, AnnouncementRequest req,
                                          String idempotencyKey, AuthPrincipal me) {
        requireSameSite(siteId, me);
        if (idempotencyKey == null || idempotencyKey.isBlank()) {
            throw new DomainException(ErrorCode.SEC_002);
        }
        acquireAnnouncementIdempotency(me.userId(), idempotencyKey);
        if (me.isOperator()) {
            throw new DomainException(ErrorCode.ANNOUNCEMENT_001);
        }
        validateAnnouncement(req);

        List<User> recipients = resolveRecipients(siteId, req, me);
        if (recipients.isEmpty()) {
            throw new DomainException(ErrorCode.ANNOUNCEMENT_002, "No announcement recipients");
        }

        Long alertId = nextAlertId();
        Alert alert = alertRepository.save(new Alert(
                alertId,
                me.userId().toString(),
                ANNOUNCEMENT,
                normalizeSeverity(req.severity()),
                req.title().trim(),
                req.content().trim()));

        alertReceiverRepository.lockAlertReceiverTable();
        long nextReceiverId = alertReceiverRepository.findMaxAlertReceiverId() + 1;
        List<AlertReceiver> receivers = new ArrayList<>();
        for (User recipient : recipients) {
            receivers.add(new AlertReceiver(nextReceiverId++, alertId, recipient.getUserId()));
        }
        alertReceiverRepository.saveAll(receivers);

        AlertResponse response = toResponse(alert, null,
                userRepository.findById(me.userId()).orElse(null),
                recipients.size());
        Set<UUID> receiverIds = recipients.stream().map(User::getUserId).collect(Collectors.toSet());
        alertWsHandler.publish(receiverIds, new AlertEvent(
                alertId, me.userId().toString(), me.name(), ANNOUNCEMENT,
                normalizeSeverity(req.severity()), req.title().trim(), req.content().trim(),
                null, null, siteId, null, null, null, null, null, alert.getCreatedAt()));

        // TODO: user_log INSERT (log_type='AUDIT', title='ANNOUNCEMENT_SEND', severity=...)
        log.info("ALERT-003 announcement alertId={} siteId={} by={} recipients={}",
                alertId, siteId, me.userId(), recipients.size());
        return response;
    }

    @Transactional(readOnly = true)
    public AlertListResponse sentAnnouncements(Long siteId, AuthPrincipal me, Integer limit) {
        requireSameSite(siteId, me);
        if (me.isOperator()) {
            throw new DomainException(ErrorCode.ANNOUNCEMENT_001);
        }
        int max = Math.max(1, Math.min(limit == null ? 50 : limit, 100));
        User sender = userRepository.findById(me.userId()).orElse(null);
        List<AlertResponse> items = alertRepository
                .findTop50BySenderIdAndAlertTypeOrderByCreatedAtDesc(me.userId().toString(), ANNOUNCEMENT)
                .stream()
                .limit(max)
                .map(alert -> toResponse(alert, null, sender, alertRepository.countReceivers(alert.getAlertId())))
                .toList();
        return new AlertListResponse(items);
    }

    private List<User> resolveRecipients(Long siteId, AnnouncementRequest req, AuthPrincipal me) {
        List<String> userIds = nonNull(req.targetUserIds());
        List<String> groupIds = nonNull(req.targetGroupIds());

        // 둘 다 지정되면 합집합 + dedup. 한 쪽만 있어도 동일한 코드 경로.
        // (기존 XOR 제약 제거 — 2026-05-15. 모바일/데스크톱에서 "그룹 다중 + 개인 다중" 혼합 발송 허용.)
        if (!userIds.isEmpty() || !groupIds.isEmpty()) {
            Map<UUID, User> resolved = new LinkedHashMap<>();

            if (!groupIds.isEmpty()) {
                List<Long> resolvedGroupIds = new ArrayList<>();
                for (String rawGroupId : groupIds) {
                    if (rawGroupId == null || rawGroupId.isBlank()) continue;
                    Long groupId;
                    try {
                        groupId = Long.parseLong(rawGroupId.trim());
                    } catch (NumberFormatException e) {
                        throw new DomainException(ErrorCode.SITE_008, "invalid targetGroupId: " + rawGroupId);
                    }
                    groupRepository.findByGroupIdAndSiteId(groupId, siteId)
                            .orElseThrow(() -> new DomainException(ErrorCode.SITE_008));
                    if (me.isManager() && !me.groups().contains(groupId)) {
                        throw new DomainException(ErrorCode.ANNOUNCEMENT_005);
                    }
                    resolvedGroupIds.add(groupId);
                }
                if (!resolvedGroupIds.isEmpty()) {
                    for (User user : activeUsersInGroups(siteId, resolvedGroupIds, me.isManager())) {
                        resolved.put(user.getUserId(), user);
                    }
                } else if (userIds.isEmpty()) {
                    throw new DomainException(ErrorCode.SITE_008, "No valid targetGroupIds");
                }
            }

            if (!userIds.isEmpty()) {
                for (String rawUserId : userIds) {
                    if (rawUserId == null || rawUserId.isBlank()) continue;
                    UUID userId;
                    try {
                        userId = UUID.fromString(rawUserId.trim());
                    } catch (IllegalArgumentException e) {
                        throw new DomainException(ErrorCode.ANNOUNCEMENT_002, "invalid targetUserId: " + rawUserId);
                    }
                    User target = userRepository.findById(userId)
                            .orElseThrow(() -> new DomainException(ErrorCode.ANNOUNCEMENT_002));
                    if (!target.getSiteId().equals(siteId) || target.getStatus() != UserStatus.ACTIVE) {
                        throw new DomainException(ErrorCode.ANNOUNCEMENT_002);
                    }
                    if (me.isManager() && !isManagerAllowedTarget(target, me)) {
                        throw new DomainException(ErrorCode.ANNOUNCEMENT_005);
                    }
                    resolved.put(target.getUserId(), target);
                }
            }

            if (resolved.isEmpty()) {
                throw new DomainException(ErrorCode.ANNOUNCEMENT_002, "No valid targets");
            }
            return List.copyOf(resolved.values());
        }

        if (me.isManager()) {
            if (me.groups().isEmpty()) {
                throw new DomainException(ErrorCode.ANNOUNCEMENT_005);
            }
            return activeUsersInGroups(siteId, me.groups(), true);
        }
        return userRepository.findAllBySiteId(siteId).stream()
                .filter(user -> user.getStatus() == UserStatus.ACTIVE)
                .toList();
    }

    private static <T> List<T> nonNull(List<T> list) {
        return list == null ? List.of() : list;
    }

    private List<User> activeUsersInGroups(Long siteId, List<Long> groupIds, boolean operatorOnly) {
        List<UUID> userIds = groupIds.stream()
                .flatMap(groupId -> userGroupRepository.findAllByGroupId(groupId).stream())
                .map(UserGroup::getUserId)
                .distinct()
                .toList();
        Map<UUID, User> users = new LinkedHashMap<>();
        for (User user : userRepository.findAllById(userIds)) {
            if (user.getSiteId().equals(siteId)
                    && user.getStatus() == UserStatus.ACTIVE
                    && (!operatorOnly || user.getAuthority() == Authority.operator)) {
                users.put(user.getUserId(), user);
            }
        }
        return List.copyOf(users.values());
    }

    private void acquireAnnouncementIdempotency(UUID userId, String idempotencyKey) {
        String key = "idemp:alert:announcement:" + userId + ":" + idempotencyKey.trim();
        Boolean acquired = redisTemplate.opsForValue()
                .setIfAbsent(key, "1", ANNOUNCEMENT_IDEMPOTENCY_TTL);
        if (Boolean.FALSE.equals(acquired)) {
            throw new DomainException(ErrorCode.ANNOUNCEMENT_003, "duplicate idempotency key");
        }
    }

    private boolean isManagerAllowedTarget(User target, AuthPrincipal me) {
        if (target.getAuthority() != Authority.operator) {
            return false;
        }
        return userGroupRepository.findAllByUserId(target.getUserId()).stream()
                .anyMatch(mapping -> me.groups().contains(mapping.getGroupId()));
    }

    private Long nextAlertId() {
        alertRepository.lockAlertTable();
        return alertRepository.findMaxAlertId() + 1;
    }

    private AlertResponse toResponse(Alert alert, AlertReceiver receiver, User sender) {
        return toResponse(alert, receiver, sender, alertRepository.countReceivers(alert.getAlertId()));
    }

    private AlertResponse toResponse(Alert alert, AlertReceiver receiver, User sender, long recipientCount) {
        return new AlertResponse(
                alert.getAlertId().toString(),
                alert.getSenderId(),
                sender == null ? null : sender.getName(),
                alert.getAlertType(),
                alert.getSeverity(),
                alert.getTitle(),
                alert.getContent(),
                alert.getLogId() == null ? null : alert.getLogId().toString(),
                alert.getLogType(),
                receiver != null && receiver.isRead(),
                receiver == null ? null : receiver.getReadAt(),
                recipientCount,
                alert.getCreatedAt());
    }

    private Map<String, User> senderUsers(List<String> senderIds) {
        List<UUID> userIds = senderIds.stream()
                .filter(id -> id != null && !"SYSTEM".equals(id))
                .map(this::tryParseUuid)
                .filter(java.util.Objects::nonNull)
                .distinct()
                .toList();
        Map<String, User> users = new LinkedHashMap<>();
        for (User user : userRepository.findAllById(userIds)) {
            users.put(user.getUserId().toString(), user);
        }
        return users;
    }

    private UUID tryParseUuid(String value) {
        try {
            return UUID.fromString(value);
        } catch (IllegalArgumentException e) {
            return null;
        }
    }

    private Boolean parseRead(String value) {
        if (value == null || value.isBlank()) {
            return null;
        }
        return Boolean.parseBoolean(value);
    }

    private String normalizeAlertType(String value) {
        if (value == null || value.isBlank()) {
            return null;
        }
        return value.trim().toUpperCase(Locale.ROOT);
    }

    private void validateAnnouncement(AnnouncementRequest req) {
        if (DANGEROUS_CONTENT.matcher(req.title()).find() || DANGEROUS_CONTENT.matcher(req.content()).find()) {
            throw new DomainException(ErrorCode.ANNOUNCEMENT_004, "unsafe announcement content");
        }
        normalizeSeverity(req.severity());
    }

    private String normalizeSeverity(String raw) {
        if (raw == null || raw.isBlank() || "LOW".equalsIgnoreCase(raw) || "INFO".equalsIgnoreCase(raw)) {
            return "INFO";
        }
        if ("MEDIUM".equalsIgnoreCase(raw) || "WARN".equalsIgnoreCase(raw) || "WARNING".equalsIgnoreCase(raw)) {
            return "WARN";
        }
        if ("HIGH".equalsIgnoreCase(raw) || "CRITICAL".equalsIgnoreCase(raw)) {
            return "CRITICAL";
        }
        if ("ERROR".equalsIgnoreCase(raw)) {
            return "ERROR";
        }
        throw new DomainException(ErrorCode.ANNOUNCEMENT_004, "invalid severity");
    }

    private void requireSameSite(Long siteId, AuthPrincipal me) {
        if (!siteId.equals(me.siteId())) {
            throw new DomainException(ErrorCode.SITE_001, "site mismatch");
        }
    }
}
