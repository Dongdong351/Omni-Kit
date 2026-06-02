package com.omnikit.robot.service;

import com.omnikit.auth.entity.User;
import com.omnikit.auth.repository.UserRepository;
import com.omnikit.common.exception.DomainException;
import com.omnikit.common.exception.ErrorCode;
import com.omnikit.common.idempotency.IdempotencyScope;
import com.omnikit.common.idempotency.IdempotencyService;
import com.omnikit.common.jwt.JwtClaims;
import com.omnikit.common.userlog.UserLogService;
import com.omnikit.common.userlog.UserLogService.Severity;
import com.omnikit.mqtt.MqttCmdPayloads;
import com.omnikit.mqtt.MqttEnvelope;
import com.omnikit.mqtt.MqttPublisher;
import com.omnikit.websocket.WsBroadcaster;
import com.omnikit.robot.dto.FreeDriveDisableRequest;
import com.omnikit.robot.dto.FreeDriveDisableResponse;
import com.omnikit.robot.dto.FreeDriveEnableRequest;
import com.omnikit.robot.dto.FreeDriveEnableResponse;
import com.omnikit.robot.dto.FreeDriveStatusResponse;
import com.omnikit.robot.entity.OperationStatus;
import com.omnikit.robot.entity.Robot;
import com.omnikit.robot.entity.RobotStatus;
import com.omnikit.robot.repository.RobotRepository;
import com.omnikit.robot.repository.RobotStatusRepository;
import jakarta.persistence.EntityManager;
import jakarta.persistence.PersistenceContext;
import java.time.Duration;
import java.time.OffsetDateTime;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

/**
 * ROBOT-015 / ROBOT-016 / ROBOT-017 — Free Drive 모드 enable/disable/status.
 *
 * <p>4컬럼({@code free_drive_active / started_at / started_by / expires_at})은 SQL CHECK 제약으로
 * 일관성이 강제됨. enable 은 NULL→값 동시 갱신, disable 은 값→NULL 동시 갱신. 워커(자동 해제)는
 * {@link FreeDriveAutoDisableWorker} 가 5초 주기로 만료 row 폴링.
 *
 * <p>1차 MVP {@code supported}: SQL 에 {@code robot_feature} 테이블이 없어 모델별 FREE_DRIVE 지원 여부를
 * DB 로 판별할 수 없음 → 모든 모델 지원으로 간주. 후속 단계에서 SQL 컬럼화.
 *
 * <p>{@code recipe_log} 진행 중 가드는 RECIPE 도메인 도입 시 적용 (현재 1차 MVP 부재 → 생략).
 */
@Service
@RequiredArgsConstructor
@Slf4j
public class FreeDriveService {

    private static final String CONFIRM_ENABLE = "ENABLE_FREE_DRIVE";
    private static final int DEFAULT_TIMEOUT_SECONDS = 300;

    private final RobotRepository robotRepository;
    private final RobotStatusRepository robotStatusRepository;
    private final UserRepository userRepository;
    private final IdempotencyService idempotencyService;
    private final UserLogService userLogService;
    private final WsBroadcaster wsBroadcaster;
    private final MqttPublisher mqttPublisher;

    @PersistenceContext
    private EntityManager entityManager;

    @Transactional
    public FreeDriveEnableResponse enable(JwtClaims requester, Long robotId, FreeDriveEnableRequest req, String idempotencyKey) {
        if (req == null || !CONFIRM_ENABLE.equals(req.confirmText())) {
            throw new DomainException(ErrorCode.SEC_001, "confirmText must be " + CONFIRM_ENABLE);
        }
        return idempotencyService.execute(
                IdempotencyScope.FREE_DRIVE_TOGGLE,
                requester.userId(),
                idempotencyKey,
                FreeDriveEnableResponse.class,
                () -> enableTransactional(requester, robotId, req, idempotencyKey));
    }

