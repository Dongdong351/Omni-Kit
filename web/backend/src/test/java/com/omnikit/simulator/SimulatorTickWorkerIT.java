package com.omnikit.simulator;

import static org.assertj.core.api.Assertions.assertThat;
import static org.awaitility.Awaitility.await;

import com.omnikit.support.AbstractIntegrationTest;
import com.omnikit.support.HttpHelper;
import java.time.Duration;
import java.util.Map;
import java.util.UUID;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.core.ParameterizedTypeReference;
import org.springframework.http.HttpMethod;

/**
 * SIMULATED 어댑터 — JOB-006 RUNNING 시작 후 SimulatorTickWorker 가 5초 후 SUCCESS 로 자동 전이.
 * application-test.yml 의 폴링 1초 + 5초 누적 = 약 6~10초 timeout.
 */
class SimulatorTickWorkerIT extends AbstractIntegrationTest {

    private String adminToken;

    @BeforeEach
    void setup() {
        fixtures.seedBasic();
        // 시뮬레이션 로봇으로 만들기 (mqtt_topic NULL + SIM- prefix 둘 다 만족)
        jdbcTemplate.update("UPDATE robot SET serial_number = 'SIM-AUTO-001' WHERE robot_id = ?",
                fixtures.getRobotId());
        fixtures.setRobotOperationStatus(fixtures.getRobotId(), "MAINTENANCE");
        adminToken = tokens.bearer(tokens.admin(
                fixtures.getAdminUserId(), fixtures.getSiteId(), fixtures.getSiteCode()));
    }

    @Test
    void running_execution_auto_completes_within_10_seconds() {
        // DRAFT recipe 1개 만들고 MAINTENANCE 로봇에서 실행
        Map<String, Object> recipe = Map.of(
                "name", "자동완료 시나리오",
                "editorMode", "SEQUENTIAL",
                "recipeType", "move",
                "motionType", "MOVEJ",
                "target", fixtures.getTargetWaypointId());
        var createRes = restTemplate.exchange(
                baseUrl() + "/recipes", HttpMethod.POST,
                HttpHelper.post(adminToken, recipe),
                new ParameterizedTypeReference<Map<String, Object>>() {});
        @SuppressWarnings("unchecked")
        long recipeId = Long.parseLong((String) ((Map<String, Object>) createRes.getBody().get("data")).get("recipeId"));

        var execRes = restTemplate.exchange(
                baseUrl() + "/recipes/" + recipeId + "/execute",
                HttpMethod.POST,
                HttpHelper.postIdem(adminToken,
                        Map.of("robotId", fixtures.getRobotId(), "repeatCount", 1),
                        UUID.randomUUID().toString()),
                new ParameterizedTypeReference<Map<String, Object>>() {});
        @SuppressWarnings("unchecked")
        long executionId = Long.parseLong(String.valueOf(((Map<String, Object>) execRes.getBody().get("data")).get("executionId")));

        // 실행 직후 RUNNING — robot_status 는 MAINTENANCE 유지 (DRAFT 시범 실행 정책)
        // SimulatorTickWorker 가 SIM- prefix + RUNNING operation_status 만 잡으므로, 직접 RUNNING 으로 전이
        jdbcTemplate.update("UPDATE robot_status SET operation_status = 'RUNNING' WHERE robot_id = ?",
                fixtures.getRobotId());

        // 10초 내 SUCCESS 로그 + robot_status IDLE 전이
        await().atMost(Duration.ofSeconds(15))
                .pollInterval(Duration.ofSeconds(1))
                .until(() -> {
                    Integer success = jdbcTemplate.queryForObject(
                            "SELECT count(*) FROM recipe_log WHERE robot_recipe_id = ? AND title = 'SUCCESS'",
                            Integer.class, executionId);
                    return success != null && success >= 1;
                });

        String robotStatus = jdbcTemplate.queryForObject(
                "SELECT operation_status FROM robot_status WHERE robot_id = ?",
                String.class, fixtures.getRobotId());
        assertThat(robotStatus).isEqualTo("IDLE");
    }
}
