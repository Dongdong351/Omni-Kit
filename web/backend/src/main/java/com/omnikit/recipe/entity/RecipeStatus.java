package com.omnikit.recipe.entity;

/**
 * {@code recipe.status} CHECK enum.
 *
 * <p>{@code DRAFT}: 작성 중 — MAINTENANCE 로봇에서 시범 실행 허용 (정책 1-a).
 * {@code PUBLISHED}: 운영 준비 완료 — IDLE 로봇에서 실행 가능.
 * {@code ARCHIVED}: 비활성 (soft delete 대용, JOB-005).
 */
public enum RecipeStatus {
    DRAFT,
    PUBLISHED,
    ARCHIVED
}
