package com.omnikit.recipe.dto;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.omnikit.common.json.JsonStringId;
import java.time.OffsetDateTime;

/**
 * EXEC-001 응답 행. {@code status} = 같은 {@code robot_recipe_id} 의 마지막 {@code recipe_log.title}.
 *
 * <p>{@code repeatCount} 는 JOB-006 가 RUNNING 로그 INSERT 시 {@code content} JSON 에 기록한 값을 파싱한다.
 */
@JsonInclude(JsonInclude.Include.ALWAYS)
public record ExecutionSummary(
        @JsonStringId Long executionId,
        @JsonStringId Long robotId,
        String robotName,
        @JsonStringId Long recipeId,
        String recipeName,
        String status,
        Integer repeatCount,
        OffsetDateTime startedAt,
        OffsetDateTime endedAt) {
}
