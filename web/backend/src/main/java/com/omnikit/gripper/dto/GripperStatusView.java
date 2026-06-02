package com.omnikit.gripper.dto;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.omnikit.common.json.JsonStringId;
import java.time.OffsetDateTime;

/**
 * GRIPPER-009 응답 — 경량 폴링용.
 */
@JsonInclude(JsonInclude.Include.ALWAYS)
public record GripperStatusView(
        @JsonStringId Long gripperId,
        String connectionStatus,
        OffsetDateTime updatedAt,
        UpdatedBy updatedBy) {

    public record UpdatedBy(String userId, String name) {}
}
