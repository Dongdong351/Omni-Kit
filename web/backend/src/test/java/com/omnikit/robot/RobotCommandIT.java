package com.omnikit.robot;

import static org.assertj.core.api.Assertions.assertThat;

import com.omnikit.support.AbstractIntegrationTest;
import com.omnikit.support.HttpHelper;
import java.time.OffsetDateTime;
import java.util.Map;
import java.util.UUID;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.core.ParameterizedTypeReference;
import org.springframework.http.HttpMethod;
import org.springframework.http.ResponseEntity;

/**
 * ROBOT-004/006 + Idempotency replay + Free Drive gate 검증.
 * (ROBOT-005 그리퍼 명령은 부착 의존이라 GripperAttachmentIT 에서 다룸)
 */
class RobotCommandIT extends AbstractIntegrationTest {

    private String adminToken;

    @BeforeEach
    void setup() {
        fixtures.seedBasic();
        adminToken = tokens.bearer(tokens.admin(
                fixtures.getAdminUserId(), fixtures.getSiteId(), fixtures.getSiteCode()));
    }

    @Test
    void rOBOT_004_command_updates_operation_status() {
        String key = UUID.randomUUID().toString();
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/robots/" + fixtures.getRobotId() + "/commands",
                HttpMethod.POST,
                HttpHelper.postIdem(adminToken, Map.of("commandType", "START"), key),
                new ParameterizedTypeReference<>() {});
        assertThat(res.getStatusCode().is2xxSuccessful()).isTrue();
        @SuppressWarnings("unchecked")
        Map<String, Object> data = (Map<String, Object>) res.getBody().get("data");
        assertThat(data.get("operationStatus")).isEqualTo("RUNNING");

