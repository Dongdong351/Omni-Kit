package com.omnikit.auth.entity;

import jakarta.persistence.*;
import java.time.OffsetDateTime;
import java.util.UUID;
import lombok.AccessLevel;
import lombok.Builder;
import lombok.Getter;
import lombok.NoArgsConstructor;
import org.hibernate.annotations.CreationTimestamp;
import org.hibernate.annotations.UpdateTimestamp;

/**
 * 사용자 (SQL: {@code "user"} — PostgreSQL 예약어 쌍따옴표 필수).
 *
 * <p>식별: {@code (site_id, employee_number)} composite UNIQUE (정책 user-1-a).
 * 로그인 식별자는 {@code site.site_code + employee_number + password} 3필드.
 */
@Entity
@Table(name = "\"user\"")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class User {

    @Id
    @Column(name = "user_id", columnDefinition = "uuid")
    private UUID userId;

    @Column(name = "site_id", nullable = false)
    private Long siteId;

    @Column(name = "employee_number", nullable = false)
    private String employeeNumber;

    @Column(nullable = false)
    private String name;

    @Column(name = "password_hash", nullable = false)
    private String passwordHash;

    @Enumerated(EnumType.STRING)
    @Column(nullable = false, length = 20)
    private Authority authority;

    @Enumerated(EnumType.STRING)
    @Column(nullable = false, length = 20)
    private UserStatus status;

    @CreationTimestamp
    @Column(name = "created_at", nullable = false, updatable = false)
    private OffsetDateTime createdAt;

    @UpdateTimestamp
    @Column(name = "updated_at")
    private OffsetDateTime updatedAt;

    @Builder
    private User(UUID userId, Long siteId, String employeeNumber, String name,
                 String passwordHash, Authority authority, UserStatus status) {
        this.userId = userId;
        this.siteId = siteId;
        this.employeeNumber = employeeNumber;
        this.name = name;
        this.passwordHash = passwordHash;
        this.authority = authority != null ? authority : Authority.operator;
        this.status = status != null ? status : UserStatus.ACTIVE;
    }

    /** AUTH-012: 본인 회원정보 수정 — name만 변경 가능 (정책 user-5-b). */
    public void updateName(String name) {
        if (name == null || name.isBlank()) {
            throw new IllegalArgumentException("name must not be blank");
        }
        this.name = name;
    }

    /** SITE-019 soft delete. */
    public void deactivate() {
        this.status = UserStatus.INACTIVE;
    }

    /** SITE-019 hard tombstone (재가입 차단). */
    public void markDeleted() {
        this.status = UserStatus.DELETED;
    }

    /** SITE-020 admin-transfer 후 자동 강등. */
    public void demoteToManager() {
        this.authority = Authority.manager;
    }

    /** SITE-020 admin 승격. */
    public void promoteToAdmin() {
        this.authority = Authority.admin;
    }

    /** SITE-012 권한 변경 (admin 임명은 거부, SITE_005). */
    public void changeAuthority(Authority newAuthority) {
        if (newAuthority == Authority.admin) {
            throw new IllegalStateException("admin assignment is forbidden; use admin-transfer (SITE-020)");
        }
        this.authority = newAuthority;
    }
}
