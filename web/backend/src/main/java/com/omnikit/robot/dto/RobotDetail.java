package com.omnikit.robot.dto;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.omnikit.common.json.JsonStringId;
import java.math.BigDecimal;
import java.time.OffsetDateTime;

/**
 * ROBOT-002 응답 — ROBOT-001 행 필드 + {@code createdAt}/{@code updatedAt} + {@code modelDetail} + {@code attachedGripper}.
 *
 * <p>{@code modelDetail} 은 robot_model 전체 사양으로 명령 검증·표시용. {@code attachedGripper} 는
 * 현재 부착된 그리퍼 요약 (NULL 가능, 정책: {@code robot_status.robot_gripper_assignment_id} 의 work_type=true 일 때만).
 */
@JsonInclude(JsonInclude.Include.ALWAYS)
public record RobotDetail(
        @JsonStringId Long robotId,
        @JsonStringId Long groupId,
        @JsonStringId Long robotModelId,
        RobotSummary.Model model,
        String name,
        String serialNumber,
        String mqttTopic,
        String firmwareVersion,
        OffsetDateTime installedAt,
        OffsetDateTime lastMaintenanceAt,
        String connectionStatus,
        String operationStatus,
        OffsetDateTime statusUpdatedAt,
        OffsetDateTime deletedAt,
        OffsetDateTime createdAt,
        OffsetDateTime updatedAt,
        ModelDetail modelDetail,
        AttachedGripper attachedGripper) {

    public record ModelDetail(
            @JsonStringId Long robotModelId,
            String manufacturer,
            String modelName,
            BigDecimal payloadKg,
            BigDecimal weightKg,
            BigDecimal maxTcpSpeedMmS,
            BigDecimal maxTcpAccelerationMmS2,
            String model3dPath) {}

    public record AttachedGripper(
            @JsonStringId Long gripperId,
            String serialNumber,
            GripperModelLabel model) {

        public record GripperModelLabel(String manufacturer, String modelName) {}
    }
}
