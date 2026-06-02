package com.omnikit.robot;

import static org.assertj.core.api.Assertions.assertThat;

import com.omnikit.support.AbstractIntegrationTest;
import com.omnikit.support.HttpHelper;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.core.ParameterizedTypeReference;
import org.springframework.http.HttpMethod;
import org.springframework.http.ResponseEntity;

/** ROBOT-010 / ROBOT-011 / ROBOT-014 admin 마스터 CRUD 검증. */
class AdminRobotControllerIT extends AbstractIntegrationTest {

    private String adminToken;
    private String managerToken;

    @BeforeEach
    void setup() {
        fixtures.seedBasic();
        adminToken = tokens.bearer(tokens.admin(
                fixtures.getAdminUserId(), fixtures.getSiteId(), fixtures.getSiteCode()));
        managerToken = tokens.bearer(tokens.manager(
                fixtures.getManagerUserId(), fixtures.getSiteId(), fixtures.getSiteCode(),
                List.of(fixtures.getGroupId())));
    }

    @Test
    void rOBOT_010_register_real_robot_creates_row_and_status() {
        Map<String, Object> body = Map.of(
                "groupId", fixtures.getGroupId(),
                "robotModelId", fixtures.getRobotModelId(),
                "serialNumber", "UR-NEW-001",
                "name", "신규 로봇");
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/admin/robots", HttpMethod.POST,
                HttpHelper.post(adminToken, body),
                new ParameterizedTypeReference<>() {});
        assertThat(res.getStatusCode().is2xxSuccessful()).isTrue();
        @SuppressWarnings("unchecked")
        Map<String, Object> data = (Map<String, Object>) res.getBody().get("data");
        assertThat(data.get("robotId")).isInstanceOf(String.class);
        Long newRobotId = Long.parseLong(String.valueOf(data.get("robotId")));
        assertThat(data.get("connectionStatus")).isEqualTo("DISCONNECTED");
        assertThat(data.get("operationStatus")).isEqualTo("IDLE");

        Integer statusRows = jdbcTemplate.queryForObject(
                "SELECT count(*) FROM robot_status WHERE robot_id = ?", Integer.class, newRobotId);
        assertThat(statusRows).isEqualTo(1);
    }

    @Test
    void rOBOT_010_manager_forbidden() {
        Map<String, Object> body = Map.of(
                "groupId", fixtures.getGroupId(),
                "robotModelId", fixtures.getRobotModelId(),
                "serialNumber", "UR-NEW-002",
                "name", "거부 로봇");
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/admin/robots", HttpMethod.POST,
                HttpHelper.post(managerToken, body),
                new ParameterizedTypeReference<>() {});
        assertThat(res.getStatusCode().value()).isEqualTo(403);
        @SuppressWarnings("unchecked")
        Map<String, Object> error = (Map<String, Object>) res.getBody().get("error");
        assertThat(error.get("code")).isEqualTo("AUTH_009");
    }

    @Test
    void rOBOT_010_duplicate_serial_returns_ROBOT_005() {
        Map<String, Object> body = Map.of(
                "groupId", fixtures.getGroupId(),
                "robotModelId", fixtures.getRobotModelId(),
                "serialNumber", "UR-001", // seedBasic 의 시리얼과 동일
                "name", "중복 시리얼");
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/admin/robots", HttpMethod.POST,
                HttpHelper.post(adminToken, body),
                new ParameterizedTypeReference<>() {});
        assertThat(res.getStatusCode().value()).isEqualTo(409);
        @SuppressWarnings("unchecked")
        Map<String, Object> error = (Map<String, Object>) res.getBody().get("error");
        assertThat(error.get("code")).isEqualTo("ROBOT_005");
    }

    @Test
    void rOBOT_014_simulated_register_initial_connected() {
        Map<String, Object> body = Map.of(
                "groupId", fixtures.getGroupId(),
                "robotModelId", fixtures.getRobotModelId(),
                "serialNumber", "SIM-UR-001",
                "name", "시뮬레이션 로봇");
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/admin/robots/simulated", HttpMethod.POST,
                HttpHelper.post(adminToken, body),
                new ParameterizedTypeReference<>() {});
        assertThat(res.getStatusCode().is2xxSuccessful()).isTrue();
        @SuppressWarnings("unchecked")
        Map<String, Object> data = (Map<String, Object>) res.getBody().get("data");
        assertThat(data.get("isSimulated")).isEqualTo(true);
        assertThat(data.get("connectionStatus")).isEqualTo("CONNECTED");
    }

    @Test
    void rOBOT_014_simulated_requires_SIM_prefix() {
        Map<String, Object> body = Map.of(
                "groupId", fixtures.getGroupId(),
                "robotModelId", fixtures.getRobotModelId(),
                "serialNumber", "UR-NOT-SIM-001",
                "name", "잘못된 SIM");
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/admin/robots/simulated", HttpMethod.POST,
                HttpHelper.post(adminToken, body),
                new ParameterizedTypeReference<>() {});
        assertThat(res.getStatusCode().value()).isEqualTo(400);
    }
}
