package com.omnikit.robot.dto;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.omnikit.common.json.JsonStringId;
import java.time.OffsetDateTime;

/**
 * ROBOT-020 / ROBOT-021 공통 응답.
 *
 * <p>{@code reason}은 mark 요청 시에만 채워지고, clear 응답에서는 {@code null}.
 */
@JsonInclude(JsonInclude.Include.ALWAYS)
public record RobotFaultResponse(
        @JsonStringId Long robotId,
        String operationStatus,
        OffsetDateTime updatedAt,
        UpdatedBy updatedBy,
        String reason) {

    public record UpdatedBy(String userId, String name) {}
}
