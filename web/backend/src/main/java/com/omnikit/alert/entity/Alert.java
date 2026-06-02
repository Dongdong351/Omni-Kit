package com.omnikit.alert.entity;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import java.time.OffsetDateTime;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;
import org.hibernate.annotations.CreationTimestamp;

@Entity
@Table(name = "alert")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class Alert {

    @Id
    @Column(name = "alert_id")
    private Long alertId;

    @Column(name = "sender_id", nullable = false)
    private String senderId;

    @Column(name = "log_id")
    private Long logId;

    @Column(name = "log_type")
    private String logType;

    @Column(name = "alert_type", nullable = false)
    private String alertType;

    @Column(nullable = false)
    private String severity;

    @Column(nullable = false)
    private String title;

    @Column(columnDefinition = "TEXT")
    private String content;

    @CreationTimestamp
    @Column(name = "created_at", nullable = false, updatable = false)
    private OffsetDateTime createdAt;

    public Alert(Long alertId, String senderId, String alertType, String severity, String title, String content) {
        this.alertId = alertId;
        this.senderId = senderId;
        this.alertType = alertType;
        this.severity = severity;
        this.title = title;
        this.content = content;
        this.createdAt = OffsetDateTime.now();
    }
}
