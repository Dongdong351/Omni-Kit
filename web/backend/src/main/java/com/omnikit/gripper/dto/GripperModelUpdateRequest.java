package com.omnikit.gripper.dto;

import java.math.BigDecimal;

/**
 * GRIPPER-MODEL-004 요청 (PATCH-like). null 은 미변경.
 */
public record GripperModelUpdateRequest(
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
        String mountType) {
}
