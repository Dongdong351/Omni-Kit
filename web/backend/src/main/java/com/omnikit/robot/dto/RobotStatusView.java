package com.omnikit.robot.dto;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.omnikit.common.json.JsonStringId;
import java.time.OffsetDateTime;

/**
 * ROBOT-003 응답 — 경량 폴링용. {@code robot_status} 1:1 + {@code updatedBy} 사용자 라벨 + {@code attachedGripper} 상태.
 *
 * <p>1차 MVP 기준 좌표/조인트각/CPU·실행중 작업 ID 는 robot_status 컬럼 부재로 제외 (spec 비고). 1차 MVP는
 * Free Drive 상세도 본 응답에서 제외하고 ROBOT-017 책임으로 분리.
 */
@JsonInclude(JsonInclude.Include.ALWAYS)
public record RobotStatusView(
        @JsonStringId Long robotId,
        String connectionStatus,
        String operationStatus,
        OffsetDateTime updatedAt,
        UpdatedBy updatedBy,
        AttachedGripper attachedGripper) {

    public record UpdatedBy(String userId, String name) {}

    public record AttachedGripper(
            @JsonStringId Long gripperId,
            String serialNumber,
            String connectionStatus,
            @JsonStringId Long assignmentId) {}
}
