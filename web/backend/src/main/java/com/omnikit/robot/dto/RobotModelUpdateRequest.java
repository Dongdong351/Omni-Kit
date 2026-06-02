package com.omnikit.robot.dto;

import java.math.BigDecimal;

/**
 * MODEL-004 요청 (PATCH-like). null 은 미변경.
 */
public record RobotModelUpdateRequest(
        String manufacturer,
        String modelName,
        BigDecimal payloadKg,
        BigDecimal weightKg,
        BigDecimal maxTcpSpeedMmS,
        BigDecimal maxTcpAccelerationMmS2,
        String model3dPath) {
}
