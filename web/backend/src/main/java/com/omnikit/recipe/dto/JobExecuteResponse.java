package com.omnikit.recipe.dto;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.omnikit.common.json.JsonStringId;
import java.time.OffsetDateTime;

/**
 * JOB-006 응답.
 */
@JsonInclude(JsonInclude.Include.ALWAYS)
public record JobExecuteResponse(
        @JsonStringId Long executionId,
        @JsonStringId Long robotId,
        String robotName,
        @JsonStringId Long recipeId,
        String recipeName,
        String status,
        Integer repeatCount,
        OffsetDateTime startedAt) {
}
