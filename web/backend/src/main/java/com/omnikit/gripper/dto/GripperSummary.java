package com.omnikit.gripper.dto;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.omnikit.common.json.JsonStringId;
import java.time.OffsetDateTime;

/**
 * GRIPPER-001 응답 행.
 */
@JsonInclude(JsonInclude.Include.ALWAYS)
public record GripperSummary(
        @JsonStringId Long gripperId,
        @JsonStringId Long gripperModelId,
        ModelLabel model,
        @JsonStringId Long siteId,
        String serialNumber,
        String firmwareVersion,
        String isExternalGrip,
        String isFingerInward,
        String connectionStatus,
        OffsetDateTime statusUpdatedAt,
        OffsetDateTime registeredAt,
        OffsetDateTime deletedAt) {

    public record ModelLabel(String manufacturer, String modelName) {}
}
