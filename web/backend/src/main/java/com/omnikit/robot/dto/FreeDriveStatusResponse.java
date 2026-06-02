package com.omnikit.robot.dto;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.omnikit.common.json.JsonStringId;
import java.time.OffsetDateTime;
import java.util.UUID;

/**
 * ROBOT-017 응답.
 */
@JsonInclude(JsonInclude.Include.ALWAYS)
public record FreeDriveStatusResponse(
        @JsonStringId Long robotId,
        boolean supported,
        boolean freeDriveActive,
        OffsetDateTime startedAt,
        UUID startedBy,
        String startedByName,
        OffsetDateTime expiresAt,
        Long remainingSeconds) {
}
