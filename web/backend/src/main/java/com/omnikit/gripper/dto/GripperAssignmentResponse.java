package com.omnikit.gripper.dto;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.omnikit.common.json.JsonStringId;
import java.time.OffsetDateTime;
import java.util.UUID;

/**
 * GRIPPER-007 / GRIPPER-008 공통 응답.
 *
 * <p>{@code workType} 은 {@code "ATTACH"} 또는 {@code "DETACH"} 문자열 (BOOLEAN→Enum 변환).
 * {@code gripper} 는 부착 응답에서만 채워지고, 탈착 응답에서도 동일 그리퍼 정보를 포함한다 (이력 추적용).
 */
@JsonInclude(JsonInclude.Include.ALWAYS)
public record GripperAssignmentResponse(
        @JsonStringId Long assignmentId,
        @JsonStringId Long robotId,
        @JsonStringId Long gripperId,
        String workType,
        UUID performedBy,
        OffsetDateTime createdAt,
        GripperSummaryNested gripper) {

    public record GripperSummaryNested(
            @JsonStringId Long gripperId,
            String serialNumber,
            ModelLabel model) {

        public record ModelLabel(String manufacturer, String modelName) {}
    }
}
