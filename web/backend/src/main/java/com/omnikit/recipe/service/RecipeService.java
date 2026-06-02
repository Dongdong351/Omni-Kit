package com.omnikit.recipe.service;

import com.omnikit.common.exception.DomainException;
import com.omnikit.common.exception.ErrorCode;
import com.omnikit.common.id.IdGenerator;
import com.omnikit.common.jwt.JwtClaims;
import com.omnikit.recipe.dto.JobCreateRequest;
import com.omnikit.recipe.dto.JobDetail;
import com.omnikit.recipe.dto.JobStepDto;
import com.omnikit.recipe.dto.JobSummary;
import com.omnikit.recipe.dto.JobUpdateRequest;
import com.omnikit.recipe.entity.MotionType;
import com.omnikit.recipe.entity.Recipe;
import com.omnikit.recipe.entity.RecipeStatus;
import com.omnikit.recipe.entity.Waypoint;
import com.omnikit.recipe.repository.RecipeRepository;
import com.omnikit.recipe.repository.WaypointRepository;
import jakarta.persistence.criteria.Predicate;
import java.math.BigDecimal;
import java.util.ArrayList;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Set;
import java.util.function.Function;
import java.util.stream.Collectors;
import lombok.RequiredArgsConstructor;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.domain.Specification;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/**
 * JOB-001~005 — 레시피(작업) CRUD.
 *
 * <p>현재 레시피 정의는 별도 step/recipe_step 테이블을 사용하지 않고 {@code recipe} 행에 실행 파라미터를 직접 보관한다.
 * {@code home/source/target} 은 waypoint id 를 가리키는 BIGINT 값이며, DB FK 는 두지 않고 서비스 레이어에서 사이트 스코프를 검증한다.
 */
@Service
@RequiredArgsConstructor
public class RecipeService {

    private static final String SUPPORTED_EDITOR_MODE = "SEQUENTIAL";
    private static final String RECIPE_TYPE_MOVE = "move";
    private static final String RECIPE_TYPE_PICK_N_PLACE = "pickNplace";

    private final RecipeRepository recipeRepository;
    private final WaypointRepository waypointRepository;

    @Transactional(readOnly = true)
    public Page<JobSummary> list(JwtClaims requester, String keyword, Pageable pageable) {
        Long siteId = requireSiteId(requester);
        Specification<Recipe> spec = (root, q, cb) -> {
            List<Predicate> p = new ArrayList<>();
            p.add(cb.equal(root.get("siteId"), siteId));
            p.add(cb.notEqual(root.get("status"), RecipeStatus.ARCHIVED));
            if (keyword != null && !keyword.isBlank()) {
                String like = "%" + keyword.trim().toLowerCase() + "%";
                p.add(cb.like(cb.lower(root.get("name")), like));
            }
            return cb.and(p.toArray(new Predicate[0]));
        };
        return recipeRepository.findAll(spec, pageable).map(this::toSummary);
    }

    @Transactional(readOnly = true)
    public JobDetail detail(JwtClaims requester, Long recipeId) {
        Recipe recipe = loadInSite(requester, recipeId);
        return toDetail(recipe);
    }

    @Transactional
    public JobDetail create(JwtClaims requester, JobCreateRequest req) {
        Long siteId = requireSiteId(requester);
        validateEditorMode(req.editorMode());
        String recipeType = normalizeRecipeType(req.recipeType());
        MotionType motionType = effectiveMotionType(recipeType, req.motionType());
        Integer approachOffsetZ = effectivePickNplaceInteger(recipeType, req.approachOffsetZ());
        Integer gripWidth = effectivePickNplaceInteger(recipeType, req.gripWidth());
        Integer releaseWidth = effectivePickNplaceInteger(recipeType, req.releaseWidth());
        Integer gripForce = effectivePickNplaceInteger(recipeType, req.gripForce());
        Long home = effectivePickNplaceWaypoint(recipeType, req.home());
        Long source = effectivePickNplaceWaypoint(recipeType, req.source());
        Long target = req.target();
        validateRecipeDefinition(siteId, recipeType, motionType,
                approachOffsetZ, gripWidth, releaseWidth, gripForce, home, source, target);

        if (recipeRepository.existsBySiteIdAndName(siteId, req.name())) {
            throw new DomainException(ErrorCode.JOB_005);
        }

        long recipeId = IdGenerator.nextId();
        boolean smart = Boolean.TRUE.equals(req.smartskill());
        Recipe recipe = Recipe.newDraft(recipeId, siteId, req.name(), req.description(),
                smart, recipeType, motionType, approachOffsetZ,
                gripWidth, releaseWidth, gripForce, home, source,
                target, requester.userId(), null);
        recipeRepository.save(recipe);
        return toDetail(recipe);
    }

