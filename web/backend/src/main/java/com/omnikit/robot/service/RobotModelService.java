package com.omnikit.robot.service;

import com.omnikit.common.exception.DomainException;
import com.omnikit.common.exception.ErrorCode;
import com.omnikit.common.id.IdGenerator;
import com.omnikit.common.jwt.JwtClaims;
import com.omnikit.robot.dto.RobotModelCreateRequest;
import com.omnikit.robot.dto.RobotModelDeleteRequest;
import com.omnikit.robot.dto.RobotModelUpdateRequest;
import com.omnikit.robot.dto.RobotModelView;
import com.omnikit.robot.entity.RobotModel;
import com.omnikit.robot.repository.RobotModelRepository;
import com.omnikit.robot.repository.RobotRepository;
import jakarta.persistence.criteria.Predicate;
import java.time.OffsetDateTime;
import java.util.ArrayList;
import java.util.List;
import lombok.RequiredArgsConstructor;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.domain.Specification;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/**
 * MODEL-001~005 — 로봇 모델 마스터 CRUD.
 *
 * <p>조회는 사이트 전 멤버, 변경은 admin 전용. {@code includeDeleted=true} 는 admin 만.
 * 활성 (manufacturer, modelName) 중복은 {@code uq_robot_model_name_active} 부분 인덱스 + 사전 검사 (ROBOT_006 충돌 응답).
 */
@Service
@RequiredArgsConstructor
public class RobotModelService {

    private static final String CONFIRM_DELETE = "DELETE_ROBOT_MODEL";

    private final RobotModelRepository robotModelRepository;
    private final RobotRepository robotRepository;

    @Transactional(readOnly = true)
    public Page<RobotModelView> list(JwtClaims requester, String keyword, boolean includeDeleted, Pageable pageable) {
        boolean isAdmin = "admin".equals(requester.authority());
        if (includeDeleted && !isAdmin) {
            throw new DomainException(ErrorCode.AUTH_009, "includeDeleted is admin-only");
        }
        Specification<RobotModel> spec = (root, q, cb) -> {
            List<Predicate> p = new ArrayList<>();
            if (!includeDeleted) p.add(cb.isNull(root.get("deletedAt")));
            if (keyword != null && !keyword.isBlank()) {
                String like = "%" + keyword.trim().toLowerCase() + "%";
                p.add(cb.or(
                        cb.like(cb.lower(root.get("manufacturer")), like),
                        cb.like(cb.lower(root.get("modelName")), like)));
            }
            return cb.and(p.toArray(new Predicate[0]));
        };
        return robotModelRepository.findAll(spec, pageable)
                .map(m -> toView(m, false));
    }

    @Transactional(readOnly = true)
    public RobotModelView detail(JwtClaims requester, Long robotModelId) {
        RobotModel m = robotModelRepository.findById(robotModelId)
                .orElseThrow(() -> new DomainException(ErrorCode.ROBOT_006));
        if (m.isDeleted()) {
            throw new DomainException(ErrorCode.ROBOT_006);
        }
        return toView(m, true);
    }

    @Transactional
    public RobotModelView create(JwtClaims requester, RobotModelCreateRequest req) {
        requireAdmin(requester);
        if (robotModelRepository.existsByManufacturerAndModelNameAndDeletedAtIsNull(req.manufacturer(), req.modelName())) {
            throw new DomainException(ErrorCode.RESOURCE_001, "(manufacturer, modelName) already exists");
        }
        RobotModel m = RobotModel.newRegistration(
                IdGenerator.nextId(),
                req.manufacturer(), req.modelName(),
                req.payloadKg(), req.weightKg(),
                req.maxTcpSpeedMmS(), req.maxTcpAccelerationMmS2(),
                req.model3dPath());
        robotModelRepository.saveAndFlush(m);
        return toView(m, true);
    }

    @Transactional
    public RobotModelView update(JwtClaims requester, Long robotModelId, RobotModelUpdateRequest req) {
        requireAdmin(requester);
        RobotModel m = robotModelRepository.findById(robotModelId)
                .orElseThrow(() -> new DomainException(ErrorCode.ROBOT_006));
        if (m.isDeleted()) {
            throw new DomainException(ErrorCode.ROBOT_006);
        }

        String newManufacturer = req.manufacturer() != null ? req.manufacturer() : m.getManufacturer();
        String newModelName = req.modelName() != null ? req.modelName() : m.getModelName();
        boolean nameChanged = !newManufacturer.equals(m.getManufacturer()) || !newModelName.equals(m.getModelName());
        if (nameChanged
                && robotModelRepository.existsByManufacturerAndModelNameAndDeletedAtIsNullAndRobotModelIdNot(
                        newManufacturer, newModelName, robotModelId)) {
            throw new DomainException(ErrorCode.ROBOT_006, "(manufacturer, modelName) already exists");
        }

        m.updateMeta(
                req.manufacturer(), req.modelName(),
                req.payloadKg(), req.weightKg(),
                req.maxTcpSpeedMmS(), req.maxTcpAccelerationMmS2(),
                req.model3dPath());
        robotModelRepository.saveAndFlush(m);
        return toView(m, true);
    }

    @Transactional
    public RobotModelView delete(JwtClaims requester, Long robotModelId, RobotModelDeleteRequest req) {
        requireAdmin(requester);
        if (req == null || !CONFIRM_DELETE.equals(req.confirmText())) {
            throw new DomainException(ErrorCode.SEC_001, "confirmText must be " + CONFIRM_DELETE);
        }
        RobotModel m = robotModelRepository.findById(robotModelId)
                .orElseThrow(() -> new DomainException(ErrorCode.ROBOT_006));
        if (m.isDeleted()) {
            throw new DomainException(ErrorCode.ROBOT_006);
        }
        if (robotRepository.existsByRobotModelIdAndDeletedAtIsNull(robotModelId)) {
            throw new DomainException(ErrorCode.RESOURCE_001, "Robot model is in use by active robots");
        }
        m.softDelete(OffsetDateTime.now());
        robotModelRepository.saveAndFlush(m);
        return toView(m, true);
    }

    private RobotModelView toView(RobotModel m, boolean withTimestamps) {
        return new RobotModelView(
                m.getRobotModelId(),
                m.getManufacturer(),
                m.getModelName(),
                m.getPayloadKg(),
                m.getWeightKg(),
                m.getMaxTcpSpeedMmS(),
                m.getMaxTcpAccelerationMmS2(),
                m.getModel3dPath(),
                m.getDeletedAt(),
                withTimestamps ? m.getCreatedAt() : null,
                withTimestamps ? m.getUpdatedAt() : null);
    }

    private static void requireAdmin(JwtClaims requester) {
        if (!"admin".equals(requester.authority())) {
            throw new DomainException(ErrorCode.AUTH_009, "admin only");
        }
    }
}
