package com.omnikit.common.userlog;

import jakarta.persistence.*;
import java.time.OffsetDateTime;
import java.util.UUID;
import lombok.AccessLevel;
import lombok.Builder;
import lombok.Getter;
import lombok.NoArgsConstructor;
import org.hibernate.annotations.CreationTimestamp;

/**
 * 유저 로그 (SQL {@code user_log}, omni-kit.sql §6).
 *
 * <p>{@code log_type} CHECK enum: USER/LOGIN/MFA/DEVICE/SITE/GROUP/ROBOT/RECIPE/AUDIT.
 * {@code severity} CHECK enum: INFO/WARN/ERROR/CRITICAL.
 *
 * <p>{@code group_id} NOT NULL — 사이트 풀(NULL 그룹) 로봇 명령 등 그룹 컨텍스트가 없는 이벤트는
 * 호출 측에서 그룹 ID 를 강제 결정해 넘긴다 (admin 의 경우 robot.group_id 또는 사용자 첫 그룹).
 */
@Entity
@Table(name = "user_log")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class UserLog {

    @Id
    @Column(name = "log_id")
    private Long logId;

    @Column(name = "group_id", nullable = false)
    private Long groupId;

    @Column(name = "user_id", nullable = false, columnDefinition = "uuid")
    private UUID userId;

    @Column(name = "log_type", nullable = false)
    private String logType;

    @Column(nullable = false)
    private String title;

    @Column(columnDefinition = "TEXT")
    private String content;

    @Column(nullable = false)
    private String severity;

    @CreationTimestamp
    @Column(name = "created_at", nullable = false, updatable = false)
    private OffsetDateTime createdAt;

    @Builder
    private UserLog(Long logId, Long groupId, UUID userId, String logType, String title, String content, String severity) {
        this.logId = logId;
        this.groupId = groupId;
        this.userId = userId;
        this.logType = logType;
        this.title = title;
        this.content = content;
        this.severity = severity;
    }
}
