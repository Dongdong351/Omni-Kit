package com.omnikit.robot.dto;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.omnikit.common.json.JsonStringId;
import java.math.BigDecimal;
import java.time.OffsetDateTime;

/**
 * ROBOT-005 응답. 1차 MVP {@code executionMode} 항상 {@code "SIMULATED"} (MQTT HELD).
 *
 * <p>{@code assignmentId} 는 명령 대상 그리퍼를 식별한 {@code robot_status.robot_gripper_assignment_id}
 * — 이력 추적에 쓰인다.
 */
@JsonInclude(JsonInclude.Include.ALWAYS)
public record GripperCommandResponse(
        @JsonStringId Long robotId,
        @JsonStringId Long gripperId,
        @JsonStringId Long assignmentId,
        BigDecimal width,
        BigDecimal force,
        BigDecimal speed,
        String executionMode,
        OffsetDateTime acceptedAt) {
}
