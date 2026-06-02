package com.omnikit.gripper;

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
 * GRIPPER-001~006 그리퍼 마스터 CRUD 통합 테스트.
 * (GRIPPER-007/008 부착·탈착은 GripperAttachmentIT, GRIPPER-009 status는 미구현)
 */
class GripperCrudIT extends AbstractIntegrationTest {

    private String adminToken;

    @BeforeEach
    void setup() {
        fixtures.seedBasic();
        adminToken = tokens.bearer(tokens.admin(
                fixtures.getAdminUserId(), fixtures.getSiteId(), fixtures.getSiteCode()));
    }

    // ── GRIPPER-001 목록 ──────────────────────────────────────────────────────

    @Test
    void gRIPPER_001_list_returns_seeded_gripper() {
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/grippers",
                HttpMethod.GET,
                HttpHelper.get(adminToken),
                new ParameterizedTypeReference<>() {});

        assertThat(res.getStatusCode().is2xxSuccessful()).isTrue();
        @SuppressWarnings("unchecked")
        Map<String, Object> data = (Map<String, Object>) res.getBody().get("data");
        assertThat(data).isNotNull();
    }

    // ── GRIPPER-002 상세 ──────────────────────────────────────────────────────

    @Test
    void gRIPPER_002_detail_returns_gripper() {
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/grippers/" + fixtures.getGripperId(),
                HttpMethod.GET,
                HttpHelper.get(adminToken),
                new ParameterizedTypeReference<>() {});

        assertThat(res.getStatusCode().is2xxSuccessful()).isTrue();
        @SuppressWarnings("unchecked")
        Map<String, Object> data = (Map<String, Object>) res.getBody().get("data");
        assertThat(Long.parseLong(String.valueOf(data.get("gripperId")))).isEqualTo(fixtures.getGripperId());
    }

    @Test
    void gRIPPER_002_unknown_gripper_returns_404() {
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/grippers/99999999",
                HttpMethod.GET,
                HttpHelper.get(adminToken),
                new ParameterizedTypeReference<>() {});

        assertThat(res.getStatusCode().value()).isEqualTo(404);
    }

    // ── GRIPPER-003 등록 ──────────────────────────────────────────────────────

    @Test
    void gRIPPER_003_admin_creates_gripper() {
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/admin/grippers",
                HttpMethod.POST,
                HttpHelper.post(adminToken,
                        Map.of("gripperModelId", fixtures.getGripperModelId(),
                                "serialNumber", "RBQ-NEW-0001",
                                "isExternalGrip", "INTERNAL",
                                "isFingerInward", "INWARD")),
                new ParameterizedTypeReference<>() {});

        assertThat(res.getStatusCode().is2xxSuccessful()).isTrue();
        @SuppressWarnings("unchecked")
        Map<String, Object> data = (Map<String, Object>) res.getBody().get("data");
        assertThat(data.get("serialNumber")).isEqualTo("RBQ-NEW-0001");
    }

    @Test
    void gRIPPER_003_duplicate_serial_returns_409() {
        // 이미 seedBasic 에서 "RBQ-2F85-0001" 로 등록됨
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/admin/grippers",
                HttpMethod.POST,
                HttpHelper.post(adminToken,
                        Map.of("gripperModelId", fixtures.getGripperModelId(),
                                "serialNumber", "RBQ-2F85-0001",
                                "isExternalGrip", "INTERNAL",
                                "isFingerInward", "INWARD")),
                new ParameterizedTypeReference<>() {});

        assertThat(res.getStatusCode().value()).isEqualTo(409);
    }

    // ── GRIPPER-004 수정 ──────────────────────────────────────────────────────

    @Test
    void gRIPPER_004_admin_updates_gripper() {
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/admin/grippers/" + fixtures.getGripperId(),
                HttpMethod.PUT,
                HttpHelper.put(adminToken, Map.of("isExternalGrip", "EXTERNAL")),
                new ParameterizedTypeReference<>() {});

        assertThat(res.getStatusCode().is2xxSuccessful()).isTrue();
    }

    // ── GRIPPER-005 삭제 ──────────────────────────────────────────────────────

    @Test
    void gRIPPER_005_admin_soft_deletes_gripper() {
        // 부착되지 않은 새 그리퍼 생성 후 삭제
        long newGripperId = fixtures.seedGripper("RBQ-DEL-0001", false);

        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/admin/grippers/" + newGripperId,
                HttpMethod.DELETE,
                HttpHelper.delete(adminToken, Map.of("confirmText", "DELETE_GRIPPER")),
                new ParameterizedTypeReference<>() {});

        assertThat(res.getStatusCode().is2xxSuccessful()).isTrue();

        Integer count = jdbcTemplate.queryForObject(
                "SELECT count(*) FROM gripper WHERE gripper_id = ? AND deleted_at IS NULL",
                Integer.class, newGripperId);
        assertThat(count).isZero();
    }

    @Test
    void gRIPPER_005_delete_wrong_confirmText_returns_4xx() {
        long newGripperId = fixtures.seedGripper("RBQ-DEL-0002", false);

        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/admin/grippers/" + newGripperId,
                HttpMethod.DELETE,
                HttpHelper.delete(adminToken, Map.of("confirmText", "WRONG")),
                new ParameterizedTypeReference<>() {});

        assertThat(res.getStatusCode().is4xxClientError()).isTrue();
    }

    // ── GRIPPER-006 시뮬레이션 등록 ───────────────────────────────────────────

    @Test
    void gRIPPER_006_admin_creates_simulated_gripper() {
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/admin/grippers/simulated",
                HttpMethod.POST,
                HttpHelper.post(adminToken,
                        Map.of("gripperModelId", fixtures.getGripperModelId(),
                                "serialNumber", "SIM-RBQ-0001",
                                "isExternalGrip", "INTERNAL",
                                "isFingerInward", "INWARD")),
                new ParameterizedTypeReference<>() {});

        assertThat(res.getStatusCode().is2xxSuccessful()).isTrue();
        @SuppressWarnings("unchecked")
        Map<String, Object> data = (Map<String, Object>) res.getBody().get("data");
        assertThat(data.get("serialNumber")).isEqualTo("SIM-RBQ-0001");
    }

    // ── private helpers ───────────────────────────────────────────────────────

    @SuppressWarnings("unchecked")
    private String errorCode(ResponseEntity<Map<String, Object>> res) {
        Map<String, Object> error = (Map<String, Object>) res.getBody().get("error");
        return (String) error.get("code");
    }
}
