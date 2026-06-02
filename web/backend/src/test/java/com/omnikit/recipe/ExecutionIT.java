package com.omnikit.recipe;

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
 * EXEC-001 실행 이력 목록 / EXEC-002 실행 이력 상세 통합 테스트.
 *
 * <p>조회는 admin/manager 전용. operator 접근 차단.
 */
class ExecutionIT extends AbstractIntegrationTest {

    private String adminToken;
    private String operatorToken;
    private Long executionId;

    @BeforeEach
    void setup() {
        fixtures.seedBasic();
        adminToken = tokens.bearer(tokens.admin(
                fixtures.getAdminUserId(), fixtures.getSiteId(), fixtures.getSiteCode()));
        operatorToken = tokens.bearer(tokens.operator(
                fixtures.getOperatorUserId(), fixtures.getSiteId(), fixtures.getSiteCode(),
                List.of(fixtures.getGroupId())));
        executionId = createExecution();
    }

    // ── EXEC-001 목록 ─────────────────────────────────────────────────────────

    @Test
    void eXEC_001_list_returns_execution_history() {
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/executions",
                HttpMethod.GET,
                HttpHelper.get(adminToken),
                new ParameterizedTypeReference<>() {});

        assertThat(res.getStatusCode().is2xxSuccessful()).isTrue();
        assertThat(res.getBody().get("data")).isNotNull();
    }

    @Test
    void eXEC_001_filter_by_robotId_returns_matching_executions() {
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/executions?robotId=" + fixtures.getRobotId(),
                HttpMethod.GET,
                HttpHelper.get(adminToken),
                new ParameterizedTypeReference<>() {});

        assertThat(res.getStatusCode().is2xxSuccessful()).isTrue();
    }

    @Test
    void eXEC_001_operator_is_forbidden() {
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/executions",
                HttpMethod.GET,
                HttpHelper.get(operatorToken),
                new ParameterizedTypeReference<>() {});

        assertThat(res.getStatusCode().value()).isEqualTo(403);
    }

    // ── EXEC-002 상세 ─────────────────────────────────────────────────────────

    @Test
    void eXEC_002_detail_returns_recipe_log_timeline() {
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/executions/" + executionId,
                HttpMethod.GET,
                HttpHelper.get(adminToken),
                new ParameterizedTypeReference<>() {});

        assertThat(res.getStatusCode().is2xxSuccessful()).isTrue();
        @SuppressWarnings("unchecked")
        Map<String, Object> data = (Map<String, Object>) res.getBody().get("data");
        assertThat(data.get("executionId")).isNotNull();
        assertThat(data.get("status")).isEqualTo("RUNNING");
    }

    @Test
    void eXEC_002_unknown_execution_returns_404() {
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/executions/99999999",
                HttpMethod.GET,
                HttpHelper.get(adminToken),
                new ParameterizedTypeReference<>() {});

        assertThat(res.getStatusCode().value()).isEqualTo(404);
    }

    @Test
    void eXEC_002_operator_is_forbidden() {
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/executions/" + executionId,
                HttpMethod.GET,
                HttpHelper.get(operatorToken),
                new ParameterizedTypeReference<>() {});

        assertThat(res.getStatusCode().value()).isEqualTo(403);
    }

    // ── private helpers ───────────────────────────────────────────────────────

    /** DRAFT 레시피 생성 → MAINTENANCE 진입 → 실행 → robot_recipe_id 반환. */
    private Long createExecution() {
        // 1. 작업 생성
        ResponseEntity<Map<String, Object>> createRes = restTemplate.exchange(
                baseUrl() + "/recipes", HttpMethod.POST,
                HttpHelper.post(adminToken, Map.ofEntries(
                        Map.entry("name", "실행 이력 테스트"),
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
                        Map.entry("target", fixtures.getTargetWaypointId()))),
                new ParameterizedTypeReference<>() {});
        @SuppressWarnings("unchecked")
        Map<String, Object> jobData = (Map<String, Object>) createRes.getBody().get("data");
        long recipeId = Long.parseLong((String) jobData.get("recipeId"));

        // 2. 로봇 MAINTENANCE 상태로 전환
        fixtures.setRobotOperationStatus(fixtures.getRobotId(), "MAINTENANCE");

        // 3. 실행
        restTemplate.exchange(
                baseUrl() + "/recipes/" + recipeId + "/execute", HttpMethod.POST,
                HttpHelper.postIdem(adminToken,
                        Map.of("robotId", fixtures.getRobotId(), "repeatCount", 1),
                        UUID.randomUUID().toString()),
                new ParameterizedTypeReference<Map<String, Object>>() {});

        // 4. DB에서 robot_recipe_id 조회
        return jdbcTemplate.queryForObject(
                "SELECT robot_recipe_id FROM robot_recipe WHERE robot_id = ? AND recipe_id = ?",
                Long.class, fixtures.getRobotId(), recipeId);
    }
}
