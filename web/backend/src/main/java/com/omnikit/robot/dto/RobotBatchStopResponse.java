package com.omnikit.robot.dto;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.omnikit.common.json.JsonStringId;
import java.util.List;

/**
 * ROBOT-013 응답 — 로봇별 정지 결과.
 */
@JsonInclude(JsonInclude.Include.ALWAYS)
public record RobotBatchStopResponse(
        List<Result> results) {

    public record Result(
            @JsonStringId Long robotId,
            boolean stopped,
            String message) {}
}
