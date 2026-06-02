package com.omnikit.gripper.service;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.omnikit.common.exception.DomainException;
import com.omnikit.common.exception.ErrorCode;
import com.omnikit.common.id.IdGenerator;
import com.omnikit.common.jwt.JwtClaims;
import com.omnikit.gripper.dto.GripperModelCreateRequest;
import com.omnikit.gripper.dto.GripperModelDeleteRequest;
import com.omnikit.gripper.dto.GripperModelUpdateRequest;
import com.omnikit.gripper.dto.GripperModelView;
import com.omnikit.gripper.entity.GripperModel;
import com.omnikit.gripper.repository.GripperModelRepository;
import com.omnikit.gripper.repository.GripperRepository;
import jakarta.persistence.criteria.Predicate;
import java.math.BigDecimal;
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
 * GRIPPER-MODEL-001~005 — 그리퍼 모델 마스터 CRUD.
 *
 * <p>{@code gripWidthRangesJson} 은 JSONB. DTO 는 Object 로 받고 service 가 ObjectMapper 로 String 변환 후 저장,
 * 응답 시 String → Object 역변환.
 */
@Service
@RequiredArgsConstructor
public class GripperModelService {

    private static final String CONFIRM_DELETE = "DELETE_GRIPPER_MODEL";

    private final GripperModelRepository gripperModelRepository;
    private final GripperRepository gripperRepository;
    private final ObjectMapper objectMapper;

