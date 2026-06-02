package com.omnikit.recipe.dto;

import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotNull;

/**
 * JOB-006 요청. {@code repeatCount} 1 ~ 1000. {@code Idempotency-Key} 헤더 필수.
 */
public record JobExecuteRequest(
        @NotNull Long robotId,
        @Min(1) Integer repeatCount) {
}
