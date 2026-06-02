package com.omnikit.simulator;

import com.omnikit.common.id.IdGenerator;
import com.omnikit.recipe.entity.RecipeLog;
import com.omnikit.recipe.repository.RecipeLogRepository;
import com.omnikit.recipe.repository.RobotRecipeRepository;
import com.omnikit.websocket.WsBroadcaster;
import jakarta.persistence.EntityManager;
import jakarta.persistence.PersistenceContext;
import java.time.Duration;
import java.time.OffsetDateTime;
import java.util.List;
import java.util.UUID;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

/**
 * SIMULATED 어댑터 — 실행 진행 자동 전이 워커 (정책 P-ROB-01).
 *
 * <p>1차 MVP는 MQTT HELD 상태로, 실제 로봇 telemetry 가 없다. 본 워커는 다음과 같이 동작한다:
 * <ul>
 *   <li>2초 주기로 {@code robot_status.operation_status='RUNNING'} + 시뮬레이션 로봇({@code mqtt_topic IS NULL} 또는 {@code serial_number} LIKE {@code 'SIM-%'}) 폴링</li>
 *   <li>가장 최근 {@code recipe_log.title='RUNNING'} 이 일정 시간({@code SIMULATED_RUN_DURATION}) 이상 경과한 실행은 자동으로 {@code SUCCESS} 처리</li>
 *   <li>robot_status → IDLE 전이, recipe_log SUCCESS INSERT, WS-001/WS-002 broadcast</li>
 * </ul>
 *
 * <p>실제 MQTT 어댑터 도입 시 본 워커는 비활성화하고, 어댑터가 evt/status 토픽을 수신해 동일 흐름을 트리거한다.
 *
 * <p>다른 inline SIMULATED 경로는 이미 도메인 서비스에 통합되어 있다 (RobotCommandService / RobotStopService /
 * RobotMaintenanceService / FreeDriveService / GripperAttachmentService / JobExecutionService — 모두 UPDATE
 * robot_status + WsBroadcaster 호출 패턴).
 */
@Component
@RequiredArgsConstructor
@Slf4j
public class SimulatorTickWorker {

    /** 시뮬레이션 RUNNING → SUCCESS 전이까지 대기 시간 (1차 MVP 데모용 5초 고정). */
    private static final Duration SIMULATED_RUN_DURATION = Duration.ofSeconds(5);

    private final RecipeLogRepository recipeLogRepository;
    private final RobotRecipeRepository robotRecipeRepository;
    private final WsBroadcaster wsBroadcaster;

    @PersistenceContext
    private EntityManager entityManager;

    /** 2초 주기 폴링 (application.yml 의 robot.simulator.tick-poll-seconds 로 override 가능). */
    @Transactional
    @Scheduled(fixedDelayString = "${robot.simulator.tick-poll-seconds:2}000")
    public void sweep() {
        List<Long> targets = findCompletableExecutions();
        if (targets.isEmpty()) return;
        log.debug("Simulator tick — {} executions to complete", targets.size());
        for (Long robotRecipeId : targets) {
            try {
                completeExecution(robotRecipeId);
            } catch (Exception e) {
                log.warn("Simulator complete failed exec={}: {}", robotRecipeId, e.getMessage());
            }
        }
    }

    @Transactional(readOnly = true, propagation = Propagation.REQUIRES_NEW)
    public List<Long> findCompletableExecutions() {
        OffsetDateTime threshold = OffsetDateTime.now().minus(SIMULATED_RUN_DURATION);
        // 1) RUNNING 상태인 시뮬레이션 로봇 추출
        // 2) 그 로봇의 가장 최근 robot_recipe 가 SIMULATED_RUN_DURATION 이상 RUNNING 인 경우 후보
        @SuppressWarnings("unchecked")
        List<Number> rows = entityManager.createNativeQuery(
                "SELECT rr.robot_recipe_id "
                        + "FROM robot_recipe rr "
                        + "JOIN robot r ON rr.robot_id = r.robot_id "
                        + "JOIN robot_status rs ON rr.robot_id = rs.robot_id "
                        + "WHERE rs.operation_status = 'RUNNING' "
                        + "  AND (r.mqtt_topic IS NULL OR r.serial_number LIKE 'SIM-%') "
                        + "  AND rr.created_at < :threshold "
                        + "  AND rr.robot_recipe_id = ( "
                        + "        SELECT max(rr2.robot_recipe_id) FROM robot_recipe rr2 WHERE rr2.robot_id = rr.robot_id "
                        + "  ) "
                        + "  AND NOT EXISTS ( "
                        + "        SELECT 1 FROM recipe_log rl WHERE rl.robot_recipe_id = rr.robot_recipe_id "
                        + "          AND rl.title IN ('SUCCESS','FAILED','STOPPED') "
                        + "  )")
                .setParameter("threshold", threshold)
                .getResultList();
        return rows.stream().map(Number::longValue).toList();
    }

    @Transactional(propagation = Propagation.REQUIRES_NEW)
    public void completeExecution(long robotRecipeId) {
        var rr = robotRecipeRepository.findById(robotRecipeId).orElse(null);
        if (rr == null) return;

        // robot_status → IDLE 전이
        entityManager.createNativeQuery(
                "UPDATE robot_status SET operation_status = 'IDLE', updated_at = now() "
                        + "WHERE robot_id = :robotId AND operation_status = 'RUNNING'")
                .setParameter("robotId", rr.getRobotId())
                .executeUpdate();

        // recipe_log SUCCESS INSERT
        recipeLogRepository.save(RecipeLog.create(
                IdGenerator.nextId(),
                robotRecipeId,
                /* userId */ rr.getUserId(),
                "SUCCESS",
                "{\"reason\":\"SIMULATED_AUTO_COMPLETE\"}",
                "INFO",
                "SUCCESS"));

        wsBroadcaster.broadcastRobotStatus(rr.getRobotId());
        wsBroadcaster.broadcastExecutionProgress(robotRecipeId, "SUCCESS",
                "Simulated execution completed", null, null);

        log.info("Simulator auto-completed execution {} on robot {}", robotRecipeId, rr.getRobotId());
    }
}
