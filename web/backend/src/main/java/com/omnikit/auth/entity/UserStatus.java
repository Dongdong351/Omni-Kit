package com.omnikit.auth.entity;

/**
 * 사용자 상태 (SQL: {@code user.status}, CHECK {@code IN ('ACTIVE','INACTIVE','DELETED')}, 정책 user-2-d).
 *
 * <p>SITE-019(soft delete)·SITE-020(위임) 흐름에서 INACTIVE/DELETED 전환.
 */
public enum UserStatus {
    ACTIVE,
    INACTIVE,
    DELETED;

    public boolean canLogin() {
        return this == ACTIVE;
    }
}
