package com.omnikit.recipe.service;

import com.omnikit.common.exception.DomainException;
import com.omnikit.common.exception.ErrorCode;
import com.omnikit.common.id.IdGenerator;
import com.omnikit.common.jwt.JwtClaims;
import com.omnikit.recipe.dto.RobotRecipeAssignRequest;
import com.omnikit.recipe.dto.RobotRecipeSummary;
import com.omnikit.recipe.entity.Recipe;
import com.omnikit.recipe.entity.RecipeStatus;
import com.omnikit.recipe.entity.RobotRecipe;
import com.omnikit.recipe.repository.RecipeRepository;
import com.omnikit.recipe.repository.RobotRecipeRepository;
import java.util.List;
import lombok.RequiredArgsConstructor;
import org.springframework.data.jpa.domain.Specification;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/**
 * robot_recipe 매핑 조회 — 작업 운영 화면(작업 카드 그리드)의 그룹/로봇/미할당 필터용.
 *
 * <p>스코프: 사이트(JWT.siteId). recipe.site_id 기준으로 1차 필터 후 robot_recipe 로우 추출.
 * ARCHIVED 레시피의 매핑은 제외 (운영 정책 — 표시 대상이 아님).
 */
@Service
@RequiredArgsConstructor
public class RobotRecipeService {

    private final RecipeRepository recipeRepository;
    private final RobotRecipeRepository robotRecipeRepository;

    @Transactional(readOnly = true)
    public List<RobotRecipeSummary> list(JwtClaims requester) {
        Long siteId = requireSiteId(requester);
        Specification<Recipe> recipeScope = (root, q, cb) -> cb.and(
                cb.equal(root.get("siteId"), siteId),
                cb.notEqual(root.get("status"), RecipeStatus.ARCHIVED));
        List<Long> recipeIds = recipeRepository.findAll(recipeScope).stream()
                .map(Recipe::getRecipeId)
                .toList();
        if (recipeIds.isEmpty()) return List.of();

        Specification<RobotRecipe> mappingScope = (root, q, cb) -> root.get("recipeId").in(recipeIds);
        return robotRecipeRepository.findAll(mappingScope).stream()
                .map(RobotRecipeService::toSummary)
                .toList();
    }

    @Transactional
    public RobotRecipeSummary assign(JwtClaims requester, RobotRecipeAssignRequest req) {
        Long siteId = requireSiteId(requester);
        Recipe recipe = recipeRepository.findById(req.recipeId())
                .orElseThrow(() -> new DomainException(ErrorCode.JOB_001));
        if (!siteId.equals(recipe.getSiteId()) || recipe.getStatus() == RecipeStatus.ARCHIVED) {
            throw new DomainException(ErrorCode.JOB_001, "recipe out of site scope or archived");
        }
        // 이미 같은 (robot_id, recipe_id) 매핑이 있으면 재사용 (uq_robot_recipe_pair).
        return robotRecipeRepository.findByRobotIdAndRecipeId(req.robotId(), req.recipeId())
                .map(RobotRecipeService::toSummary)
                .orElseGet(() -> {
                    RobotRecipe rr = RobotRecipe.create(
                            IdGenerator.nextId(),
                            req.robotId(),
                            req.recipeId(),
                            requester.userId());
                    robotRecipeRepository.save(rr);
                    return toSummary(rr);
                });
    }

    private static RobotRecipeSummary toSummary(RobotRecipe rr) {
        return new RobotRecipeSummary(
                String.valueOf(rr.getRobotRecipeId()),
                String.valueOf(rr.getRobotId()),
                String.valueOf(rr.getRecipeId()),
                rr.getUserId(),
                rr.getCreatedAt());
    }

    private static Long requireSiteId(JwtClaims requester) {
        Long siteId = requester.siteId();
        if (siteId == null) {
            throw new DomainException(ErrorCode.AUTH_002, "site context missing");
        }
        return siteId;
    }
}
