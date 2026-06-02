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

/** ROBOT-020 / ROBOT-021 FAULT 마킹·해제. */
class RobotFaultIT extends AbstractIntegrationTest {

    private String adminToken;

    @BeforeEach
    void setup() {
        fixtures.seedBasic();
        adminToken = tokens.bearer(tokens.admin(
                fixtures.getAdminUserId(), fixtures.getSiteId(), fixtures.getSiteCode()));
    }

    @Test
    void mark_from_idle_succeeds() {
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/robots/" + fixtures.getRobotId() + "/fault/mark",
                HttpMethod.POST,
                HttpHelper.postIdem(adminToken,
                        Map.of("confirmText", "MARK_FAULT", "reason", "엔코더 이상"),
                        UUID.randomUUID().toString()),
                new ParameterizedTypeReference<>() {});
        assertThat(res.getStatusCode().is2xxSuccessful()).isTrue();
        @SuppressWarnings("unchecked")
        Map<String, Object> data = (Map<String, Object>) res.getBody().get("data");
        assertThat(data.get("operationStatus")).isEqualTo("FAULT");
    }

    @Test
    void mark_from_running_returns_ROBOT_002() {
        fixtures.setRobotOperationStatus(fixtures.getRobotId(), "RUNNING");

        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/robots/" + fixtures.getRobotId() + "/fault/mark",
                HttpMethod.POST,
                HttpHelper.postIdem(adminToken,
                        Map.of("confirmText", "MARK_FAULT", "reason", "x"),
                        UUID.randomUUID().toString()),
                new ParameterizedTypeReference<>() {});
        assertThat(res.getStatusCode().value()).isEqualTo(409);
        @SuppressWarnings("unchecked")
        Map<String, Object> error = (Map<String, Object>) res.getBody().get("error");
        assertThat(error.get("code")).isEqualTo("ROBOT_002");
    }

    @Test
    void clear_from_non_fault_returns_ROBOT_015() {
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/robots/" + fixtures.getRobotId() + "/fault/clear",
                HttpMethod.POST,
                HttpHelper.postIdem(adminToken,
                        Map.of("confirmText", "CLEAR_FAULT"),
                        UUID.randomUUID().toString()),
                new ParameterizedTypeReference<>() {});
        assertThat(res.getStatusCode().value()).isEqualTo(409);
        @SuppressWarnings("unchecked")
        Map<String, Object> error = (Map<String, Object>) res.getBody().get("error");
        assertThat(error.get("code")).isEqualTo("ROBOT_015");
    }

    @Test
    void mark_then_clear_returns_to_IDLE() {
        restTemplate.exchange(
                baseUrl() + "/robots/" + fixtures.getRobotId() + "/fault/mark",
                HttpMethod.POST,
                HttpHelper.postIdem(adminToken,
                        Map.of("confirmText", "MARK_FAULT", "reason", "엔코더 이상"),
                        UUID.randomUUID().toString()),
                new ParameterizedTypeReference<Map<String, Object>>() {});
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/robots/" + fixtures.getRobotId() + "/fault/clear",
                HttpMethod.POST,
                HttpHelper.postIdem(adminToken,
                        Map.of("confirmText", "CLEAR_FAULT"),
                        UUID.randomUUID().toString()),
                new ParameterizedTypeReference<>() {});
        assertThat(res.getStatusCode().is2xxSuccessful()).isTrue();
        @SuppressWarnings("unchecked")
        Map<String, Object> data = (Map<String, Object>) res.getBody().get("data");
        assertThat(data.get("operationStatus")).isEqualTo("IDLE");
    }
}
