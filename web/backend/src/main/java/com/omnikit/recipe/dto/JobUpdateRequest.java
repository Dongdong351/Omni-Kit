package com.omnikit.recipe.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;
import com.omnikit.recipe.entity.MotionType;

/**
 * JOB-004 요청. 기존 레시피는 유지하고 새 recipe 를 {@code copy_from} 으로 생성한다.
 */
public record JobUpdateRequest(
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
