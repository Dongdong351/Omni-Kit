package com.omnikit.recipe.dto;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.omnikit.common.json.JsonStringId;
import java.time.OffsetDateTime;
import java.util.List;
import java.util.UUID;

/**
 * EXEC-002 응답 — 단일 실행 상세 + recipe_log 시계열.
 */
@JsonInclude(JsonInclude.Include.ALWAYS)
public record ExecutionDetail(
        @JsonStringId Long executionId,
        @JsonStringId Long robotId,
        String robotName,
        @JsonStringId Long recipeId,
        String recipeName,
        String status,
        Integer repeatCount,
        OffsetDateTime startedAt,
        OffsetDateTime endedAt,
        UUID triggeredBy,
        String resultMessage,
        List<ExecutionStepLog> stepLogs) {
}
