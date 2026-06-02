package com.omnikit.gripper.service;

import com.omnikit.common.exception.DomainException;
import com.omnikit.common.exception.ErrorCode;
import com.omnikit.common.id.IdGenerator;
import com.omnikit.common.idempotency.IdempotencyScope;
import com.omnikit.common.idempotency.IdempotencyService;
import com.omnikit.common.jwt.JwtClaims;
import com.omnikit.common.userlog.UserLogService;
import com.omnikit.common.userlog.UserLogService.Severity;
import com.omnikit.websocket.WsBroadcaster;
import com.omnikit.gripper.dto.GripperAssignmentResponse;
import com.omnikit.gripper.dto.GripperAttachRequest;
import com.omnikit.gripper.dto.GripperDetachRequest;
import com.omnikit.gripper.entity.Gripper;
import com.omnikit.gripper.entity.GripperModel;
import com.omnikit.gripper.entity.RobotGripperAssignment;
import com.omnikit.gripper.repository.GripperModelRepository;
import com.omnikit.gripper.repository.GripperRepository;
import com.omnikit.gripper.repository.RobotGripperAssignmentRepository;
import com.omnikit.robot.entity.OperationStatus;
import com.omnikit.robot.entity.Robot;
import com.omnikit.robot.entity.RobotStatus;
import com.omnikit.robot.repository.RobotRepository;
import com.omnikit.robot.repository.RobotStatusRepository;
import jakarta.persistence.EntityManager;
import jakarta.persistence.PersistenceContext;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

/**
 * GRIPPER-007 / GRIPPER-008 — 로봇-그리퍼 부착·탈착 이벤트.
 *
 * <p>두 EP 모두 다음을 공유한다:
 * <ul>
 *   <li>권한: admin(사이트)/manager·operator(그룹) — 스코프 위반 {@code AUTH_009}</li>
 *   <li>사전 조건: 로봇이 반드시 {@code MAINTENANCE} 상태 (안전 가드) — 위반 {@code ROBOT_002}</li>
 *   <li>Idempotency-Key 필수, confirmText 필수</li>
 *   <li>이벤트 row 는 append-only → {@code robot_gripper_assignment} INSERT,
 *       {@code robot_status.robot_gripper_assignment_id} 를 새 이벤트로 갱신</li>
 *   <li>Audit: {@code log_type='ROBOT'}, {@code title='GRIPPER_ATTACH/DETACH'}</li>
 * </ul>
 */
@Service
@RequiredArgsConstructor
public class GripperAttachmentService {

    private static final String CONFIRM_ATTACH = "ATTACH_GRIPPER";
    private static final String CONFIRM_DETACH = "DETACH_GRIPPER";

    private final RobotRepository robotRepository;
    private final RobotStatusRepository robotStatusRepository;
    private final GripperRepository gripperRepository;
    private final GripperModelRepository gripperModelRepository;
    private final RobotGripperAssignmentRepository robotGripperAssignmentRepository;
    private final IdempotencyService idempotencyService;
    private final UserLogService userLogService;
    private final WsBroadcaster wsBroadcaster;

    @PersistenceContext
    private EntityManager entityManager;

    @Transactional
    public GripperAssignmentResponse attach(JwtClaims requester, Long robotId,
                                            GripperAttachRequest req, String idempotencyKey) {
        if (req == null || !CONFIRM_ATTACH.equals(req.confirmText())) {
            throw new DomainException(ErrorCode.SEC_001, "confirmText must be " + CONFIRM_ATTACH);
        }
        return idempotencyService.execute(
                IdempotencyScope.GRIPPER_ATTACH,
                requester.userId(),
                idempotencyKey,
                GripperAssignmentResponse.class,
                () -> attachTransactional(requester, robotId, req.gripperId()));
    }

    @Transactional(propagation = Propagation.REQUIRES_NEW)
    public GripperAssignmentResponse attachTransactional(JwtClaims requester, Long robotId, Long gripperId) {
        Robot robot = loadRobotInScope(requester, robotId);
        RobotStatus status = robotStatusRepository.findById(robotId)
                .orElseThrow(() -> new DomainException(ErrorCode.ROBOT_002, "robot_status missing"));
        requireMaintenance(status);

        // 현재 부착 상태 검증
        Long currentAssignmentId = status.getRobotGripperAssignmentId();
        if (currentAssignmentId != null) {
            RobotGripperAssignment current = robotGripperAssignmentRepository.findById(currentAssignmentId).orElse(null);
            if (current != null && current.isAttached()) {
                throw new DomainException(ErrorCode.GRIPPER_004, "Gripper already attached");
            }
        }

        // 대상 그리퍼 검증
        Gripper gripper = gripperRepository.findById(gripperId)
                .orElseThrow(() -> new DomainException(ErrorCode.GRIPPER_001));
        if (gripper.isDeleted()) {
            throw new DomainException(ErrorCode.GRIPPER_001);
        }
        Long siteId = requester.siteId();
        if (siteId == null || !siteId.equals(gripper.getSiteId())) {
            throw new DomainException(ErrorCode.GRIPPER_001);
        }

        // 점유 검증: 다른 로봇이 같은 그리퍼를 attach(work_type=true) 한 상태인지
        Number occupiedRobotId = (Number) entityManager.createNativeQuery(
                "SELECT rs.robot_id FROM robot_status rs "
                        + "JOIN robot_gripper_assignment a ON rs.robot_gripper_assignment_id = a.robot_gripper_assignment_id "
                        + "WHERE a.gripper_id = :gripperId AND a.work_type = true AND rs.robot_id <> :robotId "
                        + "LIMIT 1")
                .setParameter("gripperId", gripperId)
                .setParameter("robotId", robotId)
                .getResultStream().findFirst().map(o -> (Number) o).orElse(null);
        if (occupiedRobotId != null) {
            throw new DomainException(ErrorCode.GRIPPER_005,
                    "Gripper occupied by robot " + occupiedRobotId.longValue());
        }

        // INSERT assignment + UPDATE robot_status
        long assignmentId = IdGenerator.nextId();
        RobotGripperAssignment assignment = RobotGripperAssignment.newEvent(
                assignmentId, robotId, gripperId, requester.userId(), /* attach */ true);
        robotGripperAssignmentRepository.save(assignment);

        entityManager.createNativeQuery(
                "UPDATE robot_status SET robot_gripper_assignment_id = :aid, user_id = :uid, updated_at = now() "
                        + "WHERE robot_id = :robotId")
                .setParameter("aid", assignmentId)
                .setParameter("uid", requester.userId())
                .setParameter("robotId", robotId)
                .executeUpdate();

        Map<String, Object> audit = new LinkedHashMap<>();
        audit.put("robotId", robotId);
        audit.put("gripperId", gripperId);
        audit.put("assignmentId", assignmentId);
        userLogService.safeLog(
                robot.getGroupId() != null ? robot.getGroupId() : firstGroupOrNull(requester),
                requester.userId(),
                "ROBOT",
                "GRIPPER_ATTACH",
                audit,
                Severity.INFO);

        wsBroadcaster.broadcastRobotStatus(robotId);

        GripperModel model = gripperModelRepository.findById(gripper.getGripperModelId()).orElse(null);
        return buildResponse(assignment, gripper, model, "ATTACH");
    }

