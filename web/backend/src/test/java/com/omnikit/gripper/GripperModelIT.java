package com.omnikit.gripper;

import static org.assertj.core.api.Assertions.assertThat;

import com.omnikit.support.AbstractIntegrationTest;
import com.omnikit.support.HttpHelper;
import java.math.BigDecimal;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.core.ParameterizedTypeReference;
import org.springframework.http.HttpMethod;
import org.springframework.http.ResponseEntity;

/**
 * GRIPPER-MODEL-001~005 그리퍼 모델 마스터 CRUD 통합 테스트.
 */
class GripperModelIT extends AbstractIntegrationTest {

    private String adminToken;

    @BeforeEach
    void setup() {
        fixtures.seedBasic();
        adminToken = tokens.bearer(tokens.admin(
                fixtures.getAdminUserId(), fixtures.getSiteId(), fixtures.getSiteCode()));
    }

    // ── GRIPPER-MODEL-001 목록 ────────────────────────────────────────────────

    @Test
    void gRIPPER_MODEL_001_list_returns_seeded_model() {
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/gripper-models",
                HttpMethod.GET,
                HttpHelper.get(adminToken),
                new ParameterizedTypeReference<>() {});

        assertThat(res.getStatusCode().is2xxSuccessful()).isTrue();
        assertThat(res.getBody().get("data")).isNotNull();
    }

    // ── GRIPPER-MODEL-002 상세 ────────────────────────────────────────────────

    @Test
    void gRIPPER_MODEL_002_detail_returns_gripper_model() {
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/gripper-models/" + fixtures.getGripperModelId(),
                HttpMethod.GET,
                HttpHelper.get(adminToken),
                new ParameterizedTypeReference<>() {});

        assertThat(res.getStatusCode().is2xxSuccessful()).isTrue();
        @SuppressWarnings("unchecked")
        Map<String, Object> data = (Map<String, Object>) res.getBody().get("data");
        assertThat(Long.parseLong(String.valueOf(data.get("gripperModelId")))).isEqualTo(fixtures.getGripperModelId());
        assertThat(data.get("modelName")).isEqualTo("2F-85");
    }

    @Test
    void gRIPPER_MODEL_002_unknown_model_returns_404() {
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/gripper-models/99999999",
                HttpMethod.GET,
                HttpHelper.get(adminToken),
                new ParameterizedTypeReference<>() {});

        assertThat(res.getStatusCode().value()).isEqualTo(404);
    }

    // ── GRIPPER-MODEL-003 등록 ────────────────────────────────────────────────

    @Test
    void gRIPPER_MODEL_003_admin_creates_gripper_model() {
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/admin/gripper-models",
                HttpMethod.POST,
                HttpHelper.post(adminToken, newModelBody("OnRobot", "RG2")),
                new ParameterizedTypeReference<>() {});

        assertThat(res.getStatusCode().is2xxSuccessful()).isTrue();
        @SuppressWarnings("unchecked")
        Map<String, Object> data = (Map<String, Object>) res.getBody().get("data");
        assertThat(data.get("modelName")).isEqualTo("RG2");
    }

    @Test
    void gRIPPER_MODEL_003_duplicate_model_name_returns_409() {
        // seedBasic 에서 "Robotiq / 2F-85" 이미 등록
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/admin/gripper-models",
                HttpMethod.POST,
                HttpHelper.post(adminToken, newModelBody("Robotiq", "2F-85")),
                new ParameterizedTypeReference<>() {});

        assertThat(res.getStatusCode().value()).isEqualTo(409);
    }

    // ── GRIPPER-MODEL-004 수정 ────────────────────────────────────────────────

    @Test
    void gRIPPER_MODEL_004_admin_updates_gripper_model() {
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/admin/gripper-models/" + fixtures.getGripperModelId(),
                HttpMethod.PUT,
                HttpHelper.put(adminToken, Map.of("payloadForceFitKg", BigDecimal.valueOf(6.0))),
                new ParameterizedTypeReference<>() {});

        assertThat(res.getStatusCode().is2xxSuccessful()).isTrue();
    }

    // ── GRIPPER-MODEL-005 삭제 ────────────────────────────────────────────────

    @Test
    void gRIPPER_MODEL_005_admin_soft_deletes_gripper_model() {
        // 그리퍼가 참조하지 않는 새 모델 생성 후 삭제
        ResponseEntity<Map<String, Object>> createRes = restTemplate.exchange(
                baseUrl() + "/admin/gripper-models",
                HttpMethod.POST,
                HttpHelper.post(adminToken, newModelBody("Schunk", "EGP-40")),
                new ParameterizedTypeReference<>() {});
        @SuppressWarnings("unchecked")
        Map<String, Object> created = (Map<String, Object>) createRes.getBody().get("data");
        long newModelId = Long.parseLong(String.valueOf(created.get("gripperModelId")));

        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/admin/gripper-models/" + newModelId,
                HttpMethod.DELETE,
                HttpHelper.delete(adminToken, Map.of("confirmText", "DELETE_GRIPPER_MODEL")),
                new ParameterizedTypeReference<>() {});

        assertThat(res.getStatusCode().is2xxSuccessful()).isTrue();

        Integer count = jdbcTemplate.queryForObject(
                "SELECT count(*) FROM gripper_model WHERE gripper_model_id = ? AND deleted_at IS NULL",
                Integer.class, newModelId);
        assertThat(count).isZero();
    }

    @Test
    void gRIPPER_MODEL_005_delete_model_in_use_returns_409() {
        // seedBasic 의 gripperModel 은 gripper 에서 참조 중
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/admin/gripper-models/" + fixtures.getGripperModelId(),
                HttpMethod.DELETE,
                HttpHelper.delete(adminToken, Map.of("confirmText", "DELETE_GRIPPER_MODEL")),
                new ParameterizedTypeReference<>() {});

        assertThat(res.getStatusCode().value()).isEqualTo(409);
    }

    // ── private helpers ───────────────────────────────────────────────────────

    private static Map<String, Object> newModelBody(String manufacturer, String modelName) {
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("manufacturer", manufacturer);
        body.put("modelName", modelName);
        body.put("payloadForceFitKg", BigDecimal.valueOf(5.0));
        body.put("strokeMm", 85);
        body.put("gripForceMinN", BigDecimal.valueOf(20.0));
        body.put("gripForceMaxN", BigDecimal.valueOf(235.0));
        body.put("gripSpeedMinMmS", 20);
        body.put("gripSpeedMaxMmS", 150);
        body.put("gripWidthRangesJson", Map.of("ranges", List.of(Map.of("min", 0, "max", 85))));
        body.put("weightKg", BigDecimal.valueOf(0.9));
        body.put("mountType", "ISO-9409-1-50");
        return body;
    }
}
