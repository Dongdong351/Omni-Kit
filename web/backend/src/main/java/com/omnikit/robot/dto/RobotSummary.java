package com.omnikit.robot.dto;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.omnikit.common.json.JsonStringId;
import java.time.OffsetDateTime;

/**
 * ROBOT-001 응답 행 — {@code robot} + {@code robot_status} + {@code robot_model} JOIN 요약.
 *
 * <p>{@code connectionStatus}/{@code operationStatus} 는 enum 문자열. {@code connection_status} BOOLEAN은
 * {@code "CONNECTED"}/{@code "DISCONNECTED"}로 변환 후 직렬화 (정책 변경 14: gripper도 동일).
 */
@JsonInclude(JsonInclude.Include.ALWAYS)
public record RobotSummary(
        @JsonStringId Long robotId,
        @JsonStringId Long groupId,
        @JsonStringId Long robotModelId,
        Model model,
        String name,
        String serialNumber,
        String mqttTopic,
        String firmwareVersion,
        OffsetDateTime installedAt,
        OffsetDateTime lastMaintenanceAt,
        String connectionStatus,
        String operationStatus,
        OffsetDateTime statusUpdatedAt,
        OffsetDateTime deletedAt) {

    public record Model(String manufacturer, String modelName) {}
}
