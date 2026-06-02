package com.omnikit.gripper.service;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.omnikit.common.exception.DomainException;
import com.omnikit.common.exception.ErrorCode;
import com.omnikit.auth.entity.User;
import com.omnikit.auth.repository.UserRepository;
import com.omnikit.common.id.IdGenerator;
import com.omnikit.common.jwt.JwtClaims;
import com.omnikit.gripper.dto.GripperCreateRequest;
import com.omnikit.gripper.dto.GripperDeleteRequest;
import com.omnikit.gripper.dto.GripperDetail;
import com.omnikit.gripper.dto.GripperSimulatedCreateRequest;
import com.omnikit.gripper.dto.GripperSimulatedResponse;
import com.omnikit.gripper.dto.GripperStatusView;
import com.omnikit.gripper.dto.GripperSummary;
import com.omnikit.gripper.dto.GripperUpdateRequest;
import com.omnikit.gripper.entity.Gripper;
import com.omnikit.gripper.entity.GripperModel;
import com.omnikit.gripper.entity.GripperStatus;
import com.omnikit.gripper.repository.GripperModelRepository;
import com.omnikit.gripper.repository.GripperRepository;
import com.omnikit.gripper.repository.GripperStatusRepository;
import jakarta.persistence.EntityManager;
import jakarta.persistence.PersistenceContext;
import jakarta.persistence.criteria.Predicate;
import java.time.OffsetDateTime;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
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
 * GRIPPER-001~006 — 그리퍼 인스턴스 CRUD.
 *
 * <p>그리퍼는 그룹 소유가 아닌 사이트 공용 풀 자원. {@code site_id} 는 JWT.siteId 로 자동 결정.
 * 등록/SIM 등록 시 {@code gripper_status} 1:1 행 동시 생성 (INSERT 동일 TX).
 *
 * <p>SIM 식별: {@code serial_number} prefix {@code "SIM-"} (SQL 컬럼 부재, 정책 P-ROB-02 대칭).
 */
@Service
@RequiredArgsConstructor
public class GripperService {

    private static final String SIM_PREFIX = "SIM-";
    private static final String CONFIRM_DELETE = "DELETE_GRIPPER";

    private final GripperRepository gripperRepository;
    private final GripperModelRepository gripperModelRepository;
    private final GripperStatusRepository gripperStatusRepository;
    private final UserRepository userRepository;
    private final ObjectMapper objectMapper;

    @PersistenceContext
    private EntityManager entityManager;

    @Transactional(readOnly = true)
    public Page<GripperSummary> list(JwtClaims requester, String connectionStatusFilter, Long gripperModelId,
                                     String keyword, boolean includeDeleted, Pageable pageable) {
        Long siteId = requester.siteId();
        if (siteId == null) return Page.empty(pageable);

        if (includeDeleted && !"admin".equals(requester.authority())) {
            throw new DomainException(ErrorCode.AUTH_009, "includeDeleted is admin-only");
        }

        Specification<Gripper> spec = (root, q, cb) -> {
            List<Predicate> p = new ArrayList<>();
            p.add(cb.equal(root.get("siteId"), siteId));
            if (!includeDeleted) p.add(cb.isNull(root.get("deletedAt")));
            if (gripperModelId != null) p.add(cb.equal(root.get("gripperModelId"), gripperModelId));
            if (keyword != null && !keyword.isBlank()) {
                String like = "%" + keyword.trim().toLowerCase() + "%";
                p.add(cb.like(cb.lower(root.get("serialNumber")), like));
            }
            return cb.and(p.toArray(new Predicate[0]));
        };
        Page<Gripper> grippersPage = gripperRepository.findAll(spec, pageable);
        List<Gripper> grippers = grippersPage.getContent();
        if (grippers.isEmpty()) return new PageImpl<>(List.of(), pageable, grippersPage.getTotalElements());

        Boolean connFilter = parseConnectionStatus(connectionStatusFilter);
        List<Long> gripperIds = grippers.stream().map(Gripper::getGripperId).toList();
        List<Long> modelIds = grippers.stream().map(Gripper::getGripperModelId).distinct().toList();
        Map<Long, GripperStatus> statuses = gripperStatusRepository.findAllById(gripperIds).stream()
                .collect(Collectors.toMap(GripperStatus::getGripperId, Function.identity()));
        Map<Long, GripperModel> models = gripperModelRepository.findAllById(modelIds).stream()
                .collect(Collectors.toMap(GripperModel::getGripperModelId, Function.identity()));

        List<GripperSummary> rows = grippers.stream()
                .filter(g -> connFilter == null
                        || (statuses.get(g.getGripperId()) != null
                            && statuses.get(g.getGripperId()).isConnectionStatus() == connFilter))
                .map(g -> toSummary(g, statuses.get(g.getGripperId()), models.get(g.getGripperModelId())))
                .toList();
        return new PageImpl<>(rows, pageable, grippersPage.getTotalElements());
    }