    @Transactional(propagation = Propagation.REQUIRES_NEW)
    public FreeDriveEnableResponse enableTransactional(JwtClaims requester, Long robotId, FreeDriveEnableRequest req, String idempotencyKey) {
        Robot robot = loadInScope(requester, robotId);
        RobotStatus status = robotStatusRepository.findById(robotId)
                .orElseThrow(() -> new DomainException(ErrorCode.ROBOT_010, "robot_status missing"));

        if (!status.isConnectionStatus()) {
            throw new DomainException(ErrorCode.ROBOT_010, "Robot is DISCONNECTED");
        }
        if (status.isFreeDriveActive()) {
            throw new DomainException(ErrorCode.ROBOT_011, "Free Drive already active");
        }

        int timeoutSeconds = req.timeoutSeconds() != null && req.timeoutSeconds() > 0
                ? req.timeoutSeconds() : DEFAULT_TIMEOUT_SECONDS;
        OffsetDateTime now = OffsetDateTime.now();
        OffsetDateTime expiresAt = now.plus(Duration.ofSeconds(timeoutSeconds));

        int updated = entityManager.createNativeQuery(
                "UPDATE robot_status SET "
                        + "free_drive_active = true, "
                        + "free_drive_started_at = :now, "
                        + "free_drive_started_by = :userId, "
                        + "free_drive_expires_at = :expiresAt, "
                        + "user_id = :userId, "
                        + "updated_at = :now "
                        + "WHERE robot_id = :robotId AND free_drive_active = false")
                .setParameter("now", now)
                .setParameter("userId", requester.userId())
                .setParameter("expiresAt", expiresAt)
                .setParameter("robotId", robotId)
                .executeUpdate();

        if (updated == 0) {
            // race — 이미 활성 상태
            throw new DomainException(ErrorCode.ROBOT_011, "Free Drive already active (race)");
        }

        if (!robot.isSimulated()) {
            mqttPublisher.publish(robot.getRobotId().toString(),
                    robot.getMqttTopic() + "/cmd/freedrive",
                    MqttEnvelope.of(idempotencyKey,
                            new MqttCmdPayloads.FreeDrivePayload(true, (double) timeoutSeconds)));
        }

        Map<String, Object> audit = new LinkedHashMap<>();
        audit.put("robotId", robotId);
        audit.put("timeoutSeconds", timeoutSeconds);
        audit.put("reason", req.reason());
        userLogService.safeLog(
                robot.getGroupId() != null ? robot.getGroupId() : firstGroupOrNull(requester),
                requester.userId(),
                "AUDIT",
                "FREE_DRIVE_ENABLE",
                audit,
                Severity.WARN);

        wsBroadcaster.broadcastRobotStatus(robotId);

        return new FreeDriveEnableResponse(robotId, true, now, requester.userId(), expiresAt, timeoutSeconds);
    }

    @Transactional
    public FreeDriveDisableResponse disable(JwtClaims requester, Long robotId, FreeDriveDisableRequest req, String idempotencyKey) {
        return idempotencyService.execute(
                IdempotencyScope.FREE_DRIVE_TOGGLE,
                requester.userId(),
                idempotencyKey,
                FreeDriveDisableResponse.class,
                () -> disableTransactional(requester, robotId, req, idempotencyKey));
    }

    @Transactional(propagation = Propagation.REQUIRES_NEW)
    public FreeDriveDisableResponse disableTransactional(JwtClaims requester, Long robotId, FreeDriveDisableRequest req, String idempotencyKey) {
        Robot robot = loadInScope(requester, robotId);
        RobotStatus status = robotStatusRepository.findById(robotId)
                .orElseThrow(() -> new DomainException(ErrorCode.ROBOT_012, "Free Drive not active"));

        if (!status.isFreeDriveActive()) {
            throw new DomainException(ErrorCode.ROBOT_012, "Free Drive not active");
        }

        // 권한: admin/manager 항상 OK · operator 는 본인이 활성화한 경우만
        String role = requester.authority();
        if (!"admin".equals(role) && !"manager".equals(role)) {
            UUID startedBy = status.getFreeDriveStartedBy();
            if (startedBy == null || !startedBy.equals(requester.userId())) {
                throw new DomainException(ErrorCode.AUTH_009, "Only activator or admin/manager can disable");
            }
        }

        OffsetDateTime startedAt = status.getFreeDriveStartedAt();
        OffsetDateTime now = OffsetDateTime.now();
        long duration = startedAt == null ? 0 : Duration.between(startedAt, now).getSeconds();

        entityManager.createNativeQuery(
                "UPDATE robot_status SET "
                        + "free_drive_active = false, "
                        + "free_drive_started_at = NULL, "
                        + "free_drive_started_by = NULL, "
                        + "free_drive_expires_at = NULL, "
                        + "user_id = :userId, "
                        + "updated_at = :now "
                        + "WHERE robot_id = :robotId AND free_drive_active = true")
                .setParameter("now", now)
                .setParameter("userId", requester.userId())
                .setParameter("robotId", robotId)
                .executeUpdate();

        if (!robot.isSimulated()) {
            mqttPublisher.publish(robot.getRobotId().toString(),
                    robot.getMqttTopic() + "/cmd/freedrive",
                    MqttEnvelope.of(idempotencyKey, new MqttCmdPayloads.FreeDrivePayload(false, null)));
        }

        Map<String, Object> audit = new LinkedHashMap<>();
        audit.put("robotId", robotId);
        audit.put("durationSeconds", duration);
        audit.put("reason", req == null ? null : req.reason());
        audit.put("endReason", "USER_REQUEST");
        userLogService.safeLog(
                robot.getGroupId() != null ? robot.getGroupId() : firstGroupOrNull(requester),
                requester.userId(),
                "AUDIT",
                "FREE_DRIVE_DISABLE",
                audit,
                Severity.INFO);

        wsBroadcaster.broadcastRobotStatus(robotId);

        return new FreeDriveDisableResponse(robotId, false, now, duration, "USER_REQUEST");
    }

