package com.omnikit.robot.service;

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
import com.omnikit.robot.dto.RobotRecoverRequest;
import com.omnikit.robot.dto.RobotRecoverResponse;
import com.omnikit.robot.entity.OperationStatus;
import com.omnikit.robot.entity.Robot;
import com.omnikit.robot.entity.RobotStatus;
import com.omnikit.robot.repository.RobotRepository;
import com.omnikit.robot.repository.RobotStatusRepository;
import com.omnikit.websocket.WsBroadcaster;
import jakarta.persistence.EntityManager;
import jakarta.persistence.PersistenceContext;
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
 * ROBOT-022 — 명시적 복구(→ IDLE). 비정상 정지/오류 상태를 운영자가 의도적으로
 * "실행 준비됨"으로 되돌리는 정식 액션 (점검모드 토글 우회 대체).
 *
 * <p>권한: admin(사이트 전체) · manager·operator(자기 그룹). 스코프 위반 → {@code AUTH_009}.
 *
 * <p>상태 규칙:
 * <ul>
 *   <li>{@code STOPPED / ERROR}: 복구 가능 → {@code IDLE}</li>
 *   <li>{@code IDLE}: 이미 준비 상태 → no-op (현재 상태 반환)</li>
 *   <li>{@code RUNNING / PAUSED}: {@code ROBOT_002} (먼저 ROBOT-006 stop)</li>
 *   <li>{@code MAINTENANCE}: {@code ROBOT_002} (ROBOT-019 maintenance/exit 사용)</li>
 *   <li>{@code FAULT}: {@code ROBOT_002} (ROBOT-021 fault/clear 사용)</li>
 * </ul>
 *
 * <p>실 로봇은 {@code cmd/recover}(reason {@code OPERATOR_RECOVER})를 발행해 물리 로봇도
 * E-Stop/Protective-Stop 에서 함께 복구시킨다. SIM 은 DB 만 갱신.
 */
@Service
@RequiredArgsConstructor
@Slf4j
public class RobotRecoverService {

    private static final String CONFIRM_RECOVER = "RECOVER_ROBOT";

    private final RobotRepository robotRepository;
    private final RobotStatusRepository robotStatusRepository;
    private final IdempotencyService idempotencyService;
    private final UserLogService userLogService;
    private final WsBroadcaster wsBroadcaster;
    private final MqttPublisher mqttPublisher;

    @PersistenceContext
    private EntityManager entityManager;

    @Transactional
    public RobotRecoverResponse recover(JwtClaims requester, Long robotId,
                                        RobotRecoverRequest req, String idempotencyKey) {
        if (req == null || !CONFIRM_RECOVER.equals(req.confirmText())) {
            throw new DomainException(ErrorCode.SEC_001, "confirmText must be " + CONFIRM_RECOVER);
        }
        return idempotencyService.execute(
                IdempotencyScope.ROBOT_RECOVER,
                requester.userId(),
                idempotencyKey,
                RobotRecoverResponse.class,
                () -> recoverTransactional(requester, robotId, req, idempotencyKey));
    }

    @Transactional(propagation = Propagation.REQUIRES_NEW)
    public RobotRecoverResponse recoverTransactional(JwtClaims requester, Long robotId,
                                                     RobotRecoverRequest req, String idempotencyKey) {
        Robot robot = loadInScope(requester, robotId);
        RobotStatus status = robotStatusRepository.findById(robotId)
                .orElseThrow(() -> new DomainException(ErrorCode.ROBOT_002, "robot_status missing"));

        OperationStatus previous = status.getOperationStatus();

        // 이미 준비 상태 — 멱등 no-op (UPDATE/발행/감사 없이 현재 상태 반환).
        if (previous == OperationStatus.IDLE) {
            return response(robotId, OperationStatus.IDLE,
                    status.getUpdatedAt() != null ? status.getUpdatedAt() : OffsetDateTime.now(),
                    requester, req.reason());
        }
        if (previous == OperationStatus.RUNNING || previous == OperationStatus.PAUSED) {
            throw new DomainException(ErrorCode.ROBOT_002,
                    "Cannot recover while " + previous + " — stop first (ROBOT-006)");
        }
        if (previous == OperationStatus.MAINTENANCE) {
            throw new DomainException(ErrorCode.ROBOT_002,
                    "Robot in MAINTENANCE — use maintenance/exit (ROBOT-019)");
        }
        if (previous == OperationStatus.FAULT) {
            throw new DomainException(ErrorCode.ROBOT_002,
                    "Robot in FAULT — use fault/clear (ROBOT-021)");
        }
        // 여기 도달 = STOPPED 또는 ERROR → 복구 진행.

        OffsetDateTime now = OffsetDateTime.now();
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
                    MqttEnvelope.of(idempotencyKey, new MqttCmdPayloads.RecoverPayload("OPERATOR_RECOVER")));
        }

        Map<String, Object> audit = new LinkedHashMap<>();
        audit.put("robotId", robotId);
        audit.put("previousStatus", previous.name());
        audit.put("reason", req.reason());
        userLogService.safeLog(
                robot.getGroupId() != null ? robot.getGroupId() : firstGroupOrNull(requester),
                requester.userId(),
                "ROBOT",
                "RECOVER",
                audit,
                Severity.INFO);

        wsBroadcaster.broadcastRobotStatus(robotId);

        return response(robotId, OperationStatus.IDLE, now, requester, req.reason());
    }

    private RobotRecoverResponse response(Long robotId, OperationStatus op, OffsetDateTime at,
                                          JwtClaims requester, String reason) {
        return new RobotRecoverResponse(
                robotId,
                op.name(),
                at,
                new RobotRecoverResponse.UpdatedBy(requester.userId().toString(), requester.name()),
                reason);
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
}
