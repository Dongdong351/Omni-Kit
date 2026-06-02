package com.omnikit.websocket.dto;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.omnikit.common.json.JsonStringId;
import java.time.OffsetDateTime;
import java.util.List;
import java.util.UUID;

/**
 * WS-001 {@code robot.status.updated} 페이로드.
 *
 * <p>{@code jointPositions} — evt/status 의 6축 각도 [j1..j6] (로봇이 deg 로 발행,
 * 프론트 normalizeJointPositions 가 deg/rad 자동 판별). status 스트림 외 broadcast
 * (freedrive/job 등) 에선 {@code null}.
 *
 * <p>{@code tcpPose} — evt/status 의 TCP pose [posX,posY,posZ,rotX,rotY,rotZ]
 * (mm/deg). status 스트림 외 broadcast 에선 {@code null}.
 */
@JsonInclude(JsonInclude.Include.ALWAYS)
public record RobotStatusEvent(
        @JsonStringId Long robotId,
        String connectionStatus,
        String operationStatus,
        @JsonStringId Long currentExecutionId,
        @JsonStringId Long attachedGripperId,
        boolean freeDriveActive,
        OffsetDateTime freeDriveStartedAt,
        UUID freeDriveStartedBy,
        OffsetDateTime freeDriveExpiresAt,
        OffsetDateTime updatedAt,
        List<Double> jointPositions,
        List<Double> tcpPose) {
}
