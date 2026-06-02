package com.omnikit.gripper.dto;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.omnikit.common.json.JsonStringId;
import java.math.BigDecimal;
import java.time.OffsetDateTime;

/**
 * GRIPPER-002 응답 — GRIPPER-001 행 + {@code createdAt}/{@code updatedAt} + 부착된 {@code gripper_model} 전체 사양.
 */
@JsonInclude(JsonInclude.Include.ALWAYS)
public record GripperDetail(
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
        OffsetDateTime deletedAt,
        OffsetDateTime createdAt,
        OffsetDateTime updatedAt,
        ModelDetail model) {

    public record ModelDetail(
            @JsonStringId Long gripperModelId,
            String manufacturer,
            String modelName,
            BigDecimal payloadForceFitKg,
            Integer strokeMm,
            BigDecimal gripForceMinN,
            BigDecimal gripForceMaxN,
            Integer gripSpeedMinMmS,
            Integer gripSpeedMaxMmS,
            Object gripWidthRangesJson,
            BigDecimal weightKg,
            String mountType) {}
}
