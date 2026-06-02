package com.omnikit.recipe.dto;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.omnikit.common.json.JsonStringId;
import java.util.List;

/**
 * JOB-008 응답.
 */
@JsonInclude(JsonInclude.Include.ALWAYS)
public record JobBatchExecuteResponse(
        @JsonStringId Long recipeId,
        String recipeName,
        List<Result> results) {

    public record Result(
            @JsonStringId Long robotId,
            String robotName,
            boolean accepted,
            @JsonStringId Long executionId,
            String status,
            String message) {}
}
