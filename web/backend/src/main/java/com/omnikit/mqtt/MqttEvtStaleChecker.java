package com.omnikit.mqtt;

import com.omnikit.alert.entity.Alert;
import com.omnikit.alert.entity.AlertReceiver;
import com.omnikit.alert.repository.AlertReceiverRepository;
import com.omnikit.alert.repository.AlertRepository;
import com.omnikit.common.id.IdGenerator;
import com.omnikit.recipe.entity.RecipeLog;
import com.omnikit.recipe.repository.RecipeLogRepository;
import com.omnikit.recipe.repository.RobotRecipeRepository;
import com.omnikit.websocket.WsBroadcaster;
import com.omnikit.websocket.dto.AlertEvent;
import jakarta.persistence.EntityManager;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;
import org.springframework.transaction.annotation.Transactional;

import java.time.OffsetDateTime;
import java.time.ZoneOffset;
import java.util.List;
import java.util.Set;
import java.util.UUID;

/**
 * cmd/run_program 발행 후 30초 내 JOB_STARTED evt 미수신 감지.
 *
 * <p>SIMULATED 로봇(SIM- prefix)은 MQTT를 사용하지 않으므로 제외.
 * 10초마다 폴링 → STALE 감지 시 recipe_log INSERT + robot_status ERROR + alert + WS broadcast.
 */
@Component
@RequiredArgsConstructor
@Slf4j
public class MqttEvtStaleChecker {

    private static final int STALE_SECONDS = 30;

    private final RecipeLogRepository recipeLogRepository;
    private final RobotRecipeRepository robotRecipeRepository;
    private final AlertRepository alertRepository;
    private final AlertReceiverRepository alertReceiverRepository;
    private final WsBroadcaster wsBroadcaster;
    private final EntityManager entityManager;

    /**
     * MQTT 실제 로봇의 RUNNING 실행 중 30초 내 응답 없는 건을 STALE로 처리.
     * fixedDelay = 10초 → 최대 감지 지연 40초.
     */
    @Scheduled(fixedDelay = 10_000)
    @Transactional
    public void checkStaleExecutions() {
        OffsetDateTime threshold = OffsetDateTime.now(ZoneOffset.UTC).minusSeconds(STALE_SECONDS);

        @SuppressWarnings("unchecked")
        List<Object[]> rows = entityManager.createNativeQuery("""
                SELECT rr.robot_recipe_id, rr.robot_id, rr.user_id
                FROM robot_recipe rr
                JOIN robot r ON r.robot_id = rr.robot_id
                WHERE r.serial_number NOT LIKE 'SIM-%'
                  AND r.mqtt_topic IS NOT NULL
                  AND r.deleted_at IS NULL
                  AND EXISTS (
                    SELECT 1 FROM recipe_log rl
                    WHERE rl.robot_recipe_id = rr.robot_recipe_id
                      AND rl.title = 'RUNNING'
                      AND rl.created_at < :threshold
                  )
                  AND NOT EXISTS (
                    SELECT 1 FROM recipe_log rl2
                    WHERE rl2.robot_recipe_id = rr.robot_recipe_id
                      AND rl2.title IN ('STARTED','SUCCESS','FAILED','STOPPED','STALE')
                  )
                """).setParameter("threshold", threshold).getResultList();

        for (Object[] row : rows) {
            long robotRecipeId = ((Number) row[0]).longValue();
            long robotId = ((Number) row[1]).longValue();
            UUID userId = (UUID) row[2];
            try {
                processStale(robotRecipeId, robotId, userId);
            } catch (Exception e) {
                log.error("STALE processing failed — executionId={}: {}", robotRecipeId, e.getMessage());
            }
        }
    }

    private void processStale(long robotRecipeId, long robotId, UUID userId) {
        log.warn("STALE — executionId={} robotId={}", robotRecipeId, robotId);

        // 1. STALE 로그 INSERT
        recipeLogRepository.save(RecipeLog.create(
                IdGenerator.nextId(), robotRecipeId, userId,
                "STALE",
                "{\"reason\":\"JOB_STARTED not received within 30s\"}",
                "WARN", "FAILED"));

        // 2. robot_status ERROR 전환
        entityManager.createNativeQuery(
                "UPDATE robot_status SET operation_status = 'ERROR', updated_at = :now WHERE robot_id = :robotId")
                .setParameter("now", OffsetDateTime.now(ZoneOffset.UTC))
                .setParameter("robotId", robotId)
                .executeUpdate();

        // 3. alert INSERT (logId/logType nullable — 현재 생성자 미지원)
        long alertId = IdGenerator.nextId();
        alertRepository.save(new Alert(
                alertId, "SYSTEM", "EXECUTION_STALE", "WARN",
                "JOB 실행 응답 없음",
                "MQTT 로봇으로부터 30초 내 응답이 없습니다. executionId=" + robotRecipeId));

        // 4. alert_receiver INSERT — 실행 요청자에게 전달
        alertReceiverRepository.save(new AlertReceiver(IdGenerator.nextId(), alertId, userId));

        // 5. WS broadcast
        OffsetDateTime now = OffsetDateTime.now(ZoneOffset.UTC);
        wsBroadcaster.broadcastRobotStatus(robotId);
        wsBroadcaster.broadcastExecutionProgress(robotRecipeId, "STALE",
                "No response from robot within 30s", null, null);
        wsBroadcaster.broadcastAlert(
                Set.of(userId),
                new AlertEvent(
                        alertId, "SYSTEM", "System",
                        "EXECUTION_STALE", "WARN",
                        "JOB 실행 응답 없음",
                        "MQTT 로봇으로부터 30초 내 응답이 없습니다.",
                        robotRecipeId, "RECIPE_LOG",
                        null, robotId, robotRecipeId, null, null, null,
                        now));
    }
}
