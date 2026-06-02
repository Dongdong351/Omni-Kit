package com.omnikit.robot.dto;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.omnikit.common.json.JsonStringId;
import java.time.OffsetDateTime;

/**
 * ROBOT-009 응답.
 */
@JsonInclude(JsonInclude.Include.ALWAYS)
public record RobotDeleteResponse(
        @JsonStringId Long robotId,
        OffsetDateTime deletedAt) {
}
