package com.omnikit.recipe.dto;

import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotEmpty;
import java.util.List;

/**
 * JOB-008 요청. {@code confirmText="EXECUTE_SELECTED_ROBOTS"} 필수, {@code Idempotency-Key} 필수.
 */
public record JobBatchExecuteRequest(
        @NotEmpty List<Long> robotIds,
        @Min(1) Integer repeatCount,
        @NotBlank String confirmText) {
}