    @Transactional
    public JobDetail update(JwtClaims requester, Long recipeId, JobUpdateRequest req) {
        Long siteId = requireSiteId(requester);
        Recipe recipe = loadInSite(requester, recipeId);
        validateEditorMode(req.editorMode());
        String recipeType = normalizeRecipeType(req.recipeType());
        MotionType motionType = effectiveMotionType(recipeType, req.motionType());
        Integer approachOffsetZ = effectivePickNplaceInteger(recipeType, req.approachOffsetZ());
        Integer gripWidth = effectivePickNplaceInteger(recipeType, req.gripWidth());
        Integer releaseWidth = effectivePickNplaceInteger(recipeType, req.releaseWidth());
        Integer gripForce = effectivePickNplaceInteger(recipeType, req.gripForce());
        Long home = effectivePickNplaceWaypoint(recipeType, req.home());
        Long source = effectivePickNplaceWaypoint(recipeType, req.source());
        Long target = req.target();
        validateRecipeDefinition(siteId, recipeType, motionType,
                approachOffsetZ, gripWidth, releaseWidth, gripForce, home, source, target);

        long newRecipeId = IdGenerator.nextId();
        String name = uniqueRevisionName(siteId, req.name());
        Recipe forked = Recipe.newDraft(newRecipeId, siteId, name, req.description(),
                Boolean.TRUE.equals(req.smartskill()), recipeType, motionType,
                approachOffsetZ, gripWidth, releaseWidth, gripForce,
                home, source, target, requester.userId(), recipeId);
        recipeRepository.save(forked);
        return toDetail(forked);
    }

    @Transactional
    public void delete(JwtClaims requester, Long recipeId) {
        Recipe recipe = loadInSite(requester, recipeId);
        if (recipe.getStatus() == RecipeStatus.ARCHIVED) {
            throw new DomainException(ErrorCode.JOB_001);
        }
        recipe.archive();
        recipeRepository.saveAndFlush(recipe);
    }

    public Recipe loadInSite(JwtClaims requester, Long recipeId) {
        Long siteId = requireSiteId(requester);
        Recipe recipe = recipeRepository.findById(recipeId)
                .orElseThrow(() -> new DomainException(ErrorCode.JOB_001));
        if (!siteId.equals(recipe.getSiteId()) || recipe.isArchived()) {
            throw new DomainException(ErrorCode.JOB_001);
        }
        return recipe;
    }

    /**
     * 프론트/미리보기 호환용 표현. 실제 저장소는 recipe 단일 행이고, 응답에서만 source/home/target 을 단계처럼 펼친다.
     */
    public List<JobStepDto> loadSteps(Long recipeId) {
        Recipe recipe = recipeRepository.findById(recipeId)
                .orElseThrow(() -> new DomainException(ErrorCode.JOB_001));
        Map<Long, Waypoint> waypoints = loadWaypoints(recipe.getHome(), recipe.getSource(), recipe.getTarget());

        List<JobStepDto> steps = new ArrayList<>();
        if (RECIPE_TYPE_MOVE.equals(normalizeRecipeType(recipe.getRecipeType()))) {
            steps.add(toStepDto(recipe, "target", 1, "이동 위치", "MOVE",
                    recipe.getMotionType(), recipe.getTarget(), waypoints.get(recipe.getTarget())));
            return steps;
        }

        int order = 1;
        if (recipe.getSource() != null) {
            steps.add(toStepDto(recipe, "source", order++, "집을 위치", "PICK",
                    recipe.getMotionType(), recipe.getSource(), waypoints.get(recipe.getSource())));
        }
        if (recipe.getHome() != null) {
            steps.add(toStepDto(recipe, "home", order++, "기본 자세", "HOME",
                    recipe.getMotionType(), recipe.getHome(), waypoints.get(recipe.getHome())));
        }
        steps.add(toStepDto(recipe, "target", order, "놓을 위치", "PLACE",
                recipe.getMotionType(), recipe.getTarget(), waypoints.get(recipe.getTarget())));
        return steps;
    }