    @Transactional(readOnly = true)
    public GripperDetail detail(JwtClaims requester, Long gripperId) {
        Gripper g = loadInSite(requester, gripperId, /* includeDeleted */ true);
        GripperStatus s = gripperStatusRepository.findById(gripperId).orElse(null);
        GripperModel m = gripperModelRepository.findById(g.getGripperModelId()).orElse(null);
        return toDetail(g, s, m);
    }

    /**
     * GRIPPER-009 — 그리퍼 연결 상태 단독 조회 (경량 폴링). 다른 사이트는 {@code GRIPPER_001} 로 위장.
     */
    @Transactional(readOnly = true)
    public GripperStatusView status(JwtClaims requester, Long gripperId) {
        // soft-delete 그리퍼도 노출 (이력 추적용)
        Gripper g = loadInSite(requester, gripperId, /* includeDeleted */ true);
        GripperStatus s = gripperStatusRepository.findById(gripperId).orElse(null);

        GripperStatusView.UpdatedBy updatedBy = null;
        if (s != null && s.getUpdatedBy() != null) {
            User u = userRepository.findById(s.getUpdatedBy()).orElse(null);
            if (u != null) {
                updatedBy = new GripperStatusView.UpdatedBy(u.getUserId().toString(), u.getName());
            }
        }

        return new GripperStatusView(
                g.getGripperId(),
                s == null ? "DISCONNECTED" : (s.isConnectionStatus() ? "CONNECTED" : "DISCONNECTED"),
                s == null ? null : s.getUpdatedAt(),
                updatedBy);
    }

    @Transactional
    public GripperDetail create(JwtClaims requester, GripperCreateRequest req) {
        requireAdmin(requester);
        return createInternal(
                requester.siteId(),
                req.gripperModelId(),
                req.serialNumber(),
                req.firmwareVersion(),
                req.isExternalGrip(),
                req.isFingerInward(),
                req.registeredAt(),
                /* initialConnected */ false);
    }

    @Transactional
    public GripperSimulatedResponse createSimulated(JwtClaims requester, GripperSimulatedCreateRequest req) {
        requireAdmin(requester);
        if (!req.serialNumber().startsWith(SIM_PREFIX)) {
            throw new DomainException(ErrorCode.GRIPPER_003,
                    "serialNumber must start with '" + SIM_PREFIX + "'");
        }
        GripperDetail detail = createInternal(
                requester.siteId(),
                req.gripperModelId(),
                req.serialNumber(),
                req.firmwareVersion(),
                req.isExternalGrip(),
                req.isFingerInward(),
                /* registeredAt */ null,
                /* initialConnected */ true);
        return new GripperSimulatedResponse(
                detail.gripperId(),
                detail.gripperModelId(),
                detail.siteId(),
                detail.serialNumber(),
                detail.firmwareVersion(),
                detail.isExternalGrip(),
                detail.isFingerInward(),
                detail.connectionStatus(),
                detail.statusUpdatedAt(),
                detail.registeredAt(),
                /* isSimulated */ true);
    }

    private GripperDetail createInternal(Long siteId, Long gripperModelId, String serialNumber,
                                         String firmwareVersion, String isExternalGrip, String isFingerInward,
                                         OffsetDateTime registeredAt, boolean initialConnected) {
        if (siteId == null) throw new DomainException(ErrorCode.AUTH_002, "site context missing");

        GripperModel model = gripperModelRepository.findById(gripperModelId)
                .orElseThrow(() -> new DomainException(ErrorCode.GRIPPER_MODEL_001));
        if (model.isDeleted()) {
            throw new DomainException(ErrorCode.GRIPPER_MODEL_001);
        }
        if (gripperRepository.existsBySerialNumberAndDeletedAtIsNull(serialNumber)) {
            throw new DomainException(ErrorCode.GRIPPER_002);
        }

        long gripperId = IdGenerator.nextId();
        Gripper g = Gripper.newRegistration(gripperId, gripperModelId, siteId, serialNumber,
                firmwareVersion, isExternalGrip, isFingerInward, registeredAt);
        gripperRepository.save(g);

        OffsetDateTime now = OffsetDateTime.now();
        entityManager.createNativeQuery(
                "INSERT INTO gripper_status (gripper_id, connection_status, updated_at) "
                        + "VALUES (:gripperId, :connected, :now)")
                .setParameter("gripperId", gripperId)
                .setParameter("connected", initialConnected)
                .setParameter("now", now)
                .executeUpdate();

        gripperRepository.flush();
        GripperStatus s = gripperStatusRepository.findById(gripperId).orElse(null);
        return toDetail(g, s, model);
    }

