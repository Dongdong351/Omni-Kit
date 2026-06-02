package com.omnikit.robot.service;

import com.omnikit.common.exception.DomainException;
import com.omnikit.common.exception.ErrorCode;
import com.omnikit.common.idempotency.IdempotencyScope;
import com.omnikit.common.idempotency.IdempotencyService;
import com.omnikit.common.jwt.JwtClaims;
import com.omnikit.common.lock.AdvisoryLockHelper;
import com.omnikit.common.userlog.UserLogService;
import com.omnikit.common.userlog.UserLogService.Severity;
import com.omnikit.mqtt.MqttCmdPayloads;
import com.omnikit.mqtt.MqttEnvelope;
import com.omnikit.mqtt.MqttPublisher;
import com.omnikit.gripper.entity.Gripper;
import com.omnikit.gripper.entity.GripperModel;
import com.omnikit.gripper.entity.RobotGripperAssignment;
import com.omnikit.gripper.repository.GripperModelRepository;
import com.omnikit.gripper.repository.GripperRepository;
import com.omnikit.gripper.repository.RobotGripperAssignmentRepository;
import com.omnikit.robot.dto.GripperCommandRequest;
import com.omnikit.robot.dto.GripperCommandResponse;
import com.omnikit.robot.entity.Robot;
import com.omnikit.robot.entity.RobotStatus;
import com.omnikit.robot.repository.RobotRepository;
import com.omnikit.robot.repository.RobotStatusRepository;
import java.math.BigDecimal;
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
 * ROBOT-005 POST /robots/{robotId}/gripper/commands 처리.
 *
 * <p>흐름은 {@link RobotCommandService} 와 유사하나 다음이 다르다:
 * <ul>
 *   <li>대상 그리퍼는 {@code robot_status.robot_gripper_assignment_id} → assignment 의 {@code work_type=true} 일 때만 유효.
 *       NULL 또는 탈착 상태면 {@code ROBOT_013}.</li>
 *   <li>파라미터 범위는 부착된 {@code gripper_model} 활성 한계로 검증. 위반 시 {@code ROBOT_002}.</li>
 *   <li>1차 MVP는 {@code robot_status} 갱신 없음 — 그리퍼 상태 추적은 후속(GRIPPER-009 / WS-001) 작업.</li>
 * </ul>
 */
@Service
@RequiredArgsConstructor
@Slf4j
public class RobotGripperCommandService {

    private final RobotRepository robotRepository;
    private final RobotStatusRepository robotStatusRepository;
    private final RobotGripperAssignmentRepository robotGripperAssignmentRepository;
    private final GripperRepository gripperRepository;
    private final GripperModelRepository gripperModelRepository;
    private final AdvisoryLockHelper advisoryLockHelper;
    private final IdempotencyService idempotencyService;
    private final UserLogService userLogService;
    private final MqttPublisher mqttPublisher;

    public GripperCommandResponse execute(JwtClaims requester, Long robotId, GripperCommandRequest req, String idempotencyKey) {
        return idempotencyService.execute(
                IdempotencyScope.GRIPPER_COMMAND,
                requester.userId(),
                idempotencyKey,
                GripperCommandResponse.class,
                () -> runTransactional(requester, robotId, req, idempotencyKey));
    }

    @Transactional(propagation = Propagation.REQUIRES_NEW)
    public GripperCommandResponse runTransactional(JwtClaims requester, Long robotId, GripperCommandRequest req, String idempotencyKey) {
        Robot robot = loadInScope(requester, robotId);
        RobotStatus status = robotStatusRepository.findById(robotId)
                .orElseThrow(() -> new DomainException(ErrorCode.ROBOT_013, "Robot status missing"));

        if (status.isFreeDriveActive()) {
            throw new DomainException(ErrorCode.ROBOT_010, "Robot is in Free Drive");
        }

        Long assignmentId = status.getRobotGripperAssignmentId();
        if (assignmentId == null) {
            throw new DomainException(ErrorCode.ROBOT_013, "Gripper not attached");
        }
        RobotGripperAssignment assignment = robotGripperAssignmentRepository.findById(assignmentId)
                .orElseThrow(() -> new DomainException(ErrorCode.ROBOT_013, "Gripper assignment missing"));
        if (!assignment.isAttached()) {
            throw new DomainException(ErrorCode.ROBOT_013, "Gripper currently detached");
        }

        Gripper gripper = gripperRepository.findById(assignment.getGripperId())
                .orElseThrow(() -> new DomainException(ErrorCode.ROBOT_013, "Gripper record missing"));
        GripperModel model = gripperModelRepository.findById(gripper.getGripperModelId())
                .orElseThrow(() -> new DomainException(ErrorCode.ROBOT_002, "Gripper model not found"));

        validateParameters(req, model);

        if (robot.isSimulated()) {
            return advisoryLockHelper.runWithRobotLock(robotId,
                    () -> dispatchSimulated(requester, robot, gripper, assignment, req));
        } else {
            return advisoryLockHelper.runWithRobotLock(robotId,
                    () -> dispatchMqtt(requester, robot, gripper, assignment, req, idempotencyKey));
        }
    }

