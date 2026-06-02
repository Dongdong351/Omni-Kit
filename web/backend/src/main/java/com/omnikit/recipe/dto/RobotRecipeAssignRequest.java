package com.omnikit.recipe.dto;

import jakarta.validation.constraints.NotNull;

/** robot-recipe 매핑 신규/재사용 요청. uq_robot_recipe_pair UNIQUE 라 같은 쌍 재요청은 기존 행 반환. */
public record RobotRecipeAssignRequest(
        @NotNull Long robotId,
        @NotNull Long recipeId) {
}
