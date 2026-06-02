package com.omnikit.recipe.service;

import com.omnikit.common.exception.DomainException;
import com.omnikit.common.exception.ErrorCode;
import com.omnikit.common.id.IdGenerator;
import com.omnikit.common.jwt.JwtClaims;
import com.omnikit.auth.entity.User;
import com.omnikit.auth.repository.UserRepository;
import com.omnikit.recipe.dto.WaypointCreateRequest;
import com.omnikit.recipe.dto.WaypointSummary;
import com.omnikit.recipe.dto.WaypointUpdateRequest;
import com.omnikit.recipe.entity.Waypoint;
import com.omnikit.recipe.repository.WaypointRepository;
import java.math.BigDecimal;
import java.time.OffsetDateTime;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.stream.Collectors;
import lombok.RequiredArgsConstructor;
import org.springframework.data.jpa.domain.Specification;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/**
 * waypoint CRUD — 사이트 스코프. 같은 사이트 내 활성 waypoint name UNIQUE.
 *
 * <p>삭제는 이력 보존을 위해 {@code deleted_at} 만 갱신한다. 기존 레시피가 참조하는 waypoint는
 * 레시피 상세/실행 이력에서 계속 조회 가능하지만, waypoint 풀 목록에서는 제외된다.
 */
@Service
@RequiredArgsConstructor
public class WaypointService {

    private final WaypointRepository waypointRepository;
    private final UserRepository userRepository;

    @Transactional(readOnly = true)
    public List<WaypointSummary> list(JwtClaims requester) {
        Long siteId = requireSiteId(requester);
        Specification<Waypoint> spec = (root, q, cb) -> cb.and(
                cb.equal(root.get("siteId"), siteId),
                cb.isNull(root.get("deletedAt")));
        List<Waypoint> waypoints = waypointRepository.findAll(spec);
        Map<UUID, String> creatorNames = userRepository.findAllById(
                        waypoints.stream().map(Waypoint::getCreatedBy).collect(Collectors.toSet()))
                .stream()
                .collect(Collectors.toMap(User::getUserId, User::getName));
        return waypoints.stream()
                .map(w -> toSummary(w, creatorNames.get(w.getCreatedBy())))
                .toList();
    }

    @Transactional
    public WaypointSummary create(JwtClaims requester, WaypointCreateRequest req) {
        Long siteId = requireSiteId(requester);
        if (waypointRepository.existsBySiteIdAndNameAndDeletedAtIsNull(siteId, req.name())) {
            throw new DomainException(ErrorCode.JOB_005, "waypoint name already exists in site");
        }
        long id = IdGenerator.nextId();
        Waypoint wp = Waypoint.create(id, siteId, req.name(),
                req.posX(), req.posY(), req.posZ(),
                req.rotX(), req.rotY(), req.rotZ(),
                requester.userId());
        waypointRepository.save(wp);
        return toSummary(wp, requester.name());
    }

    @Transactional
    public WaypointSummary update(JwtClaims requester, Long id, WaypointUpdateRequest req) {
        Long siteId = requireSiteId(requester);
        Waypoint wp = loadActiveInSite(siteId, id);
        if (req.name() != null && !req.name().equals(wp.getName())) {
            if (waypointRepository.existsBySiteIdAndNameAndDeletedAtIsNull(siteId, req.name())) {
                throw new DomainException(ErrorCode.JOB_005, "waypoint name already exists");
            }
            wp.rename(req.name());
        }
        BigDecimal newX = req.posX() != null ? req.posX() : wp.getPosX();
        BigDecimal newY = req.posY() != null ? req.posY() : wp.getPosY();
        BigDecimal newZ = req.posZ() != null ? req.posZ() : wp.getPosZ();
        BigDecimal newRX = req.rotX() != null ? req.rotX() : wp.getRotX();
        BigDecimal newRY = req.rotY() != null ? req.rotY() : wp.getRotY();
        BigDecimal newRZ = req.rotZ() != null ? req.rotZ() : wp.getRotZ();
        wp.updatePose(newX, newY, newZ, newRX, newRY, newRZ);
        waypointRepository.saveAndFlush(wp);
        return toSummary(wp, creatorName(wp.getCreatedBy()));
    }

    @Transactional
    public void delete(JwtClaims requester, Long id) {
        Long siteId = requireSiteId(requester);
        Waypoint wp = loadActiveInSite(siteId, id);
        wp.softDelete(OffsetDateTime.now());
        waypointRepository.saveAndFlush(wp);
    }

    private Waypoint loadActiveInSite(Long siteId, Long id) {
        Waypoint wp = waypointRepository.findById(id)
                .orElseThrow(() -> new DomainException(ErrorCode.JOB_001, "waypoint not found"));
        if (!siteId.equals(wp.getSiteId()) || wp.isDeleted()) {
            throw new DomainException(ErrorCode.JOB_001, "waypoint out of site scope");
        }
        return wp;
    }

    private WaypointSummary toSummary(Waypoint w, String createdByName) {
        return new WaypointSummary(
                String.valueOf(w.getWaypointId()), String.valueOf(w.getSiteId()), w.getName(),
                w.getPosX(), w.getPosY(), w.getPosZ(),
                w.getRotX(), w.getRotY(), w.getRotZ(),
                w.getCreatedBy(), createdByName, w.getCreatedAt());
    }

    private String creatorName(UUID userId) {
        if (userId == null) return null;
        return userRepository.findById(userId).map(User::getName).orElse(null);
    }

    private static Long requireSiteId(JwtClaims requester) {
        Long siteId = requester.siteId();
        if (siteId == null) {
            throw new DomainException(ErrorCode.AUTH_002, "site context missing");
        }
        return siteId;
    }
}
