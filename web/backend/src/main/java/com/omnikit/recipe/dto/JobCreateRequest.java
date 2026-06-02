package com.omnikit.recipe.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;
import com.omnikit.recipe.entity.MotionType;

/**
 * JOB-002 요청. {@code editorMode} 는 1차 MVP {@code "SEQUENTIAL"} 만 허용 (다른 값은 {@code JOB_002} 거부).
 *
 * <p>{@code smartskill} 미지정 시 false. {@code status} 는 서버가 DRAFT 로 고정.
 */
public record JobCreateRequest(
        @NotBlank @Size(max = 100) String name,
        @Size(max = 1000) String description,
        @Size(max = 20) String editorMode,
        Boolean smartskill,
        @NotBlank @Size(max = 50) String recipeType,
        MotionType motionType,
        Integer approachOffsetZ,
        Integer gripWidth,
        Integer releaseWidth,
        Integer gripForce,
        Long home,
        Long source,
        @NotNull Long target) {
}
