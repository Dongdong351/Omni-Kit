package com.omnikit.device.entity;

import com.omnikit.common.exception.DomainException;
import com.omnikit.common.exception.ErrorCode;
import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import java.time.OffsetDateTime;
import java.util.UUID;
import lombok.AccessLevel;
import lombok.Builder;
import lombok.Getter;
import lombok.NoArgsConstructor;
import org.hibernate.annotations.CreationTimestamp;
import org.hibernate.annotations.UpdateTimestamp;

/** WebAuthn-backed site-bound device whitelist entry. */
@Entity
@Table(name = "device")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class Device {

    @Id
    @Column(name = "device_id", columnDefinition = "uuid")
    private UUID deviceId;

    @Column(name = "site_id", nullable = false)
    private Long siteId;

    @Column(name = "install_id", nullable = false, unique = true)
    private String installId;

    @Column(name = "device_name", nullable = false)
    private String deviceName;

    @Enumerated(EnumType.STRING)
    @Column(name = "device_type", nullable = false, length = 20)
    private DeviceType deviceType;

    @Enumerated(EnumType.STRING)
    @Column(nullable = false, length = 20)
    private DeviceStatus status;

    @Column(name = "registered_by", nullable = false, columnDefinition = "uuid")
    private UUID registeredBy;

    @Column(name = "approved_by", columnDefinition = "uuid")
    private UUID approvedBy;

    @Column(name = "approved_at")
    private OffsetDateTime approvedAt;

    @Column(name = "blocked_by", columnDefinition = "uuid")
    private UUID blockedBy;

    @Column(name = "blocked_at")
    private OffsetDateTime blockedAt;

    @Column(name = "signature_count", nullable = false)
    private int signatureCount;

    @Column(name = "failed_attempt_count", nullable = false)
    private int failedAttemptCount;

    @Column(name = "first_failed_attempt_at")
    private OffsetDateTime firstFailedAttemptAt;

    @Column(name = "webauthn_credential_id")
    private String webauthnCredentialId;

    @Column(name = "webauthn_public_key", columnDefinition = "TEXT")
    private String webauthnPublicKey;

    @CreationTimestamp
    @Column(name = "created_at", nullable = false, updatable = false)
    private OffsetDateTime createdAt;

    @UpdateTimestamp
    @Column(name = "updated_at")
    private OffsetDateTime updatedAt;

    @Builder
    private Device(UUID deviceId, Long siteId, String installId, String deviceName,
                   DeviceType deviceType, UUID registeredBy) {
        this.deviceId = deviceId;
        this.siteId = siteId;
        this.installId = installId;
        this.deviceName = deviceName;
        this.deviceType = deviceType;
        this.registeredBy = registeredBy;
        this.status = DeviceStatus.PENDING;
        this.signatureCount = 0;
        this.failedAttemptCount = 0;
    }

    public void attachCredential(String credentialId, String publicKey, int signatureCount) {
        this.webauthnCredentialId = credentialId;
        this.webauthnPublicKey = publicKey;
        this.signatureCount = Math.max(signatureCount, 0);
    }

    public void refreshPendingRegistration(String deviceName, DeviceType deviceType, UUID registeredBy,
                                           String credentialId, String publicKey, int signatureCount) {
        if (this.status != DeviceStatus.PENDING) {
            throw new DomainException(ErrorCode.AUTH_025);
        }
        this.deviceName = deviceName;
        this.deviceType = deviceType;
        this.registeredBy = registeredBy;
        attachCredential(credentialId, publicKey, signatureCount);
    }

    public void approve(UUID adminUserId, OffsetDateTime now) {
        if (this.status == DeviceStatus.BLOCKED) {
            throw new DomainException(ErrorCode.CLIENT_009);
        }
        if (this.status == DeviceStatus.APPROVED) {
            throw new DomainException(ErrorCode.CLIENT_010);
        }
        // PENDING / REVOKED / REVOKED_PENDING_REAPPROVAL → APPROVED.
        // 재승인 케이스도 approvedAt 만 최신화 (정책 D6-b — REVOKED → APPROVED 복귀).
        this.status = DeviceStatus.APPROVED;
        this.approvedBy = adminUserId;
        this.approvedAt = now;
        this.blockedBy = null;
        this.blockedAt = null;
    }

    /**
     * 사용자가 REVOKED 기기로 재로그인 시도해 재승인 요청을 보낸 상태.
     * REVOKED → REVOKED_PENDING_REAPPROVAL 로 전이.
     * 이미 REVOKED_PENDING_REAPPROVAL 이면 메시지만 수정해 재발송하는 케이스 — 상태 변경 없이 무시.
     */
    public void requestReapproval() {
        if (this.status == DeviceStatus.REVOKED) {
            this.status = DeviceStatus.REVOKED_PENDING_REAPPROVAL;
            return;
        }
        if (this.status == DeviceStatus.REVOKED_PENDING_REAPPROVAL) {
            return; // 이미 요청 중인 상태 — 호출은 메시지 갱신용. status 그대로.
        }
        throw new DomainException(ErrorCode.CLIENT_010,
                "재승인 요청은 REVOKED 또는 REVOKED_PENDING_REAPPROVAL 상태에서만 가능합니다.");
    }

    public void block(UUID adminUserId, OffsetDateTime now) {
        if (this.status == DeviceStatus.BLOCKED) {
            throw new DomainException(ErrorCode.CLIENT_010);
        }
        this.status = DeviceStatus.BLOCKED;
        this.blockedBy = adminUserId;
        this.blockedAt = now;
    }

    public void unblock(OffsetDateTime now, UUID adminUserId) {
        if (this.status != DeviceStatus.BLOCKED) {
            throw new DomainException(ErrorCode.CLIENT_010, "device is not blocked");
        }
        this.status = DeviceStatus.APPROVED;
        this.blockedBy = null;
        this.blockedAt = null;
        this.approvedBy = adminUserId;
        this.approvedAt = now;
    }

    public void revoke() {
        if (this.status == DeviceStatus.REVOKED || this.status == DeviceStatus.REVOKED_PENDING_REAPPROVAL) {
            throw new DomainException(ErrorCode.CLIENT_010);
        }
        this.status = DeviceStatus.REVOKED;
    }

    public void recordFailedAttempt(OffsetDateTime now) {
        if (this.firstFailedAttemptAt == null || this.firstFailedAttemptAt.plusHours(24).isBefore(now)) {
            this.firstFailedAttemptAt = now;
            this.failedAttemptCount = 1;
            return;
        }
        this.failedAttemptCount += 1;
    }

    public void clearFailedAttempts() {
        this.failedAttemptCount = 0;
        this.firstFailedAttemptAt = null;
    }

    public void bumpSignatureCount(int newCount) {
        if (newCount < this.signatureCount) {
            throw new DomainException(ErrorCode.AUTH_028, "signature counter regression");
        }
        this.signatureCount = newCount;
    }

    public boolean isLocked(OffsetDateTime now) {
        if (this.firstFailedAttemptAt == null || this.failedAttemptCount <= 0) {
            return false;
        }
        boolean shortLock = this.failedAttemptCount >= 5 && this.firstFailedAttemptAt.plusMinutes(5).isAfter(now);
        boolean longLock = this.failedAttemptCount >= 30 && this.firstFailedAttemptAt.plusHours(24).isAfter(now);
        return shortLock || longLock;
    }
}
