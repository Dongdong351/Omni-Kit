package com.omnikit.robot.dto;

import com.omnikit.robot.service.RobotCommandType;
import jakarta.validation.constraints.NotEmpty;
import jakarta.validation.constraints.NotNull;
import java.util.List;
import java.util.Map;

/**
 * ROBOT-012 요청 — 일괄 명령. {@code confirmText="BATCH_COMMAND"} 필수.
 * 허용 명령: {@code MOVE_HOME / START}. 정지는 전용 EP {@code /robots/batch/stop}. 그 외(jog/manual)는 단일 EP만.
 */
public record RobotBatchCommandRequest(
        @NotEmpty List<Long> robotIds,
        @NotNull RobotCommandType commandType,
        Map<String, Object> parameters,
        String confirmText) {
}
