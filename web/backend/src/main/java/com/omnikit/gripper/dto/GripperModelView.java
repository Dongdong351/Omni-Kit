package com.omnikit.gripper.dto;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.omnikit.common.json.JsonStringId;
import java.math.BigDecimal;
import java.time.OffsetDateTime;

/**
 * GRIPPER-MODEL-001/002 응답. {@code gripWidthRangesJson} 은 JSONB 컬럼을 그대로 Object 로 노출.
 */
@JsonInclude(JsonInclude.Include.ALWAYS)
public record GripperModelView(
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
        String mountType,
        OffsetDateTime deletedAt,
        OffsetDateTime createdAt,
        OffsetDateTime updatedAt) {
}
