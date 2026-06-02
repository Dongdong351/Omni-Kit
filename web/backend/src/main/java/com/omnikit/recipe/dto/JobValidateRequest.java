package com.omnikit.recipe.dto;

import jakarta.validation.constraints.NotNull;

/**
 * JOB-007 요청 — 실행 전 사전 검증 (DB write 없음).
 */
public record JobValidateRequest(
        @NotNull Long robotId) {
}
