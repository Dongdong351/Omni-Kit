package com.omnikit.robot.dto;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.omnikit.common.json.JsonStringId;
import java.time.OffsetDateTime;

/**
 * ROBOT-006 응답. {@code operationStatus} 는 {@code "STOPPED"} 고정.
 * {@code freeDriveAutoReleased} 는 stop 호출 시점에 Free Drive 가 활성이었는지 여부 (정책 P-ROB-06 우회).
 */
@JsonInclude(JsonInclude.Include.ALWAYS)
public record RobotStopResponse(
        @JsonStringId Long robotId,
        String executionMode,
        String operationStatus,
        boolean freeDriveAutoReleased,
        OffsetDateTime acceptedAt) {
}
