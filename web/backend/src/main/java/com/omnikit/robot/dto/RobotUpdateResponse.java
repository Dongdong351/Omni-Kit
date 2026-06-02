package com.omnikit.robot.dto;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.omnikit.common.json.JsonStringId;
import java.time.OffsetDateTime;

/**
 * ROBOT-008 응답.
 */
@JsonInclude(JsonInclude.Include.ALWAYS)
public record RobotUpdateResponse(
        @JsonStringId Long robotId,
        @JsonStringId Long groupId,
        @JsonStringId Long robotModelId,
        RobotSummary.Model model,
        String name,
        String serialNumber,
        OffsetDateTime updatedAt) {
}
