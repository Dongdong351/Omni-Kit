package com.omnikit.auth.entity;

/**
 * 사용자 권한 (SQL: {@code user.authority}, CHECK {@code IN ('admin','manager','operator')}).
 *
 * <p>JPA validate 호환성을 위해 enum name이 DB 값과 정확히 일치하도록 소문자 유지.
 */
public enum Authority {
    admin,
    manager,
    operator;

    public boolean isAdmin() {
        return this == admin;
    }

    public boolean isManager() {
        return this == manager;
    }

    public boolean isOperator() {
        return this == operator;
    }
}
