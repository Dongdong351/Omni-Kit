package com.omnikit.robot;

import static org.assertj.core.api.Assertions.assertThat;

import com.omnikit.common.response.ApiResponse;
import com.omnikit.support.AbstractIntegrationTest;
import com.omnikit.support.HttpHelper;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.core.ParameterizedTypeReference;
import org.springframework.http.HttpMethod;
import org.springframework.http.ResponseEntity;

/**
 * ROBOT-001/002/003 + ROBOT-008/009 통합 검증.
 *
 * <p>HTTP 200/유효 JSON + DB 부수효과 + 권한 스코프(operator 거부, AUTH_009).
 */
class RobotControllerIT extends AbstractIntegrationTest {

    private String adminToken;
    private String operatorToken;
    private String outsiderToken;

    @BeforeEach
    void setup() {
        fixtures.seedBasic();
        adminToken = tokens.bearer(tokens.admin(
                fixtures.getAdminUserId(), fixtures.getSiteId(), fixtures.getSiteCode()));
        operatorToken = tokens.bearer(tokens.operator(
                fixtures.getOperatorUserId(), fixtures.getSiteId(), fixtures.getSiteCode(),
                List.of(fixtures.getGroupId())));
        outsiderToken = tokens.bearer(tokens.operator(
                fixtures.getOutsiderUserId(), fixtures.getSiteId(), fixtures.getSiteCode(), List.of()));
    }

    @Test
    void rOBOT_001_list_admin_returns_seeded_robot() {
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/robots",
                HttpMethod.GET,
                HttpHelper.get(adminToken),
                new ParameterizedTypeReference<>() {});

        assertThat(res.getStatusCode().is2xxSuccessful()).isTrue();
        @SuppressWarnings("unchecked")
        Map<String, Object> data = (Map<String, Object>) res.getBody().get("data");
        @SuppressWarnings("unchecked")
        List<Map<String, Object>> items = (List<Map<String, Object>>) data.get("items");
        assertThat(items).hasSize(1);
        assertThat(items.get(0).get("robotId")).isInstanceOf(String.class);
        assertThat(items.get(0).get("name")).isEqualTo("로봇 1호기");
        assertThat(items.get(0).get("operationStatus")).isEqualTo("IDLE");
    }

    @Test
    void rOBOT_001_list_outsider_without_group_sees_nothing() {
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/robots",
                HttpMethod.GET,
                HttpHelper.get(outsiderToken),
                new ParameterizedTypeReference<>() {});
        assertThat(res.getStatusCode().is2xxSuccessful()).isTrue();
        @SuppressWarnings("unchecked")
        Map<String, Object> data = (Map<String, Object>) res.getBody().get("data");
        @SuppressWarnings("unchecked")
        List<Map<String, Object>> items = (List<Map<String, Object>>) data.get("items");
        assertThat(items).isEmpty();
    }

    @Test
    void rOBOT_002_detail_includes_model_detail() {
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/robots/" + fixtures.getRobotId(),
                HttpMethod.GET,
                HttpHelper.get(adminToken),
                new ParameterizedTypeReference<>() {});
        assertThat(res.getStatusCode().is2xxSuccessful()).isTrue();
        @SuppressWarnings("unchecked")
        Map<String, Object> data = (Map<String, Object>) res.getBody().get("data");
        assertThat(data.get("robotId")).isInstanceOf(String.class);
        assertThat(data.get("modelDetail")).isNotNull();
    }

    @Test
    void rOBOT_002_detail_unknown_returns_ROBOT_001() {
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/robots/9999999",
                HttpMethod.GET,
                HttpHelper.get(adminToken),
                new ParameterizedTypeReference<>() {});
        assertThat(res.getStatusCode().value()).isEqualTo(404);
        @SuppressWarnings("unchecked")
        Map<String, Object> error = (Map<String, Object>) res.getBody().get("error");
        assertThat(error.get("code")).isEqualTo("ROBOT_001");
    }

    @Test
    void rOBOT_003_status_returns_robot_status_row() {
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/robots/" + fixtures.getRobotId() + "/status",
                HttpMethod.GET,
                HttpHelper.get(adminToken),
                new ParameterizedTypeReference<>() {});
        assertThat(res.getStatusCode().is2xxSuccessful()).isTrue();
        @SuppressWarnings("unchecked")
        Map<String, Object> data = (Map<String, Object>) res.getBody().get("data");
        assertThat(data.get("connectionStatus")).isEqualTo("CONNECTED");
        assertThat(data.get("operationStatus")).isEqualTo("IDLE");
    }

    @Test
    void rOBOT_008_update_name_operator_forbidden() {
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/robots/" + fixtures.getRobotId(),
                HttpMethod.PUT,
                HttpHelper.put(operatorToken, Map.of("name", "ignored")),
                new ParameterizedTypeReference<>() {});
        assertThat(res.getStatusCode().value()).isEqualTo(403);
        @SuppressWarnings("unchecked")
        Map<String, Object> error = (Map<String, Object>) res.getBody().get("error");
        assertThat(error.get("code")).isEqualTo("AUTH_009");
    }

    @Test
    void rOBOT_008_update_name_admin_succeeds() {
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/robots/" + fixtures.getRobotId(),
                HttpMethod.PUT,
                HttpHelper.put(adminToken, Map.of("name", "포장 로봇 1호기 갱신")),
                new ParameterizedTypeReference<>() {});
        assertThat(res.getStatusCode().is2xxSuccessful()).isTrue();
        @SuppressWarnings("unchecked")
        Map<String, Object> data = (Map<String, Object>) res.getBody().get("data");
        assertThat(data.get("name")).isEqualTo("포장 로봇 1호기 갱신");

        String dbName = jdbcTemplate.queryForObject(
                "SELECT name FROM robot WHERE robot_id = ?", String.class, fixtures.getRobotId());
        assertThat(dbName).isEqualTo("포장 로봇 1호기 갱신");
    }

    @Test
    void rOBOT_009_delete_admin_sets_deleted_at() {
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/robots/" + fixtures.getRobotId(),
                HttpMethod.DELETE,
                HttpHelper.delete(adminToken, Map.of("confirmText", "DELETE_ROBOT", "reason", "test")),
                new ParameterizedTypeReference<>() {});
        assertThat(res.getStatusCode().is2xxSuccessful()).isTrue();

        Integer count = jdbcTemplate.queryForObject(
                "SELECT count(*) FROM robot WHERE robot_id = ? AND deleted_at IS NOT NULL",
                Integer.class, fixtures.getRobotId());
        assertThat(count).isEqualTo(1);
    }
}
