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
import org.hibernate.annotations.UpdateTimestamp;

@Entity
@Table(name = "mfa_factor")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class MfaFactor {

    private static final String TOTP = "TOTP";

    @Id
    @Column(name = "mfa_factor_id", columnDefinition = "uuid")
    private UUID mfaFactorId;

    @Column(name = "user_id", nullable = false, columnDefinition = "uuid")
    private UUID userId;

    @Column(name = "factor_type", nullable = false)
    private String factorType;

    @Column(name = "secret_encrypted", nullable = false)
    private String secretEncrypted;

    @Column(name = "display_name")
    private String displayName;

    @Column(nullable = false)
    private boolean enabled;

    @Column(name = "last_used_at")
    private OffsetDateTime lastUsedAt;

    @Column(name = "last_used_counter", nullable = false)
    private int lastUsedCounter;

    @CreationTimestamp
    @Column(name = "created_at", nullable = false, updatable = false)
    private OffsetDateTime createdAt;

    @UpdateTimestamp
    @Column(name = "updated_at")
    private OffsetDateTime updatedAt;

    public MfaFactor(UUID mfaFactorId, UUID userId, String secretEncrypted, String displayName) {
        this.mfaFactorId = mfaFactorId;
        this.userId = userId;
        this.factorType = TOTP;
        this.secretEncrypted = secretEncrypted;
        this.displayName = displayName;
        this.enabled = false;
        this.lastUsedCounter = 0;
    }

    public boolean isActive() {
        return enabled;
    }

    public void activate(OffsetDateTime now, int counter) {
        this.enabled = true;
        recordUsage(now, counter);
    }

    public void recordUsage(OffsetDateTime now, int counter) {
        this.lastUsedAt = now;
        this.lastUsedCounter = counter;
    }
}
