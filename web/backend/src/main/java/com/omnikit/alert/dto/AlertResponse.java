package com.omnikit.alert.dto;

import java.time.OffsetDateTime;

public record AlertResponse(
        String alertId,
        String senderId,
        String senderName,
        String alertType,
        String severity,
        String title,
        String content,
        String logId,
        String logType,
        boolean isRead,
        OffsetDateTime readAt,
        long recipientCount,
        OffsetDateTime createdAt) {
}