    private GripperCommandResponse dispatchSimulated(JwtClaims requester, Robot robot, Gripper gripper,
                                                     RobotGripperAssignment assignment, GripperCommandRequest req) {
        OffsetDateTime now = OffsetDateTime.now();

        Map<String, Object> auditContent = new LinkedHashMap<>();
        auditContent.put("robotId", robot.getRobotId());
        auditContent.put("gripperId", gripper.getGripperId());
        auditContent.put("assignmentId", assignment.getRobotGripperAssignmentId());
        auditContent.put("executionMode", "SIMULATED");
        auditContent.put("width", req.width());
        auditContent.put("force", req.force());
        auditContent.put("speed", req.speed());

        userLogService.safeLog(
                robot.getGroupId() != null ? robot.getGroupId() : firstGroupOrNull(requester),
                requester.userId(),
                "ROBOT",
                "GRIPPER_COMMAND",
                auditContent,
                Severity.INFO);

        return new GripperCommandResponse(
                robot.getRobotId(),
                gripper.getGripperId(),
                assignment.getRobotGripperAssignmentId(),
                req.width(),
                req.force(),
                req.speed(),
                "SIMULATED",
                now);
    }

    private GripperCommandResponse dispatchMqtt(JwtClaims requester, Robot robot, Gripper gripper,
                                                RobotGripperAssignment assignment, GripperCommandRequest req,
                                                String idempotencyKey) {
        OffsetDateTime now = OffsetDateTime.now();
        String cmdTopic = robot.getMqttTopic() + "/cmd/gripper";

        MqttEnvelope<MqttCmdPayloads.GripperPayload> envelope = MqttEnvelope.of(
                idempotencyKey,
                new MqttCmdPayloads.GripperPayload(
                        req.width().doubleValue(),
                        req.force().doubleValue()));

        mqttPublisher.publish(robot.getRobotId().toString(), cmdTopic, envelope);

        Map<String, Object> auditContent = new LinkedHashMap<>();
        auditContent.put("robotId", robot.getRobotId());
        auditContent.put("gripperId", gripper.getGripperId());
        auditContent.put("assignmentId", assignment.getRobotGripperAssignmentId());
        auditContent.put("executionMode", "MQTT");
        auditContent.put("cmdTopic", cmdTopic);
        auditContent.put("correlationId", envelope.correlationId());
        auditContent.put("width", req.width());
        auditContent.put("force", req.force());
        auditContent.put("speed", req.speed());

        userLogService.safeLog(
                robot.getGroupId() != null ? robot.getGroupId() : firstGroupOrNull(requester),
                requester.userId(),
                "ROBOT",
                "GRIPPER_COMMAND",
                auditContent,
                Severity.INFO);

        return new GripperCommandResponse(
                robot.getRobotId(),
                gripper.getGripperId(),
                assignment.getRobotGripperAssignmentId(),
                req.width(),
                req.force(),
                req.speed(),
                "MQTT",
                now);
    }

    private void validateParameters(GripperCommandRequest req, GripperModel model) {
        BigDecimal width = req.width();
        BigDecimal force = req.force();
        BigDecimal speed = req.speed();

        if (width == null || width.signum() < 0) {
            throw new DomainException(ErrorCode.ROBOT_002, "width must be non-negative");
        }
        if (force == null || force.signum() < 0) {
            throw new DomainException(ErrorCode.ROBOT_002, "force must be non-negative");
        }
        if (speed == null || speed.signum() < 0) {
            throw new DomainException(ErrorCode.ROBOT_002, "speed must be non-negative");
        }

        // width: 0 ~ stroke_mm
        if (model.getStrokeMm() != null && width.compareTo(BigDecimal.valueOf(model.getStrokeMm())) > 0) {
            throw new DomainException(ErrorCode.ROBOT_002,
                    "width " + width + " exceeds stroke_mm " + model.getStrokeMm());
        }
        // force: grip_force_min_n ~ grip_force_max_n
        if (model.getGripForceMinN() != null && force.compareTo(model.getGripForceMinN()) < 0) {
            throw new DomainException(ErrorCode.ROBOT_002,
                    "force " + force + " below grip_force_min_n " + model.getGripForceMinN());
        }
        if (model.getGripForceMaxN() != null && force.compareTo(model.getGripForceMaxN()) > 0) {
            throw new DomainException(ErrorCode.ROBOT_002,
                    "force " + force + " exceeds grip_force_max_n " + model.getGripForceMaxN());
        }
        // speed: grip_speed_min_mm_s ~ grip_speed_max_mm_s
        if (model.getGripSpeedMinMmS() != null && speed.compareTo(BigDecimal.valueOf(model.getGripSpeedMinMmS())) < 0) {
            throw new DomainException(ErrorCode.ROBOT_002,
                    "speed " + speed + " below grip_speed_min_mm_s " + model.getGripSpeedMinMmS());
        }
        if (model.getGripSpeedMaxMmS() != null && speed.compareTo(BigDecimal.valueOf(model.getGripSpeedMaxMmS())) > 0) {
            throw new DomainException(ErrorCode.ROBOT_002,
                    "speed " + speed + " exceeds grip_speed_max_mm_s " + model.getGripSpeedMaxMmS());
        }
    }

    private Robot loadInScope(JwtClaims requester, Long robotId) {
        Robot robot = robotRepository.findById(robotId)
                .orElseThrow(() -> new DomainException(ErrorCode.ROBOT_001));
        if (robot.isDeleted()) {
            throw new DomainException(ErrorCode.ROBOT_001);
        }
        if (!"admin".equals(requester.authority())) {
            List<Long> groups = nonNull(requester.groups());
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

    private static <T> List<T> nonNull(List<T> list) {
        return list == null ? List.of() : list;
    }
}
