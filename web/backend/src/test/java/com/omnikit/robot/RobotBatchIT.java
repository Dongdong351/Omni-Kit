package com.omnikit.robot;

import static org.assertj.core.api.Assertions.assertThat;

import com.omnikit.support.AbstractIntegrationTest;
import com.omnikit.support.HttpHelper;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.core.ParameterizedTypeReference;
import org.springframework.http.HttpMethod;
import org.springframework.http.ResponseEntity;

/**
 * ROBOT-012 배치 명령 / ROBOT-013 배치 정지 통합 테스트.
 */
class RobotBatchIT extends AbstractIntegrationTest {

    private String adminToken;
    private long robot2Id;

    @BeforeEach
    void setup() {
        fixtures.seedBasic();
        adminToken = tokens.bearer(tokens.admin(
                fixtures.getAdminUserId(), fixtures.getSiteId(), fixtures.getSiteCode()));
        robot2Id = fixtures.seedRobot("로봇 2호기", "UR-002", fixtures.getGroupId());
    }

    // ── ROBOT-012 배치 명령 ───────────────────────────────────────────────────

    @Test
    void rOBOT_012_batch_command_sends_to_all_listed_robots() {
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/robots/batch/commands",
                HttpMethod.POST,
                HttpHelper.postIdem(adminToken,
                        Map.of("robotIds", List.of(fixtures.getRobotId(), robot2Id),
                                "commandType", "START"),
                        UUID.randomUUID().toString()),
                new ParameterizedTypeReference<>() {});

        assertThat(res.getStatusCode().is2xxSuccessful()).isTrue();

        String status1 = jdbcTemplate.queryForObject(
                "SELECT operation_status FROM robot_status WHERE robot_id = ?",
                String.class, fixtures.getRobotId());
        String status2 = jdbcTemplate.queryForObject(
                "SELECT operation_status FROM robot_status WHERE robot_id = ?",
                String.class, robot2Id);
        assertThat(status1).isEqualTo("RUNNING");
        assertThat(status2).isEqualTo("RUNNING");
    }

    @Test
    void rOBOT_012_batch_command_idempotency_replay_is_idempotent() {
        String key = UUID.randomUUID().toString();

        restTemplate.exchange(
                baseUrl() + "/robots/batch/commands",
                HttpMethod.POST,
                HttpHelper.postIdem(adminToken,
                        Map.of("robotIds", List.of(fixtures.getRobotId()), "commandType", "START"),
                        key),
                new ParameterizedTypeReference<Map<String, Object>>() {});

        restTemplate.exchange(
                baseUrl() + "/robots/batch/commands",
                HttpMethod.POST,
                HttpHelper.postIdem(adminToken,
                        Map.of("robotIds", List.of(fixtures.getRobotId()), "commandType", "START"),
                        key),
                new ParameterizedTypeReference<Map<String, Object>>() {});

        Integer logCount = jdbcTemplate.queryForObject(
                "SELECT count(*) FROM user_log WHERE log_type = 'ROBOT' AND title = 'COMMAND_START'",
                Integer.class);
        assertThat(logCount).isEqualTo(1);
    }

    // ── ROBOT-013 배치 정지 ───────────────────────────────────────────────────

    @Test
    void rOBOT_013_batch_stop_sets_all_robots_to_STOPPED() {
        // 두 로봇 모두 RUNNING 으로 세팅
        fixtures.setRobotOperationStatus(fixtures.getRobotId(), "RUNNING");
        fixtures.setRobotOperationStatus(robot2Id, "RUNNING");

        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/robots/batch/stop",
                HttpMethod.POST,
                HttpHelper.postIdem(adminToken,
                        Map.of("robotIds", List.of(fixtures.getRobotId(), robot2Id),
                                "confirmText", "STOP_SELECTED_ROBOTS"),
                        UUID.randomUUID().toString()),
                new ParameterizedTypeReference<>() {});

        assertThat(res.getStatusCode().is2xxSuccessful()).isTrue();

        String status1 = jdbcTemplate.queryForObject(
                "SELECT operation_status FROM robot_status WHERE robot_id = ?",
                String.class, fixtures.getRobotId());
        String status2 = jdbcTemplate.queryForObject(
                "SELECT operation_status FROM robot_status WHERE robot_id = ?",
                String.class, robot2Id);
        assertThat(status1).isEqualTo("STOPPED");
        assertThat(status2).isEqualTo("STOPPED");
    }

    @Test
    void rOBOT_013_batch_stop_without_confirmText_returns_4xx() {
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/robots/batch/stop",
                HttpMethod.POST,
                HttpHelper.postIdem(adminToken,
                        Map.of("robotIds", List.of(fixtures.getRobotId())),
                        UUID.randomUUID().toString()),
                new ParameterizedTypeReference<>() {});

        assertThat(res.getStatusCode().is4xxClientError()).isTrue();
    }
}
