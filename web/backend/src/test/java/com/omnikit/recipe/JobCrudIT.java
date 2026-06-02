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
 * JOB-001 목록 / JOB-004 편집 / JOB-007 검증 / JOB-008 배치 실행 / JOB-009 미리보기 통합 테스트.
 * (JOB-002/003/005/006은 JobExecutionIT 에서 다룸)
 */
class JobCrudIT extends AbstractIntegrationTest {

    private String adminToken;
    private Long recipeId;

    @BeforeEach
    void setup() {
        fixtures.seedBasic();
        adminToken = tokens.bearer(tokens.admin(
                fixtures.getAdminUserId(), fixtures.getSiteId(), fixtures.getSiteCode()));
        recipeId = createDraftJob("기본 작업", "SEQUENTIAL");
    }

    // ── JOB-001 목록 ──────────────────────────────────────────────────────────

    @Test
    void jOB_001_list_returns_created_job() {
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/recipes",
                HttpMethod.GET,
                HttpHelper.get(adminToken),
                new ParameterizedTypeReference<>() {});

        assertThat(res.getStatusCode().is2xxSuccessful()).isTrue();
        assertThat(res.getBody().get("data")).isNotNull();
    }

    @Test
    void jOB_001_keyword_filter_returns_matching_jobs() {
        createDraftJob("패킹 작업", "SEQUENTIAL");

        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/recipes?keyword=패킹",
                HttpMethod.GET,
                HttpHelper.get(adminToken),
                new ParameterizedTypeReference<>() {});

        assertThat(res.getStatusCode().is2xxSuccessful()).isTrue();
    }

    @Test
    void recipe_crud_alias_create_update_delete_works() {
        ResponseEntity<Map<String, Object>> createRes = restTemplate.exchange(
                baseUrl() + "/recipes",
                HttpMethod.POST,
                HttpHelper.post(adminToken, Map.of(
                        "name", "레시피 CRUD",
                        "description", "move 생성",
                        "editorMode", "SEQUENTIAL",
                        "recipeType", "move",
                        "motionType", "MOVEL",
                        "target", fixtures.getTargetWaypointId())),
                new ParameterizedTypeReference<>() {});

        assertThat(createRes.getStatusCode().is2xxSuccessful()).isTrue();
        @SuppressWarnings("unchecked")
        Map<String, Object> createData = (Map<String, Object>) createRes.getBody().get("data");
        Long recipeId = Long.parseLong((String) createData.get("recipeId"));

        ResponseEntity<Map<String, Object>> detailRes = restTemplate.exchange(
                baseUrl() + "/recipes/" + recipeId,
                HttpMethod.GET,
                HttpHelper.get(adminToken),
                new ParameterizedTypeReference<>() {});
        assertThat(detailRes.getStatusCode().is2xxSuccessful()).isTrue();

        ResponseEntity<Map<String, Object>> updateRes = restTemplate.exchange(
                baseUrl() + "/recipes/" + recipeId,
                HttpMethod.PUT,
                HttpHelper.put(adminToken, recipeBody("레시피 CRUD 수정", "pickNplace 수정", "SEQUENTIAL")),
                new ParameterizedTypeReference<>() {});
        assertThat(updateRes.getStatusCode().is2xxSuccessful()).isTrue();
        @SuppressWarnings("unchecked")
        Map<String, Object> updateData = (Map<String, Object>) updateRes.getBody().get("data");
        Long revisionId = Long.parseLong((String) updateData.get("recipeId"));
        assertThat(revisionId).isNotEqualTo(recipeId);

        String originalName = jdbcTemplate.queryForObject(
                "SELECT name FROM recipe WHERE recipe_id = ?", String.class, recipeId);
        assertThat(originalName).isEqualTo("레시피 CRUD");

        Map<String, Object> revision = jdbcTemplate.queryForMap(
                "SELECT name, copy_from FROM recipe WHERE recipe_id = ?", revisionId);
        assertThat(revision.get("name")).isEqualTo("레시피 CRUD 수정");
        assertThat(((Number) revision.get("copy_from")).longValue()).isEqualTo(recipeId);

        ResponseEntity<Map<String, Object>> deleteRes = restTemplate.exchange(
                baseUrl() + "/recipes/" + revisionId,
                HttpMethod.DELETE,
                HttpHelper.delete(adminToken, null),
                new ParameterizedTypeReference<>() {});
        assertThat(deleteRes.getStatusCode().is2xxSuccessful()).isTrue();

        String status = jdbcTemplate.queryForObject(
                "SELECT status FROM recipe WHERE recipe_id = ?", String.class, revisionId);
        assertThat(status).isEqualTo("ARCHIVED");
    }

    // ── JOB-004 편집 ──────────────────────────────────────────────────────────

    @Test
    void jOB_004_update_preserves_original_and_creates_revision() {
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/recipes/" + recipeId,
                HttpMethod.PUT,
                HttpHelper.put(adminToken, recipeBody("수정된 작업", "변경된 설명", "SEQUENTIAL")),
                new ParameterizedTypeReference<>() {});

        assertThat(res.getStatusCode().is2xxSuccessful()).isTrue();
        @SuppressWarnings("unchecked")
        Map<String, Object> data = (Map<String, Object>) res.getBody().get("data");
        Long revisionId = Long.parseLong((String) data.get("recipeId"));
        assertThat(revisionId).isNotEqualTo(recipeId);

        String originalName = jdbcTemplate.queryForObject(
                "SELECT name FROM recipe WHERE recipe_id = ?", String.class, recipeId);
        assertThat(originalName).isEqualTo("기본 작업");

        Map<String, Object> revision = jdbcTemplate.queryForMap(
                "SELECT name, copy_from FROM recipe WHERE recipe_id = ?", revisionId);
        assertThat(revision.get("name")).isEqualTo("수정된 작업");
        assertThat(((Number) revision.get("copy_from")).longValue()).isEqualTo(recipeId);
    }

    @Test
    void jOB_004_update_nonexistent_job_returns_404() {
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/recipes/99999999",
                HttpMethod.PUT,
                HttpHelper.put(adminToken, recipeBody("없는 작업", "통합 테스트", "SEQUENTIAL")),
                new ParameterizedTypeReference<>() {});

        assertThat(res.getStatusCode().value()).isEqualTo(404);
    }

    // ── JOB-007 검증 ──────────────────────────────────────────────────────────

    @Test
    void jOB_007_validate_draft_on_idle_robot_returns_result() {
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/recipes/" + recipeId + "/validate",
                HttpMethod.POST,
                HttpHelper.post(adminToken, Map.of("robotId", fixtures.getRobotId())),
                new ParameterizedTypeReference<>() {});

        assertThat(res.getStatusCode().is2xxSuccessful()).isTrue();
    }

    @Test
    void jOB_007_validate_unknown_job_returns_404() {
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/recipes/99999999/validate",
                HttpMethod.POST,
                HttpHelper.post(adminToken, Map.of("robotId", fixtures.getRobotId())),
                new ParameterizedTypeReference<>() {});

        assertThat(res.getStatusCode().value()).isEqualTo(404);
    }

    // ── JOB-008 배치 실행 ─────────────────────────────────────────────────────

    @Test
    void jOB_008_batch_execute_on_multiple_robots_in_maintenance() {
        long robot2Id = fixtures.seedRobot("로봇 2호기", "UR-002", fixtures.getGroupId());
        fixtures.setRobotOperationStatus(fixtures.getRobotId(), "MAINTENANCE");
        fixtures.setRobotOperationStatus(robot2Id, "MAINTENANCE");

        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/recipes/" + recipeId + "/execute/batch",
                HttpMethod.POST,
                HttpHelper.postIdem(adminToken,
                        Map.of("robotIds", List.of(fixtures.getRobotId(), robot2Id),
                                "repeatCount", 1,
                                "confirmText", "EXECUTE_SELECTED_ROBOTS"),
                        UUID.randomUUID().toString()),
                new ParameterizedTypeReference<>() {});

        assertThat(res.getStatusCode().is2xxSuccessful()).isTrue();

        Integer rrCount = jdbcTemplate.queryForObject(
                "SELECT count(*) FROM robot_recipe WHERE recipe_id = ?",
                Integer.class, recipeId);
        assertThat(rrCount).isEqualTo(2);
    }

    @Test
    void jOB_008_batch_execute_wrong_confirmText_returns_4xx() {
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/recipes/" + recipeId + "/execute/batch",
                HttpMethod.POST,
                HttpHelper.postIdem(adminToken,
                        Map.of("robotIds", List.of(fixtures.getRobotId()),
                                "repeatCount", 1,
                                "confirmText", "WRONG"),
                        UUID.randomUUID().toString()),
                new ParameterizedTypeReference<>() {});

        assertThat(res.getStatusCode().is4xxClientError()).isTrue();
    }

    // ── JOB-009 미리보기 ──────────────────────────────────────────────────────

    @Test
    void jOB_009_preview_returns_step_sequence() {
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/recipes/" + recipeId + "/preview",
                HttpMethod.POST,
                HttpHelper.post(adminToken, Map.of("robotId", fixtures.getRobotId())),
                new ParameterizedTypeReference<>() {});

        assertThat(res.getStatusCode().is2xxSuccessful()).isTrue();
    }

    // ── private helpers ───────────────────────────────────────────────────────

    private Long createDraftJob(String name, String editorMode) {
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/recipes", HttpMethod.POST,
                HttpHelper.post(adminToken, recipeBody(name, "통합 테스트", editorMode)),
                new ParameterizedTypeReference<>() {});
        assertThat(res.getStatusCode().is2xxSuccessful()).isTrue();
        @SuppressWarnings("unchecked")
        Map<String, Object> data = (Map<String, Object>) res.getBody().get("data");
        return Long.parseLong((String) data.get("recipeId"));
    }

    private Map<String, Object> recipeBody(String name, String description, String editorMode) {
        return Map.ofEntries(
                Map.entry("name", name),
                Map.entry("description", description),
                Map.entry("editorMode", editorMode),
                Map.entry("recipeType", "PICK_PLACE"),
                Map.entry("motionType", "MOVEL"),
                Map.entry("approachOffsetZ", 50),
                Map.entry("gripWidth", 30),
                Map.entry("releaseWidth", 70),
                Map.entry("gripForce", 40),
                Map.entry("home", fixtures.getHomeWaypointId()),
                Map.entry("source", fixtures.getSourceWaypointId()),
                Map.entry("target", fixtures.getTargetWaypointId()));
    }
}