    private JobDetail toDetail(Recipe recipe) {
        return new JobDetail(
                String.valueOf(recipe.getRecipeId()),
                recipe.getCreatedBy(),
                recipe.getName(),
                recipe.getDescription(),
                recipe.getStatus(),
                recipe.isSmartskill(),
                recipe.getCopyFrom() == null ? null : String.valueOf(recipe.getCopyFrom()),
                SUPPORTED_EDITOR_MODE,
                recipe.getRecipeType(),
                recipe.getMotionType(),
                recipe.getApproachOffsetZ(),
                recipe.getGripWidth(),
                recipe.getReleaseWidth(),
                recipe.getGripForce(),
                recipe.getHome() == null ? null : String.valueOf(recipe.getHome()),
                recipe.getSource() == null ? null : String.valueOf(recipe.getSource()),
                String.valueOf(recipe.getTarget()),
                loadSteps(recipe.getRecipeId()),
                recipe.getCreatedAt());
    }

    private JobSummary toSummary(Recipe r) {
        return new JobSummary(
                String.valueOf(r.getRecipeId()),
                r.getCreatedBy(),
                r.getName(),
                r.getDescription(),
                r.getStatus(),
                r.isSmartskill(),
                r.getCopyFrom() == null ? null : String.valueOf(r.getCopyFrom()),
                SUPPORTED_EDITOR_MODE,
                r.getRecipeType(),
                r.getMotionType(),
                r.getApproachOffsetZ(),
                r.getGripWidth(),
                r.getReleaseWidth(),
                r.getGripForce(),
                r.getHome() == null ? null : String.valueOf(r.getHome()),
                r.getSource() == null ? null : String.valueOf(r.getSource()),
                String.valueOf(r.getTarget()),
                r.getCreatedAt());
    }

    private String uniqueRevisionName(Long siteId, String requestedName) {
        if (!recipeRepository.existsBySiteIdAndName(siteId, requestedName)) {
            return requestedName;
        }

        String base = requestedName + " (수정본)";
        if (!recipeRepository.existsBySiteIdAndName(siteId, base)) {
            return base;
        }

        int index = 2;
        String candidate;
        do {
            candidate = requestedName + " (수정본 " + index++ + ")";
        } while (recipeRepository.existsBySiteIdAndName(siteId, candidate));
        return candidate;
    }

    private void validateEditorMode(String editorMode) {
        if (editorMode != null && !SUPPORTED_EDITOR_MODE.equalsIgnoreCase(editorMode)) {
            throw new DomainException(ErrorCode.JOB_002,
                    "editorMode 1차 MVP는 SEQUENTIAL 만 지원");
        }
    }

    private void validateRecipeDefinition(Long siteId, String recipeType, MotionType motionType,
                                          Integer approachOffsetZ, Integer gripWidth, Integer releaseWidth,
                                          Integer gripForce, Long home, Long source, Long target) {
        if (motionType != null && motionType != MotionType.MOVEL && motionType != MotionType.MOVEJ) {
            throw new DomainException(ErrorCode.JOB_004, "motionType invalid");
        }
        if (target == null) {
            throw new DomainException(ErrorCode.JOB_002, "target is required");
        }

        if (RECIPE_TYPE_MOVE.equals(recipeType)) {
            if (motionType == null) {
                throw new DomainException(ErrorCode.JOB_002, "motionType is required for move recipe");
            }
            validateWaypointInSite(siteId, "target", target);
            return;
        }

        requireInteger("approachOffsetZ", approachOffsetZ);
        requireInteger("gripWidth", gripWidth);
        requireInteger("releaseWidth", releaseWidth);
        requireInteger("gripForce", gripForce);
        if (source == null) {
            throw new DomainException(ErrorCode.JOB_002, "source is required for pickNplace recipe");
        }
        validateNonNegative("approachOffsetZ", approachOffsetZ);
        validateNonNegative("gripWidth", gripWidth);
        validateNonNegative("releaseWidth", releaseWidth);
        validateNonNegative("gripForce", gripForce);
        validateWaypointInSite(siteId, "home", home);
        validateWaypointInSite(siteId, "source", source);
        validateWaypointInSite(siteId, "target", target);
    }

