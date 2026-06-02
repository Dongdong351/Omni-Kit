package com.omnikit.robot.dto;

import java.time.OffsetDateTime;

/**
 * ROBOT-011 요청 — admin 마스터 PATCH-like 수정. null 인 필드는 미변경.
 */
public record AdminRobotUpdateRequest(
        Long groupId,
        Long robotModelId,
        String serialNumber,
        String name,
        String mqttTopic,
        String firmwareVersion,
        OffsetDateTime installedAt,
        OffsetDateTime lastMaintenanceAt) {
}
