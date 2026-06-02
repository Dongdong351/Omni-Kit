package com.omnikit.recipe.dto;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.omnikit.recipe.entity.MotionType;
import com.omnikit.recipe.entity.RecipeStatus;
import java.time.OffsetDateTime;
import java.util.List;
import java.util.UUID;

/**
 * JOB-003 응답 — 레시피 상세 + steps[].
 */
@JsonInclude(JsonInclude.Include.ALWAYS)
public record JobDetail(
        // Long Snowflake ID 는 JS Number 정밀도 한계로 String 직렬화.
        String recipeId,
        UUID ownerUserId,
        String name,
        String description,
        RecipeStatus status,
        boolean smartskill,
        String copyFrom,
        String editorMode,
        String recipeType,
        MotionType motionType,
        Integer approachOffsetZ,
        Integer gripWidth,
        Integer releaseWidth,
        Integer gripForce,
        String home,
        String source,
        String target,
        List<JobStepDto> steps,
        OffsetDateTime createdAt) {
}