        String dbStatus = jdbcTemplate.queryForObject(
                "SELECT operation_status FROM robot_status WHERE robot_id = ?",
                String.class, fixtures.getRobotId());
        assertThat(dbStatus).isEqualTo("RUNNING");
    }

    @Test
    void rOBOT_004_idempotency_replay_returns_same_response_once() {
        String key = UUID.randomUUID().toString();
        ResponseEntity<Map<String, Object>> first = restTemplate.exchange(
                baseUrl() + "/robots/" + fixtures.getRobotId() + "/commands",
                HttpMethod.POST,
                HttpHelper.postIdem(adminToken, Map.of("commandType", "MOVE_HOME"), key),
                new ParameterizedTypeReference<>() {});
        assertThat(first.getStatusCode().is2xxSuccessful()).isTrue();

        // 같은 key 재시도
        ResponseEntity<Map<String, Object>> second = restTemplate.exchange(
                baseUrl() + "/robots/" + fixtures.getRobotId() + "/commands",
                HttpMethod.POST,
                HttpHelper.postIdem(adminToken, Map.of("commandType", "MOVE_HOME"), key),
                new ParameterizedTypeReference<>() {});
        assertThat(second.getStatusCode().is2xxSuccessful()).isTrue();

        // 사이드 이펙트는 1회만 — user_log COMMAND_MOVE_HOME 행 1개
        Integer logCount = jdbcTemplate.queryForObject(
                "SELECT count(*) FROM user_log WHERE log_type = 'ROBOT' AND title = 'COMMAND_MOVE_HOME'",
                Integer.class);
        assertThat(logCount).isEqualTo(1);
    }

    @Test
    void rOBOT_004_missing_idempotency_returns_SEC_002() {
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/robots/" + fixtures.getRobotId() + "/commands",
                HttpMethod.POST,
                HttpHelper.post(adminToken, Map.of("commandType", "START")),
                new ParameterizedTypeReference<>() {});
        assertThat(res.getStatusCode().value()).isEqualTo(400);
        @SuppressWarnings("unchecked")
        Map<String, Object> error = (Map<String, Object>) res.getBody().get("error");
        assertThat(error.get("code")).isEqualTo("SEC_002");
    }

    @Test
    void rOBOT_004_free_drive_active_blocks_with_ROBOT_010() {
        // free drive active 강제 세팅
        jdbcTemplate.update(
                "UPDATE robot_status SET free_drive_active = true, free_drive_started_at = ?, "
                        + "free_drive_started_by = ?, free_drive_expires_at = ? WHERE robot_id = ?",
                OffsetDateTime.now(),
                fixtures.getAdminUserId(),
                OffsetDateTime.now().plusMinutes(5),
                fixtures.getRobotId());

        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/robots/" + fixtures.getRobotId() + "/commands",
                HttpMethod.POST,
                HttpHelper.postIdem(adminToken, Map.of("commandType", "START"), UUID.randomUUID().toString()),
                new ParameterizedTypeReference<>() {});
        assertThat(res.getStatusCode().value()).isEqualTo(409);
        @SuppressWarnings("unchecked")
        Map<String, Object> error = (Map<String, Object>) res.getBody().get("error");
        assertThat(error.get("code")).isEqualTo("ROBOT_010");
    }

    @Test
    void rOBOT_006_stop_bypasses_lock_and_clears_free_drive() {
        // Free Drive 활성 + RUNNING 상태
        jdbcTemplate.update(
                "UPDATE robot_status SET operation_status = 'RUNNING', free_drive_active = true, "
                        + "free_drive_started_at = ?, free_drive_started_by = ?, free_drive_expires_at = ? "
                        + "WHERE robot_id = ?",
                OffsetDateTime.now(),
                fixtures.getAdminUserId(),
                OffsetDateTime.now().plusMinutes(5),
                fixtures.getRobotId());

        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/robots/" + fixtures.getRobotId() + "/stop",
                HttpMethod.POST,
                HttpHelper.postIdem(adminToken,
                        Map.of("confirmText", "STOP_ROBOT", "reason", "test"),
                        UUID.randomUUID().toString()),
                new ParameterizedTypeReference<>() {});
        assertThat(res.getStatusCode().is2xxSuccessful()).isTrue();

        Map<String, Object> row = jdbcTemplate.queryForMap(
                "SELECT operation_status, free_drive_active FROM robot_status WHERE robot_id = ?",
                fixtures.getRobotId());
        assertThat(row.get("operation_status")).isEqualTo("STOPPED");
        assertThat(row.get("free_drive_active")).isEqualTo(false);
    }

    @Test
    void jOG_TCP_simulated_accepted_not_400_or_ROBOT_002() {
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/robots/" + fixtures.getRobotId() + "/commands",
                HttpMethod.POST,
                HttpHelper.postIdem(adminToken, Map.of("commandType", "JOG_TCP",
                        "parameters", Map.of("posX", 100, "posY", 0, "posZ", 200,
                                "rotX", 180, "rotY", 0, "rotZ", -90)),
                        UUID.randomUUID().toString()),
                new ParameterizedTypeReference<>() {});
        assertThat(res.getStatusCode().is2xxSuccessful()).isTrue();
        @SuppressWarnings("unchecked")
        Map<String, Object> data = (Map<String, Object>) res.getBody().get("data");
        assertThat(data.get("operationStatus")).isEqualTo("RUNNING"); // simulatedTarget
    }

    @Test
    void jOG_JOINT_simulated_accepted() {
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/robots/" + fixtures.getRobotId() + "/commands",
                HttpMethod.POST,
                HttpHelper.postIdem(adminToken, Map.of("commandType", "JOG_JOINT",
                        "parameters", Map.of("jointAngles",
                                java.util.List.of(0, -90, 90, -90, -90, 0))),
                        UUID.randomUUID().toString()),
                new ParameterizedTypeReference<>() {});
        assertThat(res.getStatusCode().is2xxSuccessful()).isTrue();
    }

    @Test
    void jOG_TCP_real_robot_uses_lightweight_path_no_audit_no_status_write() {
        // 시드 로봇을 non-SIM + mqtt_topic 으로 전환 → dispatchMqtt 경로
        jdbcTemplate.update(
                "UPDATE robot SET serial_number = 'IT-REAL-1', mqtt_topic = 'omnikit/itrobot' WHERE robot_id = ?",
                fixtures.getRobotId());
        jdbcTemplate.update(
                "UPDATE robot_status SET operation_status = 'IDLE' WHERE robot_id = ?",
                fixtures.getRobotId());

        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/robots/" + fixtures.getRobotId() + "/commands",
                HttpMethod.POST,
                HttpHelper.postIdem(adminToken, Map.of("commandType", "JOG_TCP",
                        "parameters", Map.of("posX", 50, "posY", 10, "posZ", 300,
                                "rotX", 180, "rotY", 0, "rotZ", -90)),
                        UUID.randomUUID().toString()),
                new ParameterizedTypeReference<>() {});
        assertThat(res.getStatusCode().is2xxSuccessful()).isTrue();
        @SuppressWarnings("unchecked")
        Map<String, Object> data = (Map<String, Object>) res.getBody().get("data");
        @SuppressWarnings("unchecked")
        Map<String, Object> dispatch = (Map<String, Object>) data.get("robotDispatch");
        @SuppressWarnings("unchecked")
        Map<String, Object> dispatchPayload = (Map<String, Object>) dispatch.get("payload");
        assertThat(dispatch.get("topic")).isEqualTo("omnikit/itrobot/cmd/move_tcp");
        assertThat(dispatchPayload.get("motionType")).isEqualTo("MOVE_J");
        assertThat(((Number) dispatchPayload.get("posX")).doubleValue()).isEqualTo(50.0);
        assertThat(((Number) dispatchPayload.get("posY")).doubleValue()).isEqualTo(10.0);
        assertThat(((Number) dispatchPayload.get("posZ")).doubleValue()).isEqualTo(300.0);

        // 경량 경로: audit(user_log) 미기록 + operation_status 미변경 (evt/status 가 권위)
        Integer auditCount = jdbcTemplate.queryForObject(
                "SELECT count(*) FROM user_log WHERE log_type = 'ROBOT' AND title = 'COMMAND_JOG_TCP'",
                Integer.class);
        assertThat(auditCount).isEqualTo(0);

        String dbStatus = jdbcTemplate.queryForObject(
                "SELECT operation_status FROM robot_status WHERE robot_id = ?",
                String.class, fixtures.getRobotId());
        assertThat(dbStatus).isEqualTo("IDLE");
    }
}
