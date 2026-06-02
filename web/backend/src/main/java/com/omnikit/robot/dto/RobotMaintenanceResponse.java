package com.omnikit.robot.dto;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.omnikit.common.json.JsonStringId;
import java.time.OffsetDateTime;

/**
 * ROBOT-018 / ROBOT-019 공통 응답.
 *
 * <p>{@code reason} 은 enter 요청 시에만 채워지고, exit 응답에서는 {@code null}.
 */
@JsonInclude(JsonInclude.Include.ALWAYS)
public record RobotMaintenanceResponse(
        @JsonStringId Long robotId,
        String operationStatus,
        OffsetDateTime updatedAt,
        UpdatedBy updatedBy,
        String reason) {

    public record UpdatedBy(String userId, String name) {}
}
