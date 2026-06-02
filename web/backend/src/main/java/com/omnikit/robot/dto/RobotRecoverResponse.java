package com.omnikit.robot.dto;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.omnikit.common.json.JsonStringId;
import java.time.OffsetDateTime;

/**
 * ROBOT-022 응답 — 복구 후 상태(항상 {@code IDLE}).
 */
@JsonInclude(JsonInclude.Include.ALWAYS)
public record RobotRecoverResponse(
        @JsonStringId Long robotId,
        String operationStatus,
        OffsetDateTime updatedAt,
        UpdatedBy updatedBy,
        String reason) {

    public record UpdatedBy(String userId, String name) {}
}
