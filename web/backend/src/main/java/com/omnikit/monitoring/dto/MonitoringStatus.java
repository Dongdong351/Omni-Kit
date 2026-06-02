package com.omnikit.monitoring.dto;

import com.fasterxml.jackson.annotation.JsonInclude;
import java.util.List;

/**
 * MON-001 응답 — 운영 모니터링 스냅샷.
 *
 * <p>1차 MVP {@code fastApiStatus}/{@code mqttStatus} 는 미배포(HELD)로 고정값. {@code cpuUsage}/{@code memoryUsage}
 * 는 JVM/OS MXBean 기반 (0.0~1.0 비율).
 */
@JsonInclude(JsonInclude.Include.ALWAYS)
public record MonitoringStatus(
        String springBootStatus,
        String fastApiStatus,
        String postgresStatus,
        String redisStatus,
        String mqttStatus,
        List<RobotConnection> robots,
        Double cpuUsage,
        Double memoryUsage) {

    public record RobotConnection(
            Long robotId,
            String name,
            String connectionStatus,
            String operationStatus) {}
}
