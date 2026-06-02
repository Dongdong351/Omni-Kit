package com.omnikit.recipe.dto;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.omnikit.common.json.JsonStringId;
import java.time.OffsetDateTime;
import java.util.UUID;

/**
 * EXEC-002 stepLogs 항목.
 *
 * <p>스펙은 {@code stepOrder}/{@code actionType} 등 step-level 메타를 요구하지만, 1차 MVP SQL은
 * step별 로그 테이블이 없고 {@code recipe_log} 단일 시계열만 있다 → recipe_log 행을 그대로 노출한다.
 * 후속에서 step_log 도입 시 본 DTO 가 확장된다.
 */
@JsonInclude(JsonInclude.Include.ALWAYS)
public record ExecutionStepLog(
        @JsonStringId Long stepLogId,
        String title,
        String severity,
        UUID userId,
        String content,
        OffsetDateTime createdAt) {
}
