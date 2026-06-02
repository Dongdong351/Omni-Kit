package com.omnikit.alert.entity;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import java.time.OffsetDateTime;
import java.util.UUID;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;

@Entity
@Table(name = "alert_receiver")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class AlertReceiver {

    @Id
    @Column(name = "alert_receiver_id")
    private Long alertReceiverId;

    @Column(name = "alert_id", nullable = false)
    private Long alertId;

    @Column(name = "user_id", nullable = false, columnDefinition = "uuid")
    private UUID userId;

    @Column(name = "is_read", nullable = false)
    private boolean read;

    @Column(name = "read_at")
    private OffsetDateTime readAt;

    public AlertReceiver(Long alertReceiverId, Long alertId, UUID userId) {
        this.alertReceiverId = alertReceiverId;
        this.alertId = alertId;
        this.userId = userId;
        this.read = false;
    }

    public void markRead(OffsetDateTime now) {
        if (this.read) {
            return;
        }
        this.read = true;
        this.readAt = now;
    }
}
