package com.omnikit.robot.dto;

import com.fasterxml.jackson.annotation.JsonInclude;
import java.time.OffsetDateTime;

/**
 * Frontend debug echo for the final command backend dispatched to the robot layer.
 */
@JsonInclude(JsonInclude.Include.NON_NULL)
public record RobotCommandDispatch(
        String topic,
        String messageId,
        OffsetDateTime timestamp,
        String correlationId,
        Object payload) {
}