    @Transactional(readOnly = true)
    public Page<GripperModelView> list(JwtClaims requester, String keyword, boolean includeDeleted, Pageable pageable) {
        if (includeDeleted && !"admin".equals(requester.authority())) {
            throw new DomainException(ErrorCode.AUTH_009, "includeDeleted is admin-only");
        }
        Specification<GripperModel> spec = (root, q, cb) -> {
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
        return gripperModelRepository.findAll(spec, pageable).map(m -> toView(m, false));
    }

    @Transactional(readOnly = true)
    public GripperModelView detail(JwtClaims requester, Long gripperModelId) {
        GripperModel m = gripperModelRepository.findById(gripperModelId)
                .orElseThrow(() -> new DomainException(ErrorCode.GRIPPER_MODEL_001));
        if (m.isDeleted()) {
            throw new DomainException(ErrorCode.GRIPPER_MODEL_001);
        }
        return toView(m, true);
    }

    @Transactional
    public GripperModelView create(JwtClaims requester, GripperModelCreateRequest req) {
        requireAdmin(requester);
        validateRanges(req.gripForceMinN(), req.gripForceMaxN(),
                req.gripSpeedMinMmS(), req.gripSpeedMaxMmS());

        if (gripperModelRepository.existsByManufacturerAndModelNameAndDeletedAtIsNull(
                req.manufacturer(), req.modelName())) {
            throw new DomainException(ErrorCode.GRIPPER_MODEL_002);
        }

        GripperModel m = GripperModel.newRegistration(
                IdGenerator.nextId(),
                req.manufacturer(), req.modelName(),
                req.payloadForceFitKg(), req.strokeMm(),
                req.gripForceMinN(), req.gripForceMaxN(),
                req.gripSpeedMinMmS(), req.gripSpeedMaxMmS(),
                serializeJson(req.gripWidthRangesJson()),
                req.weightKg(), req.mountType());
        gripperModelRepository.saveAndFlush(m);
        return toView(m, true);
    }

    @Transactional
    public GripperModelView update(JwtClaims requester, Long gripperModelId, GripperModelUpdateRequest req) {
        requireAdmin(requester);
        GripperModel m = gripperModelRepository.findById(gripperModelId)
                .orElseThrow(() -> new DomainException(ErrorCode.GRIPPER_MODEL_001));
        if (m.isDeleted()) {
            throw new DomainException(ErrorCode.GRIPPER_MODEL_001);
        }

        BigDecimal effectiveMin = req.gripForceMinN() != null ? req.gripForceMinN() : m.getGripForceMinN();
        BigDecimal effectiveMax = req.gripForceMaxN() != null ? req.gripForceMaxN() : m.getGripForceMaxN();
        Integer effectiveSpeedMin = req.gripSpeedMinMmS() != null ? req.gripSpeedMinMmS() : m.getGripSpeedMinMmS();
        Integer effectiveSpeedMax = req.gripSpeedMaxMmS() != null ? req.gripSpeedMaxMmS() : m.getGripSpeedMaxMmS();
        validateRanges(effectiveMin, effectiveMax, effectiveSpeedMin, effectiveSpeedMax);

        String newManufacturer = req.manufacturer() != null ? req.manufacturer() : m.getManufacturer();
        String newModelName = req.modelName() != null ? req.modelName() : m.getModelName();
        boolean nameChanged = !newManufacturer.equals(m.getManufacturer()) || !newModelName.equals(m.getModelName());
        if (nameChanged
                && gripperModelRepository.existsByManufacturerAndModelNameAndDeletedAtIsNullAndGripperModelIdNot(
                        newManufacturer, newModelName, gripperModelId)) {
            throw new DomainException(ErrorCode.GRIPPER_MODEL_002);
        }

        m.updateMeta(
                req.manufacturer(), req.modelName(),
                req.payloadForceFitKg(), req.strokeMm(),
                req.gripForceMinN(), req.gripForceMaxN(),
                req.gripSpeedMinMmS(), req.gripSpeedMaxMmS(),
                req.gripWidthRangesJson() != null ? serializeJson(req.gripWidthRangesJson()) : null,
                req.weightKg(), req.mountType());
        gripperModelRepository.saveAndFlush(m);
        return toView(m, true);
    }

    @Transactional
    public GripperModelView delete(JwtClaims requester, Long gripperModelId, GripperModelDeleteRequest req) {
        requireAdmin(requester);
        if (req == null || !CONFIRM_DELETE.equals(req.confirmText())) {
            throw new DomainException(ErrorCode.SEC_001, "confirmText must be " + CONFIRM_DELETE);
        }
        GripperModel m = gripperModelRepository.findById(gripperModelId)
                .orElseThrow(() -> new DomainException(ErrorCode.GRIPPER_MODEL_001));
        if (m.isDeleted()) {
            throw new DomainException(ErrorCode.GRIPPER_MODEL_001);
        }
        if (gripperRepository.existsByGripperModelIdAndDeletedAtIsNull(gripperModelId)) {
            throw new DomainException(ErrorCode.RESOURCE_001, "Gripper model is in use by active grippers");
        }
        m.softDelete(OffsetDateTime.now());
        gripperModelRepository.saveAndFlush(m);
        return toView(m, true);
    }

    private void validateRanges(BigDecimal forceMin, BigDecimal forceMax,
                                Integer speedMin, Integer speedMax) {
        if (forceMin != null && forceMax != null && forceMin.compareTo(forceMax) > 0) {
            throw new DomainException(ErrorCode.GRIPPER_MODEL_003,
                    "gripForceMinN must be <= gripForceMaxN");
        }
        if (speedMin != null && speedMax != null && speedMin > speedMax) {
            throw new DomainException(ErrorCode.GRIPPER_MODEL_003,
                    "gripSpeedMinMmS must be <= gripSpeedMaxMmS");
        }
    }

    private String serializeJson(Object value) {
        try {
            return objectMapper.writeValueAsString(value);
        } catch (JsonProcessingException e) {
            throw new DomainException(ErrorCode.GRIPPER_MODEL_003,
                    "gripWidthRangesJson serialize failed: " + e.getMessage());
        }
    }

    private Object deserializeJson(String json) {
        if (json == null || json.isBlank()) return null;
        try {
            return objectMapper.readValue(json, Object.class);
        } catch (JsonProcessingException e) {
            return json; // 폴백: 원본 문자열 그대로
        }
    }

    private GripperModelView toView(GripperModel m, boolean withTimestamps) {
        return new GripperModelView(
                m.getGripperModelId(),
                m.getManufacturer(),
                m.getModelName(),
                m.getPayloadForceFitKg(),
                m.getStrokeMm(),
                m.getGripForceMinN(),
                m.getGripForceMaxN(),
                m.getGripSpeedMinMmS(),
                m.getGripSpeedMaxMmS(),
                deserializeJson(m.getGripWidthRangesJson()),
                m.getWeightKg(),
                m.getMountType(),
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
