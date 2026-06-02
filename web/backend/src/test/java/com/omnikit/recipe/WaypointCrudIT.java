package com.omnikit.recipe;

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

class WaypointCrudIT extends AbstractIntegrationTest {

    private String adminToken;

    @BeforeEach
    void setup() {
        fixtures.seedBasic();
        adminToken = tokens.bearer(tokens.admin(
                fixtures.getAdminUserId(), fixtures.getSiteId(), fixtures.getSiteCode()));
    }

    @Test
    void delete_unused_waypoint_soft_deletes_and_hides_from_list() {
        long waypointId = fixtures.seedWaypoint("삭제 가능 위치", 10, 20, 30);

        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/waypoints/" + waypointId,
                HttpMethod.DELETE,
                HttpHelper.delete(adminToken, null),
                new ParameterizedTypeReference<>() {});

        assertThat(res.getStatusCode().is2xxSuccessful()).isTrue();

        Integer count = jdbcTemplate.queryForObject(
                "SELECT count(*) FROM waypoint WHERE waypoint_id = ? AND deleted_at IS NOT NULL",
                Integer.class, waypointId);
        assertThat(count).isOne();

        ResponseEntity<Map<String, Object>> listRes = restTemplate.exchange(
                baseUrl() + "/waypoints",
                HttpMethod.GET,
                HttpHelper.get(adminToken),
                new ParameterizedTypeReference<>() {});
        assertThat(listRes.getStatusCode().is2xxSuccessful()).isTrue();
        assertThat(waypointIds(listRes)).doesNotContain(String.valueOf(waypointId));
    }

    @Test
    void delete_waypoint_used_by_recipe_soft_deletes() {
        createMoveRecipe("참조 중인 작업", fixtures.getTargetWaypointId());

        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/waypoints/" + fixtures.getTargetWaypointId(),
                HttpMethod.DELETE,
                HttpHelper.delete(adminToken, null),
                new ParameterizedTypeReference<>() {});

        assertThat(res.getStatusCode().is2xxSuccessful()).isTrue();

        Integer count = jdbcTemplate.queryForObject(
                "SELECT count(*) FROM waypoint WHERE waypoint_id = ? AND deleted_at IS NOT NULL",
                Integer.class, fixtures.getTargetWaypointId());
        assertThat(count).isOne();
    }

    @Test
    void create_same_name_after_soft_delete_succeeds() {
        long waypointId = fixtures.seedWaypoint("재사용 위치", 10, 20, 30);

        ResponseEntity<Map<String, Object>> deleteRes = restTemplate.exchange(
                baseUrl() + "/waypoints/" + waypointId,
                HttpMethod.DELETE,
                HttpHelper.delete(adminToken, null),
                new ParameterizedTypeReference<>() {});
        assertThat(deleteRes.getStatusCode().is2xxSuccessful()).isTrue();

        ResponseEntity<Map<String, Object>> createRes = restTemplate.exchange(
                baseUrl() + "/waypoints",
                HttpMethod.POST,
                HttpHelper.post(adminToken, waypointBody("재사용 위치")),
                new ParameterizedTypeReference<>() {});

        assertThat(createRes.getStatusCode().is2xxSuccessful()).isTrue();
    }

    private void createMoveRecipe(String name, Long targetWaypointId) {
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/recipes",
                HttpMethod.POST,
                HttpHelper.post(adminToken, Map.of(
                        "name", name,
                        "description", "waypoint delete guard",
                        "editorMode", "SEQUENTIAL",
                        "recipeType", "move",
                        "motionType", "MOVEL",
                        "target", targetWaypointId)),
                new ParameterizedTypeReference<>() {});
        assertThat(res.getStatusCode().is2xxSuccessful()).isTrue();
    }

    private static Map<String, Object> waypointBody(String name) {
        return Map.of(
                "name", name,
                "posX", 0,
                "posY", 0,
                "posZ", 0,
                "rotX", 0,
                "rotY", 0,
                "rotZ", 0);
    }

    @SuppressWarnings("unchecked")
    private List<String> waypointIds(ResponseEntity<Map<String, Object>> res) {
        List<Map<String, Object>> data = (List<Map<String, Object>>) res.getBody().get("data");
        return data.stream().map(row -> String.valueOf(row.get("waypointId"))).toList();
    }
}
