package com.omnikit.robot.dto;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.omnikit.common.json.JsonStringId;
import com.omnikit.robot.service.RobotCommandType;
import java.time.OffsetDateTime;

/**
 * ROBOT-004 응답. {@code executionMode} 는 1차 MVP 기준 항상 {@code "SIMULATED"} (MQTT HELD, 정책 P-ROB-01).
 */
@JsonInclude(JsonInclude.Include.ALWAYS)
public record RobotCommandResponse(
        @JsonStringId Long robotId,
        RobotCommandType commandType,
        String executionMode,
        String operationStatus,
        OffsetDateTime acceptedAt,
        RobotCommandDispatch robotDispatch) {
}