    @Transactional
    public GripperDetail update(JwtClaims requester, Long gripperId, GripperUpdateRequest req) {
        requireAdmin(requester);
        Gripper g = loadInSite(requester, gripperId, /* includeDeleted */ false);

        if (req.serialNumber() != null && !req.serialNumber().equals(g.getSerialNumber())) {
            boolean currentIsSim = g.getSerialNumber() != null && g.getSerialNumber().startsWith(SIM_PREFIX);
            boolean newIsSim = req.serialNumber().startsWith(SIM_PREFIX);
            if (currentIsSim != newIsSim) {
                throw new DomainException(ErrorCode.GRIPPER_003,
                        "SIM- prefix transition is not allowed");
            }
            if (gripperRepository.existsBySerialNumberAndDeletedAtIsNullAndGripperIdNot(req.serialNumber(), gripperId)) {
                throw new DomainException(ErrorCode.GRIPPER_002);
            }
        }

        g.updateMeta(req.serialNumber(), req.firmwareVersion(), req.isExternalGrip(), req.isFingerInward());
        gripperRepository.saveAndFlush(g);

        GripperStatus s = gripperStatusRepository.findById(gripperId).orElse(null);
        GripperModel m = gripperModelRepository.findById(g.getGripperModelId()).orElse(null);
        return toDetail(g, s, m);
    }

    @Transactional
    public GripperDetail delete(JwtClaims requester, Long gripperId, GripperDeleteRequest req) {
        requireAdmin(requester);
        if (req == null || !CONFIRM_DELETE.equals(req.confirmText())) {
            throw new DomainException(ErrorCode.SEC_001, "confirmText must be " + CONFIRM_DELETE);
        }
        Gripper g = loadInSite(requester, gripperId, /* includeDeleted */ false);
        g.softDelete(OffsetDateTime.now());
        gripperRepository.saveAndFlush(g);

        GripperStatus s = gripperStatusRepository.findById(gripperId).orElse(null);
        GripperModel m = gripperModelRepository.findById(g.getGripperModelId()).orElse(null);
        return toDetail(g, s, m);
    }

    private Gripper loadInSite(JwtClaims requester, Long gripperId, boolean includeDeleted) {
        Gripper g = gripperRepository.findById(gripperId)
                .orElseThrow(() -> new DomainException(ErrorCode.GRIPPER_001));
        if (!includeDeleted && g.isDeleted()) {
            throw new DomainException(ErrorCode.GRIPPER_001);
        }
        Long siteId = requester.siteId();
        if (siteId == null || !siteId.equals(g.getSiteId())) {
            // 다른 사이트는 존재 자체를 노출하지 않음
            throw new DomainException(ErrorCode.GRIPPER_001);
        }
        return g;
    }

    private GripperSummary toSummary(Gripper g, GripperStatus s, GripperModel m) {
        return new GripperSummary(
                g.getGripperId(),
                g.getGripperModelId(),
                m == null ? null : new GripperSummary.ModelLabel(m.getManufacturer(), m.getModelName()),
                g.getSiteId(),
                g.getSerialNumber(),
                g.getFirmwareVersion(),
                g.getIsExternalGrip(),
                g.getIsFingerInward(),
                s == null ? "DISCONNECTED" : (s.isConnectionStatus() ? "CONNECTED" : "DISCONNECTED"),
                s == null ? null : s.getUpdatedAt(),
                g.getRegisteredAt(),
                g.getDeletedAt());
    }

    private GripperDetail toDetail(Gripper g, GripperStatus s, GripperModel m) {
        GripperDetail.ModelDetail modelDetail = m == null ? null : new GripperDetail.ModelDetail(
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
                m.getMountType());
        return new GripperDetail(
                g.getGripperId(),
                g.getGripperModelId(),
                g.getSiteId(),
                g.getSerialNumber(),
                g.getFirmwareVersion(),
                g.getIsExternalGrip(),
                g.getIsFingerInward(),
                s == null ? "DISCONNECTED" : (s.isConnectionStatus() ? "CONNECTED" : "DISCONNECTED"),
                s == null ? null : s.getUpdatedAt(),
                g.getRegisteredAt(),
                g.getDeletedAt(),
                g.getCreatedAt(),
                g.getUpdatedAt(),
                modelDetail);
    }

    private static Boolean parseConnectionStatus(String value) {
        if (value == null || value.isBlank()) return null;
        return switch (value.toUpperCase()) {
            case "CONNECTED" -> Boolean.TRUE;
            case "DISCONNECTED" -> Boolean.FALSE;
            default -> null;
        };
    }

    private Object deserializeJson(String json) {
        if (json == null || json.isBlank()) return null;
        try {
            return objectMapper.readValue(json, Object.class);
        } catch (JsonProcessingException e) {
            return json;
        }
    }

    private static void requireAdmin(JwtClaims requester) {
        if (!"admin".equals(requester.authority())) {
            throw new DomainException(ErrorCode.AUTH_009, "admin only");
        }
    }
}
