package com.omnikit.robot.service;

import com.omnikit.auth.entity.User;
import com.omnikit.auth.repository.UserRepository;
import com.omnikit.common.exception.DomainException;
import com.omnikit.common.exception.ErrorCode;
import com.omnikit.common.jwt.JwtClaims;
import com.omnikit.common.userlog.UserLogService;
import com.omnikit.common.userlog.UserLogService.Severity;
import com.omnikit.gripper.entity.Gripper;
import com.omnikit.gripper.entity.GripperModel;
import com.omnikit.gripper.entity.GripperStatus;
import com.omnikit.gripper.entity.RobotGripperAssignment;
import com.omnikit.gripper.repository.GripperModelRepository;
import com.omnikit.gripper.repository.GripperRepository;
import com.omnikit.gripper.repository.GripperStatusRepository;
import com.omnikit.gripper.repository.RobotGripperAssignmentRepository;
import com.omnikit.robot.dto.RobotDeleteRequest;
import com.omnikit.robot.dto.RobotDeleteResponse;
import com.omnikit.robot.dto.RobotDetail;
import com.omnikit.robot.dto.RobotStatusView;
import com.omnikit.robot.dto.RobotSummary;
import com.omnikit.robot.dto.RobotUpdateRequest;
import com.omnikit.robot.dto.RobotUpdateResponse;
import com.omnikit.robot.entity.OperationStatus;
import com.omnikit.robot.entity.Robot;
import com.omnikit.robot.entity.RobotModel;
import com.omnikit.robot.entity.RobotStatus;
import com.omnikit.robot.repository.RobotModelRepository;
import com.omnikit.robot.repository.RobotRepository;
import com.omnikit.robot.repository.RobotStatusRepository;
import jakarta.persistence.criteria.Predicate;
import java.time.OffsetDateTime;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.function.Function;
import java.util.stream.Collectors;
import lombok.RequiredArgsConstructor;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.PageImpl;
import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.domain.Specification;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/**
 * ROBOT-001/002/003 조회 서비스.
 *
 * <p>권한 스코프 (정책 user-D, RG-1):
 * <ul>
 *   <li>admin: 사이트 범위 전체 (1차 MVP 단일 사이트 가정 user-3-b → group 필터 없음)</li>
 *   <li>manager/operator: {@code robot.group_id} ∈ JWT.groups (NULL 그룹 로봇은 매니저/오퍼레이터에게 안 보임)</li>
 * </ul>
 *
 * <p>{@code includeDeleted} 는 ROBOT-001 admin 만 의미. ROBOT-002/003 은 soft-delete 로봇 비공개.
 */
@Service
@RequiredArgsConstructor
public class RobotService {

    private final RobotRepository robotRepository;
    private final RobotStatusRepository robotStatusRepository;
    private final RobotModelRepository robotModelRepository;
    private final GripperRepository gripperRepository;
    private final GripperModelRepository gripperModelRepository;
    private final GripperStatusRepository gripperStatusRepository;
    private final RobotGripperAssignmentRepository robotGripperAssignmentRepository;
    private final UserRepository userRepository;
    private final UserLogService userLogService;

    @Transactional(readOnly = true)
    public Page<RobotSummary> list(JwtClaims requester, RobotQuery query, Pageable pageable) {
        boolean isAdmin = "admin".equals(requester.authority());
        List<Long> scopedGroups = isAdmin ? List.of() : nonNull(requester.groups());

        if (!isAdmin && scopedGroups.isEmpty()) {
            return Page.empty(pageable);
        }

        Specification<Robot> spec = (root, q, cb) -> {
            List<Predicate> p = new ArrayList<>();

            if (!(isAdmin && query.includeDeleted())) {
                p.add(cb.isNull(root.get("deletedAt")));
            }

            if (!isAdmin) {
                p.add(root.get("groupId").in(scopedGroups));
            } else if (query.groupId() != null) {
                p.add(cb.equal(root.get("groupId"), query.groupId()));
            }

            if (query.keyword() != null && !query.keyword().isBlank()) {
                String like = "%" + query.keyword().trim().toLowerCase() + "%";
                p.add(cb.or(
                        cb.like(cb.lower(root.get("name")), like),
                        cb.like(cb.lower(root.get("serialNumber")), like)));
            }

            return cb.and(p.toArray(new Predicate[0]));
        };

        Page<Robot> robotsPage = robotRepository.findAll(spec, pageable);
        List<Robot> robots = robotsPage.getContent();
        if (robots.isEmpty()) {
            return new PageImpl<>(List.of(), pageable, robotsPage.getTotalElements());
        }

        List<Long> robotIds = robots.stream().map(Robot::getRobotId).toList();
        List<Long> modelIds = robots.stream().map(Robot::getRobotModelId).distinct().toList();

        Map<Long, RobotStatus> statuses = robotStatusRepository.findAllById(robotIds).stream()
                .collect(Collectors.toMap(RobotStatus::getRobotId, Function.identity()));
        Map<Long, RobotModel> models = robotModelRepository.findAllById(modelIds).stream()
                .collect(Collectors.toMap(RobotModel::getRobotModelId, Function.identity()));

        List<RobotSummary> mapped = robots.stream()
                .filter(r -> applyStatusFilters(query, statuses.get(r.getRobotId())))
                .map(r -> toSummary(r, statuses.get(r.getRobotId()), models.get(r.getRobotModelId())))
                .toList();

        return new PageImpl<>(mapped, pageable, robotsPage.getTotalElements());
    }

