package com.omnikit.robot;

import static org.assertj.core.api.Assertions.assertThat;

import com.omnikit.support.AbstractIntegrationTest;
import com.omnikit.support.HttpHelper;
import java.util.Map;
import java.util.UUID;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.core.ParameterizedTypeReference;
import org.springframework.http.HttpMethod;
import org.springframework.http.ResponseEntity;

/** ROBOT-018 / ROBOT-019 MAINTENANCE 진입·종료. */
class RobotMaintenanceIT extends AbstractIntegrationTest {

    private String adminToken;

    @BeforeEach
    void setup() {
        fixtures.seedBasic();
        adminToken = tokens.bearer(tokens.admin(
                fixtures.getAdminUserId(), fixtures.getSiteId(), fixtures.getSiteCode()));
    }

    @Test
    void enter_from_idle_succeeds() {
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/robots/" + fixtures.getRobotId() + "/maintenance/enter",
                HttpMethod.POST,
                HttpHelper.postIdem(adminToken,
                        Map.of("confirmText", "ENTER_MAINTENANCE", "reason", "그리퍼 교체"),
                        UUID.randomUUID().toString()),
                new ParameterizedTypeReference<>() {});
        assertThat(res.getStatusCode().is2xxSuccessful()).isTrue();
        @SuppressWarnings("unchecked")
        Map<String, Object> data = (Map<String, Object>) res.getBody().get("data");
        assertThat(data.get("operationStatus")).isEqualTo("MAINTENANCE");
    }

    @Test
    void enter_from_running_returns_ROBOT_002() {
        fixtures.setRobotOperationStatus(fixtures.getRobotId(), "RUNNING");

        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/robots/" + fixtures.getRobotId() + "/maintenance/enter",
                HttpMethod.POST,
                HttpHelper.postIdem(adminToken,
                        Map.of("confirmText", "ENTER_MAINTENANCE", "reason", "x"),
                        UUID.randomUUID().toString()),
                new ParameterizedTypeReference<>() {});
        assertThat(res.getStatusCode().value()).isEqualTo(409);
        @SuppressWarnings("unchecked")
        Map<String, Object> error = (Map<String, Object>) res.getBody().get("error");
        assertThat(error.get("code")).isEqualTo("ROBOT_002");
    }

    @Test
    void exit_from_non_maintenance_returns_ROBOT_014() {
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/robots/" + fixtures.getRobotId() + "/maintenance/exit",
                HttpMethod.POST,
                HttpHelper.postIdem(adminToken,
                        Map.of("confirmText", "EXIT_MAINTENANCE"),
                        UUID.randomUUID().toString()),
                new ParameterizedTypeReference<>() {});
        assertThat(res.getStatusCode().value()).isEqualTo(409);
        @SuppressWarnings("unchecked")
        Map<String, Object> error = (Map<String, Object>) res.getBody().get("error");
        assertThat(error.get("code")).isEqualTo("ROBOT_014");
    }

    @Test
    void enter_then_exit_returns_to_IDLE() {
        // enter
        restTemplate.exchange(
                baseUrl() + "/robots/" + fixtures.getRobotId() + "/maintenance/enter",
                HttpMethod.POST,
                HttpHelper.postIdem(adminToken,
                        Map.of("confirmText", "ENTER_MAINTENANCE", "reason", "교체"),
                        UUID.randomUUID().toString()),
                new ParameterizedTypeReference<Map<String, Object>>() {});
        // exit
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/robots/" + fixtures.getRobotId() + "/maintenance/exit",
                HttpMethod.POST,
                HttpHelper.postIdem(adminToken,
                        Map.of("confirmText", "EXIT_MAINTENANCE"),
                        UUID.randomUUID().toString()),
                new ParameterizedTypeReference<>() {});
        assertThat(res.getStatusCode().is2xxSuccessful()).isTrue();
        @SuppressWarnings("unchecked")
        Map<String, Object> data = (Map<String, Object>) res.getBody().get("data");
        assertThat(data.get("operationStatus")).isEqualTo("IDLE");
    }
}
