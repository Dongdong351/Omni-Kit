package com.omnikit.robot.dto;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.omnikit.common.json.JsonStringId;
import java.time.OffsetDateTime;

/**
 * ROBOT-010 / ROBOT-011 / ROBOT-014 공통 응답.
 *
 * <p>{@code isSimulated} 는 {@code serial_number} prefix({@code "SIM-"}) 기준 (정책 P-ROB-02 — SQL 컬럼 부재).
 */
@JsonInclude(JsonInclude.Include.ALWAYS)
public record AdminRobotResponse(
        @JsonStringId Long robotId,
        @JsonStringId Long groupId,
        @JsonStringId Long robotModelId,
        RobotSummary.Model model,
        String serialNumber,
        String name,
        String mqttTopic,
        String firmwareVersion,
        OffsetDateTime installedAt,
        OffsetDateTime lastMaintenanceAt,
        String connectionStatus,
        String operationStatus,
        OffsetDateTime statusUpdatedAt,
        boolean isSimulated,
        OffsetDateTime createdAt,
        OffsetDateTime updatedAt) {
}
