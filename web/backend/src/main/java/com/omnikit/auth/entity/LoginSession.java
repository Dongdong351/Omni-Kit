package com.omnikit.auth.entity;

import jakarta.persistence.*;
import java.time.OffsetDateTime;
import java.util.UUID;
import lombok.AccessLevel;
import lombok.Builder;
import lombok.Getter;
import lombok.NoArgsConstructor;
import org.hibernate.annotations.CreationTimestamp;

/**
 * 로그인 세션 (refresh token rotation).
 *
 * <p>{@code session_token_hash}는 Refresh Token 또는 access-only 세션 식별자의 SHA-256 해시. 평문 저장 금지.
 * {@code device_id}는 WebAuthn 인증 전 password/MFA 세션에서는 {@code null}일 수 있다.
 * 정책 §7-6-②: 활성 추적은 {@code last_seen_at}을 인증 인터셉터가 매 요청 갱신 (CLIENT-002 heartbeat 폐지).
 */
@Entity
@Table(name = "login_session")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class LoginSession {

    @Id
    @Column(name = "client_session_id", columnDefinition = "uuid")
    private UUID clientSessionId;

    @Column(name = "user_id", nullable = false, columnDefinition = "uuid")
    private UUID userId;

    @Column(name = "device_id", columnDefinition = "uuid")
    private UUID deviceId;

    @Column(name = "session_token_hash", nullable = false, unique = true)
    private String sessionTokenHash;

    @Column(name = "user_agent", nullable = false)
    private String userAgent;

    @CreationTimestamp
    @Column(name = "created_at", nullable = false, updatable = false)
    private OffsetDateTime createdAt;

    @Column(name = "last_seen_at")
    private OffsetDateTime lastSeenAt;

    @Column(name = "expires_at", nullable = false)
    private OffsetDateTime expiresAt;

    @Column(name = "revoked_at")
    private OffsetDateTime revokedAt;

    @Column(name = "revoked_reason", columnDefinition = "TEXT")
    private String revokedReason;

    @Builder
    private LoginSession(UUID clientSessionId, UUID userId, UUID deviceId,
                         String sessionTokenHash, String userAgent, OffsetDateTime expiresAt) {
        this.clientSessionId = clientSessionId;
        this.userId = userId;
        this.deviceId = deviceId;
        this.sessionTokenHash = sessionTokenHash;
        this.userAgent = userAgent;
        this.expiresAt = expiresAt;
    }

    public void touch(OffsetDateTime now) {
        this.lastSeenAt = now;
    }

    public void rotateTokenHash(String newHash, OffsetDateTime newExpiresAt) {
        this.sessionTokenHash = newHash;
        this.expiresAt = newExpiresAt;
    }

    public void revoke(OffsetDateTime now, String reason) {
        if (this.revokedAt != null) return;
        this.revokedAt = now;
        this.revokedReason = reason;
    }

    public boolean isActive(OffsetDateTime now) {
        return this.revokedAt == null && this.expiresAt.isAfter(now);
    }
}
