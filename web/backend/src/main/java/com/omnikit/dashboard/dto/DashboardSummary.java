package com.omnikit.dashboard.dto;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.omnikit.common.json.JsonStringId;
import java.time.OffsetDateTime;
import java.util.List;

/**
 * DASH-001 응답.
 *
 * <p>{@code recentAlerts} 는 1차 MVP에서 빈 배열 (2차 MVP 알림 도메인 활성화 시 채움).
 */
@JsonInclude(JsonInclude.Include.ALWAYS)
public record DashboardSummary(
        @JsonStringId Long selectedRobotId,
        List<RobotRow> robots,
        CurrentRobotStatus currentRobotStatus,
        CurrentExecution currentExecution,
        List<LogEntry> recentLogs,
        List<Object> recentAlerts) {

    public record RobotRow(
            @JsonStringId Long robotId,
            String name,
            @JsonStringId Long robotModelId,
            String modelName,
            String connectionStatus,
            String operationStatus) {}

    public record CurrentRobotStatus(
            @JsonStringId Long robotId,
            String connectionStatus,
            String operationStatus,
            @JsonStringId Long currentExecutionId,
            OffsetDateTime updatedAt) {}

    public record CurrentExecution(
            @JsonStringId Long executionId,
            @JsonStringId Long robotId,
            String robotName,
            @JsonStringId Long recipeId,
            String recipeName,
            String status,
            OffsetDateTime startedAt) {}

    public record LogEntry(
            String logType,
            String title,
            String message,
            String severity,
            OffsetDateTime createdAt) {}
}
