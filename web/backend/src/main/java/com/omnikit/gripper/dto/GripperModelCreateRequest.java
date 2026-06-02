package com.omnikit.gripper.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Positive;
import jakarta.validation.constraints.Size;
import java.math.BigDecimal;

/**
 * GRIPPER-MODEL-003 요청. SQL 컬럼 전부 NOT NULL.
 *
 * <p>서버 검증: {@code gripForceMin ≤ Max}, {@code gripSpeedMin ≤ Max}, 음수 거부 — 위반은 {@code GRIPPER_MODEL_003}.
 */
public record GripperModelCreateRequest(
        @NotBlank @Size(max = 100) String manufacturer,
        @NotBlank @Size(max = 100) String modelName,
        @NotNull @Positive BigDecimal payloadForceFitKg,
        @NotNull @Positive Integer strokeMm,
        @NotNull @Positive BigDecimal gripForceMinN,
        @NotNull @Positive BigDecimal gripForceMaxN,
        @NotNull @Positive Integer gripSpeedMinMmS,
        @NotNull @Positive Integer gripSpeedMaxMmS,
        @NotNull Object gripWidthRangesJson,
        @NotNull @Positive BigDecimal weightKg,
        @NotBlank @Size(max = 100) String mountType) {
}