    @Transactional(readOnly = true)
    public FreeDriveStatusResponse status(JwtClaims requester, Long robotId) {
        loadInScope(requester, robotId);
        RobotStatus status = robotStatusRepository.findById(robotId)
                .orElseThrow(() -> new DomainException(ErrorCode.ROBOT_001));

        String startedByName = null;
        if (status.getFreeDriveStartedBy() != null) {
            User user = userRepository.findById(status.getFreeDriveStartedBy()).orElse(null);
            startedByName = user == null ? null : user.getName();
        }
        Long remaining = null;
        if (status.getFreeDriveExpiresAt() != null) {
            remaining = Math.max(0L,
                    Duration.between(OffsetDateTime.now(), status.getFreeDriveExpiresAt()).getSeconds());
        }

        return new FreeDriveStatusResponse(
                robotId,
                /* supported */ true,
                status.isFreeDriveActive(),
                status.getFreeDriveStartedAt(),
                status.getFreeDriveStartedBy(),
                startedByName,
                status.getFreeDriveExpiresAt(),
                remaining);
    }

    private Robot loadInScope(JwtClaims requester, Long robotId) {
        Robot robot = robotRepository.findById(robotId)
                .orElseThrow(() -> new DomainException(ErrorCode.ROBOT_001));
        if (robot.isDeleted()) {
            throw new DomainException(ErrorCode.ROBOT_001);
        }
        if (!"admin".equals(requester.authority())) {
            List<Long> groups = requester.groups() == null ? List.of() : requester.groups();
            if (robot.getGroupId() == null || !groups.contains(robot.getGroupId())) {
                throw new DomainException(ErrorCode.ROBOT_001);
            }
        }
        return robot;
    }

    private static Long firstGroupOrNull(JwtClaims claims) {
        List<Long> groups = claims.groups();
        return groups == null || groups.isEmpty() ? null : groups.get(0);
    }

    /**
     * 자동 해제 워커 진입점 — 만료 row 1건 해제. row-level lock 으로 race 보호.
     * 호출 측은 {@link FreeDriveAutoDisableWorker} 가 만료 robotId 들을 폴링해 본 메서드를 반복 호출한다.
     */
    @Transactional(propagation = Propagation.REQUIRES_NEW)
    public boolean autoDisableExpired(long robotId) {
        OffsetDateTime now = OffsetDateTime.now();
        // SELECT ... FOR UPDATE SKIP LOCKED 로 race 방지
        @SuppressWarnings("unchecked")
        List<Object[]> rows = entityManager.createNativeQuery(
                "SELECT free_drive_started_at FROM robot_status "
                        + "WHERE robot_id = :robotId AND free_drive_active = true AND free_drive_expires_at < :now "
                        + "FOR UPDATE SKIP LOCKED")
                .setParameter("robotId", robotId)
                .setParameter("now", now)
                .getResultList();
        if (rows.isEmpty()) return false;

        entityManager.createNativeQuery(
                "UPDATE robot_status SET "
                        + "free_drive_active = false, "
                        + "free_drive_started_at = NULL, "
                        + "free_drive_started_by = NULL, "
                        + "free_drive_expires_at = NULL, "
                        + "updated_at = :now "
                        + "WHERE robot_id = :robotId")
                .setParameter("now", now)
                .setParameter("robotId", robotId)
                .executeUpdate();

        Map<String, Object> audit = new LinkedHashMap<>();
        audit.put("robotId", robotId);
        audit.put("endReason", "TIMEOUT");
        audit.put("errorCode", "RB-007"); // 도메인 코드 (정책 AL-2). alert INSERT 는 손지유 ALERT 도메인에서 별도 처리.
        // groupId 추정: robot.group_id (없으면 skip)
        Robot robot = robotRepository.findById(robotId).orElse(null);
        if (robot != null && !robot.isSimulated()) {
            mqttPublisher.publish(robot.getRobotId().toString(),
                    robot.getMqttTopic() + "/cmd/freedrive",
                    MqttEnvelope.of(UUID.randomUUID().toString(),
                            new MqttCmdPayloads.FreeDrivePayload(false, null)));
        }
        Long groupId = robot != null ? robot.getGroupId() : null;
        userLogService.safeLog(
                groupId,
                /* userId */ new UUID(0L, 0L),
                "AUDIT",
                "FREE_DRIVE_DISABLE",
                audit,
                Severity.WARN);

        wsBroadcaster.broadcastRobotStatus(robotId);

        log.info("Free Drive auto-disabled by TIMEOUT robotId={}", robotId);
        return true;
    }
}
