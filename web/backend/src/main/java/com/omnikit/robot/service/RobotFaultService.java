package com.omnikit.robot.service;

import com.omnikit.common.exception.DomainException;
import com.omnikit.common.exception.ErrorCode;
import com.omnikit.common.idempotency.IdempotencyScope;
import com.omnikit.common.idempotency.IdempotencyService;
import com.omnikit.common.jwt.JwtClaims;
import com.omnikit.common.userlog.UserLogService;
import com.omnikit.common.userlog.UserLogService.Severity;
import com.omnikit.robot.dto.RobotFaultClearRequest;
import com.omnikit.robot.dto.RobotFaultMarkRequest;
import com.omnikit.robot.dto.RobotFaultResponse;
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
 * ROBOT-020 / ROBOT-021 — FAULT 마킹·해제.
 *
 * <p>admin / manager(자기 그룹) / operator(자기 그룹) 권한. 스코프 위반 → {@code AUTH_009}.
 *
 * <p>마킹 사전 조건:
 * <ul>
 *   <li>{@code IDLE / STOPPED / ERROR / MAINTENANCE}: 마킹 가능</li>
 *   <li>{@code RUNNING / PAUSED}: {@code ROBOT_002} (먼저 ROBOT-006 stop 필요)</li>
 *   <li>{@code FAULT}: 동일 키는 IdempotencyService가 흡수, 다른 키 → {@code ROBOT_002}</li>
 * </ul>
 *
 * <p>해제: {@code FAULT}가 아니면 {@code ROBOT_015}. 해제 후 {@code IDLE} 복귀.
 *
 * <p>MAINTENANCE 와 의미가 다른 별도 상태이므로 별도 audit action — {@code FAULT_MARK / FAULT_CLEAR}.
 */
@Service
@RequiredArgsConstructor
@Slf4j
public class RobotFaultService {

    private static final String CONFIRM_MARK = "MARK_FAULT";
    private static final String CONFIRM_CLEAR = "CLEAR_FAULT";

    private final RobotRepository robotRepository;
    private final RobotStatusRepository robotStatusRepository;
    private final IdempotencyService idempotencyService;
    private final UserLogService userLogService;
    private final WsBroadcaster wsBroadcaster;

    @PersistenceContext
    private EntityManager entityManager;

    @Transactional
    public RobotFaultResponse mark(JwtClaims requester, Long robotId,
                                   RobotFaultMarkRequest req, String idempotencyKey) {
        if (req == null || !CONFIRM_MARK.equals(req.confirmText())) {
            throw new DomainException(ErrorCode.SEC_001, "confirmText must be " + CONFIRM_MARK);
        }
        return idempotencyService.execute(
                IdempotencyScope.ROBOT_FAULT_MARK,
                requester.userId(),
                idempotencyKey,
                RobotFaultResponse.class,
                () -> markTransactional(requester, robotId, req));
    }

    @Transactional(propagation = Propagation.REQUIRES_NEW)
    public RobotFaultResponse markTransactional(JwtClaims requester, Long robotId,
                                                RobotFaultMarkRequest req) {
        Robot robot = loadInScope(requester, robotId);
        RobotStatus status = robotStatusRepository.findById(robotId)
                .orElseThrow(() -> new DomainException(ErrorCode.ROBOT_002, "robot_status missing"));

        OperationStatus previous = status.getOperationStatus();
        if (previous == OperationStatus.RUNNING || previous == OperationStatus.PAUSED) {
            throw new DomainException(ErrorCode.ROBOT_002,
                    "Cannot mark FAULT while " + previous + " — stop first");
        }
        if (previous == OperationStatus.FAULT) {
            throw new DomainException(ErrorCode.ROBOT_002, "Already in FAULT");
        }

        OffsetDateTime now = OffsetDateTime.now();
        entityManager.createNativeQuery(
                "UPDATE robot_status SET operation_status = :status, user_id = :userId, updated_at = :now "
                        + "WHERE robot_id = :robotId")
                .setParameter("status", OperationStatus.FAULT.name())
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
                "FAULT_MARK",
                audit,
                Severity.WARN);

        wsBroadcaster.broadcastRobotStatus(robotId);

        return new RobotFaultResponse(
                robotId,
                OperationStatus.FAULT.name(),
                now,
                new RobotFaultResponse.UpdatedBy(
                        requester.userId().toString(),
                        requester.name()),
                req.reason());
    }

    @Transactional
    public RobotFaultResponse clear(JwtClaims requester, Long robotId,
                                    RobotFaultClearRequest req, String idempotencyKey) {
        if (req == null || !CONFIRM_CLEAR.equals(req.confirmText())) {
            throw new DomainException(ErrorCode.SEC_001, "confirmText must be " + CONFIRM_CLEAR);
        }
        return idempotencyService.execute(
                IdempotencyScope.ROBOT_FAULT_CLEAR,
                requester.userId(),
                idempotencyKey,
                RobotFaultResponse.class,
                () -> clearTransactional(requester, robotId));
    }

    @Transactional(propagation = Propagation.REQUIRES_NEW)
    public RobotFaultResponse clearTransactional(JwtClaims requester, Long robotId) {
        Robot robot = loadInScope(requester, robotId);
        RobotStatus status = robotStatusRepository.findById(robotId)
                .orElseThrow(() -> new DomainException(ErrorCode.ROBOT_015, "robot_status missing"));

        if (status.getOperationStatus() != OperationStatus.FAULT) {
            throw new DomainException(ErrorCode.ROBOT_015, "Robot not in FAULT");
        }

        OffsetDateTime now = OffsetDateTime.now();
        entityManager.createNativeQuery(
                "UPDATE robot_status SET operation_status = :status, user_id = :userId, updated_at = :now "
                        + "WHERE robot_id = :robotId")
                .setParameter("status", OperationStatus.IDLE.name())
                .setParameter("userId", requester.userId())
                .setParameter("now", now)
                .setParameter("robotId", robotId)
                .executeUpdate();

        Map<String, Object> audit = new LinkedHashMap<>();
        audit.put("robotId", robotId);
        userLogService.safeLog(
                robot.getGroupId() != null ? robot.getGroupId() : firstGroupOrNull(requester),
                requester.userId(),
                "ROBOT",
                "FAULT_CLEAR",
                audit,
                Severity.INFO);

        wsBroadcaster.broadcastRobotStatus(robotId);

        return new RobotFaultResponse(
                robotId,
                OperationStatus.IDLE.name(),
                now,
                new RobotFaultResponse.UpdatedBy(
                        requester.userId().toString(),
                        requester.name()),
                null);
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
