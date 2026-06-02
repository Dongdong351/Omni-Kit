package com.omnikit.monitoring.service;

import com.omnikit.common.exception.DomainException;
import com.omnikit.common.exception.ErrorCode;
import com.omnikit.common.jwt.JwtClaims;
import com.omnikit.config.MqttLifecycleManager;
import com.omnikit.monitoring.dto.MonitoringStatus;
import com.omnikit.robot.entity.Robot;
import com.omnikit.robot.entity.RobotStatus;
import com.omnikit.robot.repository.RobotRepository;
import com.omnikit.robot.repository.RobotStatusRepository;
import com.sun.management.OperatingSystemMXBean;
import jakarta.persistence.EntityManager;
import jakarta.persistence.PersistenceContext;
import java.lang.management.ManagementFactory;
import java.util.List;
import java.util.Map;
import java.util.function.Function;
import java.util.stream.Collectors;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/**
 * MON-001 GET /monitoring/status — Spring Boot / FastAPI / Postgres / Redis / MQTT 상태 + 로봇 연결 + 리소스.
 *
 * <p>권한: admin/manager 만 (operator → AUTH_009).
 *
 * <p>1차 MVP 메모:
 * <ul>
 *   <li>{@code fastApiStatus}: AI Agent(정지용 3차 MVP) 미배포 → 항상 {@code NOT_DEPLOYED}</li>
 *   <li>{@code mqttStatus}: MQTT HELD (정책 P-ROB-01) → {@code SIMULATED}</li>
 *   <li>{@code postgresStatus}: {@code SELECT 1} 시도 → UP/DOWN</li>
 *   <li>{@code redisStatus}: PING → UP/DOWN</li>
 *   <li>{@code cpuUsage}: {@code com.sun.management.OperatingSystemMXBean#getProcessCpuLoad} (0~1)</li>
 *   <li>{@code memoryUsage}: heap used / heap max (0~1)</li>
 * </ul>
 */
@Service
@RequiredArgsConstructor
@Slf4j
public class MonitoringService {

    private final RobotRepository robotRepository;
    private final RobotStatusRepository robotStatusRepository;
    private final StringRedisTemplate redisTemplate;
    private final MqttLifecycleManager mqttLifecycleManager;

    @PersistenceContext
    private EntityManager entityManager;

    @Transactional(readOnly = true)
    public MonitoringStatus snapshot(JwtClaims requester) {
        if (!"admin".equals(requester.authority()) && !"manager".equals(requester.authority())) {
            throw new DomainException(ErrorCode.AUTH_009, "operator cannot access monitoring");
        }

        return new MonitoringStatus(
                "UP",                       // springBootStatus
                "NOT_DEPLOYED",             // fastApiStatus
                pingPostgres(),
                pingRedis(),
                mqttLifecycleManager.isMqttConnected() ? "UP" : "DOWN",
                listRobotConnections(requester),
                processCpuLoad(),
                heapUsageRatio());
    }

    private String pingPostgres() {
        try {
            entityManager.createNativeQuery("SELECT 1").getSingleResult();
            return "UP";
        } catch (Exception e) {
            log.warn("postgres ping failed: {}", e.getMessage());
            return "DOWN";
        }
    }

    private String pingRedis() {
        try {
            var factory = redisTemplate.getConnectionFactory();
            if (factory == null) return "DOWN";
            try (var conn = factory.getConnection()) {
                String pong = conn.ping();
                return pong != null && !pong.isBlank() ? "UP" : "DOWN";
            }
        } catch (Exception e) {
            log.warn("redis ping failed: {}", e.getMessage());
            return "DOWN";
        }
    }

    private List<MonitoringStatus.RobotConnection> listRobotConnections(JwtClaims requester) {
        boolean isAdmin = "admin".equals(requester.authority());
        List<Long> scopedGroups = isAdmin ? List.of() : nonNull(requester.groups());

        List<Robot> robots = robotRepository.findAll().stream()
                .filter(r -> !r.isDeleted())
                .filter(r -> isAdmin || (r.getGroupId() != null && scopedGroups.contains(r.getGroupId())))
                .toList();
        if (robots.isEmpty()) return List.of();

        List<Long> ids = robots.stream().map(Robot::getRobotId).toList();
        Map<Long, RobotStatus> statuses = robotStatusRepository.findAllById(ids).stream()
                .collect(Collectors.toMap(RobotStatus::getRobotId, Function.identity()));

        return robots.stream()
                .map(r -> {
                    RobotStatus s = statuses.get(r.getRobotId());
                    return new MonitoringStatus.RobotConnection(
                            r.getRobotId(),
                            r.getName(),
                            s == null ? "DISCONNECTED" : (s.isConnectionStatus() ? "CONNECTED" : "DISCONNECTED"),
                            s == null ? "IDLE" : s.getOperationStatus().name());
                })
                .toList();
    }

    private Double processCpuLoad() {
        try {
            OperatingSystemMXBean os = (OperatingSystemMXBean) ManagementFactory.getOperatingSystemMXBean();
            double load = os.getProcessCpuLoad();
            return load < 0 ? null : load;
        } catch (Throwable t) {
            return null;
        }
    }

    private Double heapUsageRatio() {
        try {
            var bean = ManagementFactory.getMemoryMXBean();
            long used = bean.getHeapMemoryUsage().getUsed();
            long max = bean.getHeapMemoryUsage().getMax();
            if (max <= 0) return null;
            return (double) used / (double) max;
        } catch (Throwable t) {
            return null;
        }
    }

    private static <T> List<T> nonNull(List<T> list) {
        return list == null ? List.of() : list;
    }
}
