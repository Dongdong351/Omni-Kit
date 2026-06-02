package com.omnikit.recipe;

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

/** JOB-002/003/006 + recipe.status × robot.operation_status 매트릭스. */
class JobExecutionIT extends AbstractIntegrationTest {

    private String adminToken;
    private Long recipeId;

    @BeforeEach
    void setup() {
        fixtures.seedBasic();
        adminToken = tokens.bearer(tokens.admin(
                fixtures.getAdminUserId(), fixtures.getSiteId(), fixtures.getSiteCode()));
        recipeId = createDraftJob();
    }

    private Long createDraftJob() {
        Map<String, Object> body = Map.ofEntries(
                Map.entry("name", "테스트 작업"),
                Map.entry("description", "통합 테스트"),
                Map.entry("editorMode", "SEQUENTIAL"),
                Map.entry("recipeType", "PICK_PLACE"),
                Map.entry("motionType", "MOVEL"),
                Map.entry("approachOffsetZ", 50),
                Map.entry("gripWidth", 30),
                Map.entry("releaseWidth", 70),
                Map.entry("gripForce", 40),
                Map.entry("home", fixtures.getHomeWaypointId()),
                Map.entry("source", fixtures.getSourceWaypointId()),
                Map.entry("target", fixtures.getTargetWaypointId()));
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/recipes", HttpMethod.POST,
                HttpHelper.post(adminToken, body),
                new ParameterizedTypeReference<>() {});
        assertThat(res.getStatusCode().is2xxSuccessful()).isTrue();
        @SuppressWarnings("unchecked")
        Map<String, Object> data = (Map<String, Object>) res.getBody().get("data");
        return Long.parseLong((String) data.get("recipeId"));
    }

    @Test
    void execute_DRAFT_on_IDLE_returns_JOB_006() {
        // DRAFT 는 MAINTENANCE 가 아니면 거부 (정책 1-a)
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/recipes/" + recipeId + "/execute",
                HttpMethod.POST,
                HttpHelper.postIdem(adminToken,
                        Map.of("robotId", fixtures.getRobotId(), "repeatCount", 1),
                        UUID.randomUUID().toString()),
                new ParameterizedTypeReference<>() {});
        assertThat(res.getStatusCode().value()).isEqualTo(400); // JOB_003 검증 실패
        @SuppressWarnings("unchecked")
        Map<String, Object> error = (Map<String, Object>) res.getBody().get("error");
        assertThat(error.get("code")).isIn("JOB_003", "JOB_006");
    }

    @Test
    void execute_DRAFT_on_MAINTENANCE_starts_RUNNING() {
        fixtures.setRobotOperationStatus(fixtures.getRobotId(), "MAINTENANCE");
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/recipes/" + recipeId + "/execute",
                HttpMethod.POST,
                HttpHelper.postIdem(adminToken,
                        Map.of("robotId", fixtures.getRobotId(), "repeatCount", 1),
                        UUID.randomUUID().toString()),
                new ParameterizedTypeReference<>() {});
        assertThat(res.getStatusCode().is2xxSuccessful()).isTrue();
        @SuppressWarnings("unchecked")
        Map<String, Object> data = (Map<String, Object>) res.getBody().get("data");
        assertThat(data.get("status")).isEqualTo("RUNNING");

        Integer rrCount = jdbcTemplate.queryForObject(
                "SELECT count(*) FROM robot_recipe WHERE robot_id = ? AND recipe_id = ?",
                Integer.class, fixtures.getRobotId(), recipeId);
        assertThat(rrCount).isEqualTo(1);

        Integer logCount = jdbcTemplate.queryForObject(
                "SELECT count(*) FROM recipe_log WHERE title = 'RUNNING'", Integer.class);
        assertThat(logCount).isEqualTo(1);
    }

    @Test
    void delete_archives_recipe_keeps_history() {
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/recipes/" + recipeId, HttpMethod.DELETE,
                HttpHelper.delete(adminToken, null),
                new ParameterizedTypeReference<>() {});
        assertThat(res.getStatusCode().is2xxSuccessful()).isTrue();
        String status = jdbcTemplate.queryForObject(
                "SELECT status FROM recipe WHERE recipe_id = ?", String.class, recipeId);
        assertThat(status).isEqualTo("ARCHIVED");
    }
}
