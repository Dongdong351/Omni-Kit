package com.omnikit.recipe.dto;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.omnikit.recipe.entity.MotionType;
import com.omnikit.recipe.entity.RecipeStatus;
import java.time.OffsetDateTime;
import java.util.UUID;

/**
 * JOB-001 응답 행 ({@code recipe} 행 요약). 1차 MVP {@code editorMode} 는 항상 {@code "SEQUENTIAL"} 로 응답.
 */
@JsonInclude(JsonInclude.Include.ALWAYS)
public record JobSummary(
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
        OffsetDateTime createdAt) {
}
