package com.omnikit.robot.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;
import java.time.OffsetDateTime;

/**
 * ROBOT-010 요청 — admin 신규 로봇 등록.
 *
 * <p>{@code groupId}/{@code robotModelId}/{@code serialNumber}/{@code name} 필수.
 * 활성 시리얼 글로벌 UNIQUE, 같은 그룹 내 name UNIQUE.
 */
public record AdminRobotRegisterRequest(
        @NotNull Long groupId,
        @NotNull Long robotModelId,
        @NotBlank @Size(max = 100) String serialNumber,
        @NotBlank @Size(max = 100) String name,
        String mqttTopic,
        String firmwareVersion,
        OffsetDateTime installedAt,
        OffsetDateTime lastMaintenanceAt) {
}
