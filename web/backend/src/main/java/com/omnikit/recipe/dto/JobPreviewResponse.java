package com.omnikit.recipe.dto;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.omnikit.common.json.JsonStringId;
import java.util.List;

/**
 * JOB-009 응답. 실제 실행 없이 step 시퀀스 + 사전 검증 결과를 반환한다.
 */
@JsonInclude(JsonInclude.Include.ALWAYS)
public record JobPreviewResponse(
        @JsonStringId Long recipeId,
        String recipeName,
        @JsonStringId Long robotId,
        String robotName,
        Integer totalSteps,
        Integer estimatedDurationSeconds,
        List<JobStepDto> steps,
        JobValidateResponse validation) {
}
