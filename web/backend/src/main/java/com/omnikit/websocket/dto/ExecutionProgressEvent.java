package com.omnikit.websocket.dto;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.omnikit.common.json.JsonStringId;
import java.time.OffsetDateTime;

/**
 * WS-002 {@code execution.progress.updated} 페이로드.
 *
 * <p>1차 MVP는 step 단위 진행률 메타가 부재하여 status 변경 시점에만 발행. {@code currentStepOrder}/{@code totalSteps}
 * 는 step 단위 추적 도입 시 채움.
 */
@JsonInclude(JsonInclude.Include.ALWAYS)
public record ExecutionProgressEvent(
        @JsonStringId Long executionId,
        @JsonStringId Long robotId,
        @JsonStringId Long recipeId,
        String status,
        Integer currentStepOrder,
        Integer totalSteps,
        Double progressPercent,
        String message,
        OffsetDateTime updatedAt) {
}
