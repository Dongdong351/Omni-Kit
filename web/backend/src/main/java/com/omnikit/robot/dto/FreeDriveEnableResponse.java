package com.omnikit.robot.dto;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.omnikit.common.json.JsonStringId;
import java.time.OffsetDateTime;
import java.util.UUID;

/**
 * ROBOT-015 응답.
 */
@JsonInclude(JsonInclude.Include.ALWAYS)
public record FreeDriveEnableResponse(
        @JsonStringId Long robotId,
        boolean freeDriveActive,
        OffsetDateTime startedAt,
        UUID startedBy,
        OffsetDateTime expiresAt,
        int timeoutSeconds) {
}
