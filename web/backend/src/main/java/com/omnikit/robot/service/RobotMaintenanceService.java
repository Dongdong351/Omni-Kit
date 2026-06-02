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
import com.omnikit.robot.dto.RobotMaintenanceEnterRequest;
import com.omnikit.robot.dto.RobotMaintenanceExitRequest;
import com.omnikit.robot.dto.RobotMaintenanceResponse;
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
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

/**
 * ROBOT-018 / ROBOT-019 — MAINTENANCE 진입·종료.
 *
 * <p>권한: admin(사이트 전체) · manager(자기 그룹) · operator(자기 그룹) — 퀵체인저 시나리오 대응
 * (그리퍼 부착·탈착 GRIPPER-007/008 과 동일 권한). 스코프 위반 → {@code AUTH_009}.
 *
 * <p>진입 사전 조건 (정책 1-a):
 * <ul>
 *   <li>{@code IDLE / STOPPED / ERROR}: 진입 가능</li>
 *   <li>{@code RUNNING / PAUSED}: {@code ROBOT_002} (먼저 ROBOT-006 stop 필요)</li>
 *   <li>{@code MAINTENANCE}: 동일 {@code Idempotency-Key} 면 캐시 응답 반환(IdempotencyService),
 *       다른 키면 {@code ROBOT_002}</li>
 * </ul>
 *
 * <p>종료: {@code MAINTENANCE} 가 아니면 {@code ROBOT_014}. 그리퍼 부착 상태에 가드 없음
 * (부착 채로 IDLE 복귀 허용).
 */
@Service
@RequiredArgsConstructor
@Slf4j
public class RobotMaintenanceService {

    private static final String CONFIRM_ENTER = "ENTER_MAINTENANCE";
    private static final String CONFIRM_EXIT = "EXIT_MAINTENANCE";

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
    public RobotMaintenanceResponse enter(JwtClaims requester, Long robotId,
                                          RobotMaintenanceEnterRequest req, String idempotencyKey) {
        if (req == null || !CONFIRM_ENTER.equals(req.confirmText())) {
            throw new DomainException(ErrorCode.SEC_001, "confirmText must be " + CONFIRM_ENTER);
        }
        return idempotencyService.execute(
                IdempotencyScope.ROBOT_MAINTENANCE_ENTER,
                requester.userId(),
                idempotencyKey,
                RobotMaintenanceResponse.class,
                () -> enterTransactional(requester, robotId, req));
    }

    @Transactional(propagation = Propagation.REQUIRES_NEW)
    public RobotMaintenanceResponse enterTransactional(JwtClaims requester, Long robotId,
                                                       RobotMaintenanceEnterRequest req) {
        Robot robot = loadInScope(requester, robotId);
        RobotStatus status = robotStatusRepository.findById(robotId)
                .orElseThrow(() -> new DomainException(ErrorCode.ROBOT_002, "robot_status missing"));

        OperationStatus previous = status.getOperationStatus();
        if (previous == OperationStatus.RUNNING || previous == OperationStatus.PAUSED) {
            throw new DomainException(ErrorCode.ROBOT_002,
                    "Cannot enter MAINTENANCE while " + previous + " — stop first");
        }
        if (previous == OperationStatus.MAINTENANCE) {
            // 다른 Idempotency-Key 로 재진입 시도 — IdempotencyService 가 캐시 hit 으로 이미 흡수했다면
            // 여기 도달 X. 도달했다면 새 키 → 거부.
            throw new DomainException(ErrorCode.ROBOT_002, "Already in MAINTENANCE");
        }

        OffsetDateTime now = OffsetDateTime.now();
        entityManager.createNativeQuery(
                "UPDATE robot_status SET operation_status = :status, user_id = :userId, updated_at = :now "
                        + "WHERE robot_id = :robotId")
                .setParameter("status", OperationStatus.MAINTENANCE.name())
                .setParameter("userId", requester.userId())
                .setParameter("now", now)
                .setParameter("robotId", robotId)
                .executeUpdate();

        Map<String, Object> audit = new LinkedHashMap<>();
        audit.put("robotId", robotId);
        audit.put("reason", req.reason());
        audit.put("previousStatus", previous.name());
        userLogService.safeLog(
                robot.getGroupId() != null ? robot.getGroupId() : firstGroupOrNull(requester),
                requester.userId(),
                "ROBOT",
                "MAINTENANCE_ENTER",
                audit,
                Severity.INFO);

        wsBroadcaster.broadcastRobotStatus(robotId);

        return new RobotMaintenanceResponse(
                robotId,
                OperationStatus.MAINTENANCE.name(),
                now,
                new RobotMaintenanceResponse.UpdatedBy(
                        requester.userId().toString(),
                        requester.name()),
                req.reason());
    }

