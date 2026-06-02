package com.omnikit.robot.dto;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.omnikit.common.json.JsonStringId;
import java.math.BigDecimal;
import java.time.OffsetDateTime;

/**
 * MODEL-001 / MODEL-002 응답. {@code createdAt}/{@code updatedAt} 는 detail 응답에서만 채워진다.
 */
@JsonInclude(JsonInclude.Include.ALWAYS)
public record RobotModelView(
        @JsonStringId Long robotModelId,
        String manufacturer,
        String modelName,
        BigDecimal payloadKg,
        BigDecimal weightKg,
        BigDecimal maxTcpSpeedMmS,
        BigDecimal maxTcpAccelerationMmS2,
        String model3dPath,
        OffsetDateTime deletedAt,
        OffsetDateTime createdAt,
        OffsetDateTime updatedAt) {
}