    @Transactional
    public GripperAssignmentResponse detach(JwtClaims requester, Long robotId,
                                            GripperDetachRequest req, String idempotencyKey) {
        if (req == null || !CONFIRM_DETACH.equals(req.confirmText())) {
            throw new DomainException(ErrorCode.SEC_001, "confirmText must be " + CONFIRM_DETACH);
        }
        return idempotencyService.execute(
                IdempotencyScope.GRIPPER_DETACH,
                requester.userId(),
                idempotencyKey,
                GripperAssignmentResponse.class,
                () -> detachTransactional(requester, robotId));
    }

    @Transactional(propagation = Propagation.REQUIRES_NEW)
    public GripperAssignmentResponse detachTransactional(JwtClaims requester, Long robotId) {
        Robot robot = loadRobotInScope(requester, robotId);
        RobotStatus status = robotStatusRepository.findById(robotId)
                .orElseThrow(() -> new DomainException(ErrorCode.ROBOT_002, "robot_status missing"));
        requireMaintenance(status);

        Long currentAssignmentId = status.getRobotGripperAssignmentId();
        if (currentAssignmentId == null) {
            throw new DomainException(ErrorCode.ROBOT_013, "Gripper not attached");
        }
        RobotGripperAssignment current = robotGripperAssignmentRepository.findById(currentAssignmentId)
                .orElseThrow(() -> new DomainException(ErrorCode.ROBOT_013, "Assignment missing"));
        if (!current.isAttached()) {
            throw new DomainException(ErrorCode.ROBOT_013, "Already detached");
        }

        Long gripperId = current.getGripperId();
        long assignmentId = IdGenerator.nextId();
        RobotGripperAssignment detach = RobotGripperAssignment.newEvent(
                assignmentId, robotId, gripperId, requester.userId(), /* attach */ false);
        robotGripperAssignmentRepository.save(detach);

        entityManager.createNativeQuery(
                "UPDATE robot_status SET robot_gripper_assignment_id = NULL, user_id = :uid, updated_at = now() "
                        + "WHERE robot_id = :robotId")
                .setParameter("uid", requester.userId())
                .setParameter("robotId", robotId)
                .executeUpdate();

        Map<String, Object> audit = new LinkedHashMap<>();
        audit.put("robotId", robotId);
        audit.put("gripperId", gripperId);
        audit.put("assignmentId", assignmentId);
        userLogService.safeLog(
                robot.getGroupId() != null ? robot.getGroupId() : firstGroupOrNull(requester),
                requester.userId(),
                "ROBOT",
                "GRIPPER_DETACH",
                audit,
                Severity.INFO);

        wsBroadcaster.broadcastRobotStatus(robotId);

        Gripper gripper = gripperRepository.findById(gripperId).orElse(null);
        GripperModel model = gripper == null ? null
                : gripperModelRepository.findById(gripper.getGripperModelId()).orElse(null);
        return buildResponse(detach, gripper, model, "DETACH");
    }

    private GripperAssignmentResponse buildResponse(RobotGripperAssignment a, Gripper gripper,
                                                    GripperModel model, String workTypeLabel) {
        GripperAssignmentResponse.GripperSummaryNested nested = null;
        if (gripper != null) {
            nested = new GripperAssignmentResponse.GripperSummaryNested(
                    gripper.getGripperId(),
                    gripper.getSerialNumber(),
                    model == null ? null : new GripperAssignmentResponse.GripperSummaryNested.ModelLabel(
                            model.getManufacturer(), model.getModelName()));
        }
        return new GripperAssignmentResponse(
                a.getRobotGripperAssignmentId(),
                a.getRobotId(),
                a.getGripperId(),
                workTypeLabel,
                a.getUserId(),
                a.getCreatedAt(),
                nested);
    }

    private void requireMaintenance(RobotStatus status) {
        if (status.getOperationStatus() != OperationStatus.MAINTENANCE) {
            throw new DomainException(ErrorCode.ROBOT_002,
                    "Robot must be in MAINTENANCE — current " + status.getOperationStatus());
        }
    }

    private Robot loadRobotInScope(JwtClaims requester, Long robotId) {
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
