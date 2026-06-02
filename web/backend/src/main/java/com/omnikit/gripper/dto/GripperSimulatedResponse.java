package com.omnikit.gripper.dto;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.omnikit.common.json.JsonStringId;
import java.time.OffsetDateTime;

/**
 * GRIPPER-006 응답. {@code isSimulated} 응답 전용 계산 필드.
 */
@JsonInclude(JsonInclude.Include.ALWAYS)
public record GripperSimulatedResponse(
        @JsonStringId Long gripperId,
        @JsonStringId Long gripperModelId,
        @JsonStringId Long siteId,
        String serialNumber,
        String firmwareVersion,
        String isExternalGrip,
        String isFingerInward,
        String connectionStatus,
        OffsetDateTime statusUpdatedAt,
        OffsetDateTime registeredAt,
        boolean isSimulated) {
}
