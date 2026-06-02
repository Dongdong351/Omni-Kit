package com.omnikit.robot;

import static org.assertj.core.api.Assertions.assertThat;

import com.omnikit.support.AbstractIntegrationTest;
import com.omnikit.support.HttpHelper;
import java.math.BigDecimal;
import java.util.Map;
import java.util.UUID;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.core.ParameterizedTypeReference;
import org.springframework.http.HttpMethod;
import org.springframework.http.ResponseEntity;

/**
 * MODEL-001~005 로봇 모델 마스터 CRUD 통합 테스트.
 */
class RobotModelIT extends AbstractIntegrationTest {

    private String adminToken;

    @BeforeEach
    void setup() {
        fixtures.seedBasic();
        adminToken = tokens.bearer(tokens.admin(
                fixtures.getAdminUserId(), fixtures.getSiteId(), fixtures.getSiteCode()));
    }

    // ── MODEL-001 목록 ────────────────────────────────────────────────────────

    @Test
    void mODEL_001_list_returns_seeded_model() {
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/robot-models",
                HttpMethod.GET,
                HttpHelper.get(adminToken),
                new ParameterizedTypeReference<>() {});

        assertThat(res.getStatusCode().is2xxSuccessful()).isTrue();
        assertThat(res.getBody().get("data")).isNotNull();
    }

    // ── MODEL-002 상세 ────────────────────────────────────────────────────────

    @Test
    void mODEL_002_detail_returns_robot_model() {
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/robot-models/" + fixtures.getRobotModelId(),
                HttpMethod.GET,
                HttpHelper.get(adminToken),
                new ParameterizedTypeReference<>() {});

        assertThat(res.getStatusCode().is2xxSuccessful()).isTrue();
        @SuppressWarnings("unchecked")
        Map<String, Object> data = (Map<String, Object>) res.getBody().get("data");
        assertThat(data.get("robotModelId")).isInstanceOf(String.class);
        assertThat(Long.parseLong(String.valueOf(data.get("robotModelId")))).isEqualTo(fixtures.getRobotModelId());
        assertThat(data.get("modelName")).isEqualTo("UR5e");
    }

    @Test
    void mODEL_002_unknown_model_returns_404() {
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/robot-models/99999999",
                HttpMethod.GET,
                HttpHelper.get(adminToken),
                new ParameterizedTypeReference<>() {});

        assertThat(res.getStatusCode().value()).isEqualTo(404);
    }

    // ── MODEL-003 등록 ────────────────────────────────────────────────────────

    @Test
    void mODEL_003_admin_creates_robot_model() {
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/admin/robot-models",
                HttpMethod.POST,
                HttpHelper.post(adminToken, newModelBody("FANUC", "CRX-10iA")),
                new ParameterizedTypeReference<>() {});

        assertThat(res.getStatusCode().is2xxSuccessful()).isTrue();
        @SuppressWarnings("unchecked")
        Map<String, Object> data = (Map<String, Object>) res.getBody().get("data");
        assertThat(data.get("modelName")).isEqualTo("CRX-10iA");
    }

    @Test
    void mODEL_003_duplicate_model_name_returns_409() {
        // seedBasic 에서 "Universal Robots / UR5e" 이미 등록
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/admin/robot-models",
                HttpMethod.POST,
                HttpHelper.post(adminToken, newModelBody("Universal Robots", "UR5e")),
                new ParameterizedTypeReference<>() {});

        assertThat(res.getStatusCode().value()).isEqualTo(409);
    }

    // ── MODEL-004 수정 ────────────────────────────────────────────────────────

    @Test
    void mODEL_004_admin_updates_robot_model() {
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/admin/robot-models/" + fixtures.getRobotModelId(),
                HttpMethod.PUT,
                HttpHelper.put(adminToken, Map.of("payloadKg", BigDecimal.valueOf(6.0))),
                new ParameterizedTypeReference<>() {});

        assertThat(res.getStatusCode().is2xxSuccessful()).isTrue();
    }

    // ── MODEL-005 삭제 ────────────────────────────────────────────────────────

    @Test
    void mODEL_005_admin_soft_deletes_robot_model() {
        // 로봇이 참조하지 않는 새 모델 생성 후 삭제
        ResponseEntity<Map<String, Object>> createRes = restTemplate.exchange(
                baseUrl() + "/admin/robot-models",
                HttpMethod.POST,
                HttpHelper.post(adminToken, newModelBody("ABB", "IRB-1200")),
                new ParameterizedTypeReference<>() {});
        @SuppressWarnings("unchecked")
        Map<String, Object> created = (Map<String, Object>) createRes.getBody().get("data");
        assertThat(created.get("robotModelId")).isInstanceOf(String.class);
        long newModelId = Long.parseLong(String.valueOf(created.get("robotModelId")));

        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/admin/robot-models/" + newModelId,
                HttpMethod.DELETE,
                HttpHelper.delete(adminToken, Map.of("confirmText", "DELETE_ROBOT_MODEL")),
                new ParameterizedTypeReference<>() {});

        assertThat(res.getStatusCode().is2xxSuccessful()).isTrue();

        Integer count = jdbcTemplate.queryForObject(
                "SELECT count(*) FROM robot_model WHERE robot_model_id = ? AND deleted_at IS NULL",
                Integer.class, newModelId);
        assertThat(count).isZero();
    }

    @Test
    void mODEL_005_delete_model_in_use_returns_409() {
        // seedBasic 의 robotModel 은 robot 에서 참조 중
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/admin/robot-models/" + fixtures.getRobotModelId(),
                HttpMethod.DELETE,
                HttpHelper.delete(adminToken, Map.of("confirmText", "DELETE_ROBOT_MODEL")),
                new ParameterizedTypeReference<>() {});

        assertThat(res.getStatusCode().value()).isEqualTo(409);
    }

    // ── private helpers ───────────────────────────────────────────────────────

    private static Map<String, Object> newModelBody(String manufacturer, String modelName) {
        return Map.of(
                "manufacturer", manufacturer,
                "modelName", modelName,
                "payloadKg", BigDecimal.valueOf(5.0),
                "weightKg", BigDecimal.valueOf(20.6),
                "maxTcpSpeedMmS", BigDecimal.valueOf(1000.0),
                "maxTcpAccelerationMmS2", BigDecimal.valueOf(2500.0),
                "model3dPath", "/models/test.glb");
    }
}
