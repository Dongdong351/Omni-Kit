package com.omnikit.robot.dto;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.omnikit.common.json.JsonStringId;
import java.util.List;

/**
 * ROBOT-012 응답 — 일괄 결과. 로봇별 acceptance/REJECTION 사유 포함.
 */
@JsonInclude(JsonInclude.Include.ALWAYS)
public record RobotBatchCommandResponse(
        String batchRequestId,
        List<Result> results) {

    public record Result(
            @JsonStringId Long robotId,
            String robotName,
            boolean accepted,
            String status,
            String message) {}
}