    @Transactional(readOnly = true)
    public RobotDetail detail(JwtClaims requester, Long robotId) {
        Robot robot = loadInScope(requester, robotId);
        RobotStatus status = robotStatusRepository.findById(robotId).orElse(null);
        RobotModel model = robotModelRepository.findById(robot.getRobotModelId()).orElse(null);

        RobotSummary base = toSummary(robot, status, model);

        RobotDetail.ModelDetail modelDetail = model == null ? null : new RobotDetail.ModelDetail(
                model.getRobotModelId(),
                model.getManufacturer(),
                model.getModelName(),
                model.getPayloadKg(),
                model.getWeightKg(),
                model.getMaxTcpSpeedMmS(),
                model.getMaxTcpAccelerationMmS2(),
                model.getModel3dPath());

        RobotDetail.AttachedGripper attached = resolveAttachedGripperForDetail(status);

        return new RobotDetail(
                base.robotId(),
                base.groupId(),
                base.robotModelId(),
                base.model(),
                base.name(),
                base.serialNumber(),
                base.mqttTopic(),
                base.firmwareVersion(),
                base.installedAt(),
                base.lastMaintenanceAt(),
                base.connectionStatus(),
                base.operationStatus(),
                base.statusUpdatedAt(),
                base.deletedAt(),
                robot.getCreatedAt(),
                robot.getUpdatedAt(),
                modelDetail,
                attached);
    }

    /**
     * ROBOT-008 — 표시명 수정. admin(사이트)/manager(자기 그룹) 만. operator 는 {@code AUTH_009}.
     *
     * <p>같은 그룹 내 활성 로봇 이름 충돌은 사전 검사 후 {@code ROBOT_005} 로 거부.
     */
    @Transactional
    public RobotUpdateResponse update(JwtClaims requester, Long robotId, RobotUpdateRequest req) {
        if ("operator".equals(requester.authority())) {
            throw new DomainException(ErrorCode.AUTH_009, "operator cannot rename robot");
        }
        Robot robot = loadInScope(requester, robotId);

        // 같은 그룹 내 이름 충돌 검사 (NULL 그룹은 사이트 풀이라 인덱스 부재 → skip)
        if (robot.getGroupId() != null
                && robotRepository.existsByGroupIdAndNameAndDeletedAtIsNullAndRobotIdNot(
                        robot.getGroupId(), req.name(), robot.getRobotId())) {
            throw new DomainException(ErrorCode.ROBOT_005, "Robot name already used in group");
        }

        robot.rename(req.name());
        // UpdateTimestamp 적용 — flush 후 updatedAt 반영
        robotRepository.saveAndFlush(robot);

        RobotModel model = robotModelRepository.findById(robot.getRobotModelId()).orElse(null);
        return new RobotUpdateResponse(
                robot.getRobotId(),
                robot.getGroupId(),
                robot.getRobotModelId(),
                model == null ? null : new RobotSummary.Model(model.getManufacturer(), model.getModelName()),
                robot.getName(),
                robot.getSerialNumber(),
                robot.getUpdatedAt());
    }

    /**
     * ROBOT-009 admin soft delete. {@code confirmText="DELETE_ROBOT"} 필수.
     *
     * <p>실행 이력 보존을 위해 {@code deleted_at} 만 갱신. 실행 중 작업 연결 가드는 JOB 도메인 도입 시 적용.
     */
    @Transactional
    public RobotDeleteResponse delete(JwtClaims requester, Long robotId, RobotDeleteRequest req) {
        if (!"admin".equals(requester.authority())) {
            throw new DomainException(ErrorCode.AUTH_009, "admin only");
        }
        if (req == null || !"DELETE_ROBOT".equals(req.confirmText())) {
            throw new DomainException(ErrorCode.SEC_001, "confirmText must be DELETE_ROBOT");
        }
        Robot robot = robotRepository.findById(robotId)
                .orElseThrow(() -> new DomainException(ErrorCode.ROBOT_001));
        if (robot.isDeleted()) {
            throw new DomainException(ErrorCode.ROBOT_001);
        }

        OffsetDateTime now = OffsetDateTime.now();
        robot.softDelete(now);
        robotRepository.saveAndFlush(robot);

        Map<String, Object> audit = new LinkedHashMap<>();
        audit.put("robotId", robotId);
        audit.put("reason", req.reason());
        audit.put("serialNumber", robot.getSerialNumber());

        userLogService.safeLog(
                robot.getGroupId() != null ? robot.getGroupId() : firstGroupOrNull(requester),
                requester.userId(),
                "ROBOT",
                "DELETE_ROBOT",
                audit,
                Severity.WARN);

        return new RobotDeleteResponse(robotId, now);
    }