    @Transactional
    public RobotMaintenanceResponse exit(JwtClaims requester, Long robotId,
                                         RobotMaintenanceExitRequest req, String idempotencyKey) {
        if (req == null || !CONFIRM_EXIT.equals(req.confirmText())) {
            throw new DomainException(ErrorCode.SEC_001, "confirmText must be " + CONFIRM_EXIT);
        }
        return idempotencyService.execute(
                IdempotencyScope.ROBOT_MAINTENANCE_EXIT,
                requester.userId(),
                idempotencyKey,
                RobotMaintenanceResponse.class,
                () -> exitTransactional(requester, robotId, idempotencyKey));
    }

    @Transactional(propagation = Propagation.REQUIRES_NEW)
    public RobotMaintenanceResponse exitTransactional(JwtClaims requester, Long robotId, String idempotencyKey) {
        Robot robot = loadInScope(requester, robotId);
        RobotStatus status = robotStatusRepository.findById(robotId)
                .orElseThrow(() -> new DomainException(ErrorCode.ROBOT_014, "robot_status missing"));

        if (status.getOperationStatus() != OperationStatus.MAINTENANCE) {
            throw new DomainException(ErrorCode.ROBOT_014, "Robot not in MAINTENANCE");
        }

        OffsetDateTime now = OffsetDateTime.now();
        long durationSeconds = status.getUpdatedAt() == null
                ? 0
                : Duration.between(status.getUpdatedAt(), now).getSeconds();

        entityManager.createNativeQuery(
                "UPDATE robot_status SET operation_status = :status, user_id = :userId, updated_at = :now "
                        + "WHERE robot_id = :robotId")
                .setParameter("status", OperationStatus.IDLE.name())
                .setParameter("userId", requester.userId())
                .setParameter("now", now)
                .setParameter("robotId", robotId)
                .executeUpdate();

        if (!robot.isSimulated()) {
            mqttPublisher.publish(robot.getRobotId().toString(),
                    robot.getMqttTopic() + "/cmd/recover",
                    MqttEnvelope.of(idempotencyKey, new MqttCmdPayloads.RecoverPayload("MAINTENANCE_EXIT")));
        }

        Map<String, Object> audit = new LinkedHashMap<>();
        audit.put("robotId", robotId);
        audit.put("durationSeconds", durationSeconds);
        userLogService.safeLog(
                robot.getGroupId() != null ? robot.getGroupId() : firstGroupOrNull(requester),
                requester.userId(),
                "ROBOT",
                "MAINTENANCE_EXIT",
                audit,
                Severity.INFO);

        wsBroadcaster.broadcastRobotStatus(robotId);

        return new RobotMaintenanceResponse(
                robotId,
                OperationStatus.IDLE.name(),
                now,
                new RobotMaintenanceResponse.UpdatedBy(
                        requester.userId().toString(),
                        requester.name()),
                null);
    }

    /**
     * 스코프: admin=사이트 / manager·operator=group_id ∈ JWT.groups. 위반 → AUTH_009 (스펙 명시).
     */
    private Robot loadInScope(JwtClaims requester, Long robotId) {
        Robot robot = robotRepository.findById(robotId)
                .orElseThrow(() -> new DomainException(ErrorCode.ROBOT_001));
        if (robot.isDeleted()) {
            throw new DomainException(ErrorCode.ROBOT_001);
        }
        if (!"admin".equals(requester.authority())) {
            List<Long> groups = requester.groups() == null ? List.of() : requester.groups();
            if (robot.getGroupId() == null || !groups.contains(robot.getGroupId())) {
                throw new DomainException(ErrorCode.AUTH_009, "robot out of group scope");
            }
        }
        return robot;
    }

    private static Long firstGroupOrNull(JwtClaims claims) {
        List<Long> groups = claims.groups();
        return groups == null || groups.isEmpty() ? null : groups.get(0);
    }

    @SuppressWarnings("unused")
    private String resolveUserName(JwtClaims claims) {
        if (claims.name() != null && !claims.name().isBlank()) return claims.name();
        User user = userRepository.findById(claims.userId()).orElse(null);
        return user == null ? null : user.getName();
    }
}
