package com.omnikit.mfa.entity;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import java.time.OffsetDateTime;
import java.util.UUID;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;
import org.hibernate.annotations.CreationTimestamp;

@Entity
@Table(name = "mfa_recovery_code")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class MfaRecoveryCode {

    @Id
    @Column(name = "mfa_recovery_code_id", columnDefinition = "uuid")
    private UUID mfaRecoveryCodeId;

    @Column(name = "user_id", nullable = false, columnDefinition = "uuid")
    private UUID userId;

    @Column(name = "code_hash", nullable = false, unique = true)
    private String codeHash;

    @Column(name = "used_at")
    private OffsetDateTime usedAt;

    @CreationTimestamp
    @Column(name = "created_at", nullable = false, updatable = false)
    private OffsetDateTime createdAt;

    public MfaRecoveryCode(UUID mfaRecoveryCodeId, UUID userId, String codeHash) {
        this.mfaRecoveryCodeId = mfaRecoveryCodeId;
        this.userId = userId;
        this.codeHash = codeHash;
    }

    public void markUsed(OffsetDateTime now) {
        if (this.usedAt == null) {
            this.usedAt = now;
        }
    }
}