    @Transactional(readOnly = true)
    public RobotStatusView status(JwtClaims requester, Long robotId) {
        Robot robot = loadInScope(requester, robotId);
        RobotStatus status = robotStatusRepository.findById(robot.getRobotId()).orElse(null);

        if (status == null) {
            // robot_status 행이 없으면 disconnected/idle 기본값 노출 (운영 시 워커가 채울 때까지)
            return new RobotStatusView(
                    robot.getRobotId(),
                    "DISCONNECTED",
                    OperationStatus.IDLE.name(),
                    null,
                    null,
                    null);
        }

        RobotStatusView.UpdatedBy updatedBy = resolveUpdatedBy(status.getUserId());
        RobotStatusView.AttachedGripper attached = resolveAttachedGripperForStatus(status);

        return new RobotStatusView(
                robot.getRobotId(),
                status.isConnectionStatus() ? "CONNECTED" : "DISCONNECTED",
                status.getOperationStatus().name(),
                status.getUpdatedAt(),
                updatedBy,
                attached);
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

    private RobotDetail.AttachedGripper resolveAttachedGripperForDetail(RobotStatus status) {
        Long assignmentId = status == null ? null : status.getRobotGripperAssignmentId();
        if (assignmentId == null) return null;
        RobotGripperAssignment a = robotGripperAssignmentRepository.findById(assignmentId).orElse(null);
        if (a == null || !a.isAttached()) return null;
        Gripper g = gripperRepository.findById(a.getGripperId()).orElse(null);
        if (g == null) return null;
        GripperModel m = gripperModelRepository.findById(g.getGripperModelId()).orElse(null);
        return new RobotDetail.AttachedGripper(
                g.getGripperId(),
                g.getSerialNumber(),
                m == null ? null : new RobotDetail.AttachedGripper.GripperModelLabel(
                        m.getManufacturer(), m.getModelName()));
    }

    private RobotStatusView.AttachedGripper resolveAttachedGripperForStatus(RobotStatus status) {
        Long assignmentId = status.getRobotGripperAssignmentId();
        if (assignmentId == null) return null;
        RobotGripperAssignment a = robotGripperAssignmentRepository.findById(assignmentId).orElse(null);
        if (a == null || !a.isAttached()) return null;
        Gripper g = gripperRepository.findById(a.getGripperId()).orElse(null);
        if (g == null) return null;
        GripperStatus gs = gripperStatusRepository.findById(g.getGripperId()).orElse(null);
        return new RobotStatusView.AttachedGripper(
                g.getGripperId(),
                g.getSerialNumber(),
                gs == null ? "DISCONNECTED" : (gs.isConnectionStatus() ? "CONNECTED" : "DISCONNECTED"),
                assignmentId);
    }

    private RobotStatusView.UpdatedBy resolveUpdatedBy(UUID userId) {
        if (userId == null) return null;
        User u = userRepository.findById(userId).orElse(null);
        if (u == null) return null;
        return new RobotStatusView.UpdatedBy(u.getUserId().toString(), u.getName());
    }

    private boolean applyStatusFilters(RobotQuery query, RobotStatus status) {
        if (query.operationStatus() == null && query.connectionStatus() == null) return true;
        if (status == null) return false;
        if (query.operationStatus() != null && status.getOperationStatus() != query.operationStatus()) return false;
        if (query.connectionStatus() != null && status.isConnectionStatus() != query.connectionStatus()) return false;
        return true;
    }

    private RobotSummary toSummary(Robot r, RobotStatus s, RobotModel m) {
        return new RobotSummary(
                r.getRobotId(),
                r.getGroupId(),
                r.getRobotModelId(),
                m != null ? new RobotSummary.Model(m.getManufacturer(), m.getModelName()) : null,
                r.getName(),
                r.getSerialNumber(),
                r.getMqttTopic(),
                r.getFirmwareVersion(),
                r.getInstalledAt(),
                r.getLastMaintenanceAt(),
                s != null ? (s.isConnectionStatus() ? "CONNECTED" : "DISCONNECTED") : "DISCONNECTED",
                s != null ? s.getOperationStatus().name() : OperationStatus.IDLE.name(),
                s != null ? s.getUpdatedAt() : null,
                r.getDeletedAt());
    }

    private static <T> List<T> nonNull(List<T> list) {
        return list == null ? List.of() : list;
    }

    private static Long firstGroupOrNull(JwtClaims claims) {
        List<Long> groups = claims.groups();
        return groups == null || groups.isEmpty() ? null : groups.get(0);
    }
}
