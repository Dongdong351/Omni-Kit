package com.omnikit.robot.dto;

import com.omnikit.robot.service.RobotCommandType;
import jakarta.validation.constraints.NotNull;
import java.util.Map;

/**
 * ROBOT-004 요청. {@code parameters} 는 free-form JSON — 1차 MVP 는 {@code speed}/{@code acceleration} 만
 * 모델 max 와 대조해 검증한다.
 */
public record RobotCommandRequest(
        @NotNull RobotCommandType commandType,
        Map<String, Object> parameters) {
}