    private String normalizeRecipeType(String recipeType) {
        if (recipeType == null || recipeType.isBlank()) {
            throw new DomainException(ErrorCode.JOB_002, "recipeType is required");
        }
        String normalized = recipeType.replaceAll("[\\s_-]", "").toLowerCase();
        if ("move".equals(normalized)) {
            return RECIPE_TYPE_MOVE;
        }
        if ("picknplace".equals(normalized) || "pickplace".equals(normalized)) {
            return RECIPE_TYPE_PICK_N_PLACE;
        }
        throw new DomainException(ErrorCode.JOB_004, "recipeType invalid: " + recipeType);
    }

    private MotionType effectiveMotionType(String recipeType, MotionType motionType) {
        return RECIPE_TYPE_MOVE.equals(recipeType) ? motionType : null;
    }

    private Integer effectivePickNplaceInteger(String recipeType, Integer value) {
        return RECIPE_TYPE_PICK_N_PLACE.equals(recipeType) ? value : null;
    }

    private Long effectivePickNplaceWaypoint(String recipeType, Long value) {
        return RECIPE_TYPE_PICK_N_PLACE.equals(recipeType) ? value : null;
    }

    private void requireInteger(String field, Integer value) {
        if (value == null) {
            throw new DomainException(ErrorCode.JOB_002, field + " is required");
        }
    }

    private void validateNonNegative(String field, Integer value) {
        if (value != null && value < 0) {
            throw new DomainException(ErrorCode.JOB_004, field + " must be >= 0");
        }
    }

    private void validateWaypointInSite(Long siteId, String field, Long waypointId) {
        if (waypointId == null) return;
        Waypoint waypoint = waypointRepository.findById(waypointId)
                .orElseThrow(() -> new DomainException(ErrorCode.JOB_004, field + " waypoint not found: " + waypointId));
        if (!siteId.equals(waypoint.getSiteId())) {
            throw new DomainException(ErrorCode.JOB_004, field + " waypoint out of site scope");
        }
    }

    private Map<Long, Waypoint> loadWaypoints(Long... ids) {
        Set<Long> requested = new LinkedHashSet<>();
        for (Long id : ids) {
            if (id != null) requested.add(id);
        }
        if (requested.isEmpty()) return Map.of();
        return waypointRepository.findAllById(requested).stream()
                .collect(Collectors.toMap(Waypoint::getWaypointId, Function.identity()));
    }

    private JobStepDto toStepDto(Recipe recipe, String key, int order, String fallbackName, String actionType,
                                 MotionType motionType, Long waypointId, Waypoint waypoint) {
        return new JobStepDto(
                recipe.getRecipeId() + "-" + key,
                order,
                waypoint == null ? fallbackName : waypoint.getName(),
                actionType,
                motionType,
                waypointId == null ? null : String.valueOf(waypointId),
                waypoint == null ? null : waypoint.getName(),
                value(waypoint == null ? null : waypoint.getPosX()),
                value(waypoint == null ? null : waypoint.getPosY()),
                value(waypoint == null ? null : waypoint.getPosZ()),
                value(waypoint == null ? null : waypoint.getRotX()),
                value(waypoint == null ? null : waypoint.getRotY()),
                value(waypoint == null ? null : waypoint.getRotZ()));
    }

    private BigDecimal value(BigDecimal v) {
        return Objects.requireNonNullElse(v, BigDecimal.ZERO);
    }

    private static Long requireSiteId(JwtClaims requester) {
        Long siteId = requester.siteId();
        if (siteId == null) {
            throw new DomainException(ErrorCode.AUTH_002, "site context missing");
        }
        return siteId;
    }
}
