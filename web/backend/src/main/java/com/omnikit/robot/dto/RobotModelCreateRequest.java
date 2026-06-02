package com.omnikit.robot.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Positive;
import jakarta.validation.constraints.Size;
import java.math.BigDecimal;

/**
 * MODEL-003 요청. SQL 컬럼 전부 NOT NULL.
 */
public record RobotModelCreateRequest(
        @NotBlank @Size(max = 100) String manufacturer,
        @NotBlank @Size(max = 100) String modelName,
        @NotNull @Positive BigDecimal payloadKg,
        @NotNull @Positive BigDecimal weightKg,
        @NotNull @Positive BigDecimal maxTcpSpeedMmS,
        @NotNull @Positive BigDecimal maxTcpAccelerationMmS2,
        @NotBlank @Size(max = 300) String model3dPath) {
}
