package com.omnikit.robot.dto;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.omnikit.common.json.JsonStringId;
import java.time.OffsetDateTime;

/**
 * ROBOT-016 응답.
 *
 * <p>{@code endReason} enum: {@code USER_REQUEST / TIMEOUT / EMERGENCY_STOP / DISCONNECTED / SESSION_TIMEOUT / SYSTEM}.
 */
@JsonInclude(JsonInclude.Include.ALWAYS)
public record FreeDriveDisableResponse(
        @JsonStringId Long robotId,
        boolean freeDriveActive,
        OffsetDateTime endedAt,
        Long durationSeconds,
        String endReason) {
}
