package com.omnikit.recipe.dto;

import com.fasterxml.jackson.annotation.JsonInclude;
import java.time.OffsetDateTime;
import java.util.UUID;

/**
 * robot_recipe 매핑 1행. 어느 로봇이 어느 레시피에 할당되어 있는지 표시.
 *
 * <p>그룹 필터는 클라이언트가 {@code GET /robots} 로 얻은 robot.groupId 와 조인.
 */
@JsonInclude(JsonInclude.Include.ALWAYS)
public record RobotRecipeSummary(
        // Long Snowflake ID 는 JS Number 정밀도 한계로 String 직렬화.
        String robotRecipeId,
        String robotId,
        String recipeId,
        UUID userId,
        OffsetDateTime createdAt) {
}
