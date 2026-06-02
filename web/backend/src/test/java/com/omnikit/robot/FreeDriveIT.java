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

/**
 * ROBOT-015 Free Drive 활성화 / ROBOT-016 비활성화 / ROBOT-017 상태 조회 통합 테스트.
 */
class FreeDriveIT extends AbstractIntegrationTest {

    private String adminToken;

    @BeforeEach
    void setup() {
        fixtures.seedBasic();
        adminToken = tokens.bearer(tokens.admin(
                fixtures.getAdminUserId(), fixtures.getSiteId(), fixtures.getSiteCode()));
    }

    // ── ROBOT-015 Free Drive 활성화 ───────────────────────────────────────────

    @Test
    void rOBOT_015_enable_free_drive_on_idle_succeeds() {
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/robots/" + fixtures.getRobotId() + "/free-drive/enable",
                HttpMethod.POST,
                HttpHelper.postIdem(adminToken,
                        Map.of("confirmText", "ENABLE_FREE_DRIVE"),
                        UUID.randomUUID().toString()),
                new ParameterizedTypeReference<>() {});

        assertThat(res.getStatusCode().is2xxSuccessful()).isTrue();

        Boolean active = jdbcTemplate.queryForObject(
                "SELECT free_drive_active FROM robot_status WHERE robot_id = ?",
                Boolean.class, fixtures.getRobotId());
        assertThat(active).isTrue();
    }

    @Test
    void rOBOT_015_enable_with_timeout_sets_expires_at() {
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/robots/" + fixtures.getRobotId() + "/free-drive/enable",
                HttpMethod.POST,
                HttpHelper.postIdem(adminToken,
                        Map.of("confirmText", "ENABLE_FREE_DRIVE", "timeoutSeconds", 300),
                        UUID.randomUUID().toString()),
                new ParameterizedTypeReference<>() {});

        assertThat(res.getStatusCode().is2xxSuccessful()).isTrue();

        Object expiresAt = jdbcTemplate.queryForObject(
                "SELECT free_drive_expires_at FROM robot_status WHERE robot_id = ?",
                Object.class, fixtures.getRobotId());
        assertThat(expiresAt).isNotNull();
    }

    // ── ROBOT-016 Free Drive 비활성화 ─────────────────────────────────────────

    @Test
    void rOBOT_016_disable_free_drive_after_enable_succeeds() {
        // 먼저 활성화
        restTemplate.exchange(
                baseUrl() + "/robots/" + fixtures.getRobotId() + "/free-drive/enable",
                HttpMethod.POST,
                HttpHelper.postIdem(adminToken,
                        Map.of("confirmText", "ENABLE_FREE_DRIVE"),
                        UUID.randomUUID().toString()),
                new ParameterizedTypeReference<Map<String, Object>>() {});

        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/robots/" + fixtures.getRobotId() + "/free-drive/disable",
                HttpMethod.POST,
                HttpHelper.postIdem(adminToken, Map.of(), UUID.randomUUID().toString()),
                new ParameterizedTypeReference<>() {});

        assertThat(res.getStatusCode().is2xxSuccessful()).isTrue();

        Boolean active = jdbcTemplate.queryForObject(
                "SELECT free_drive_active FROM robot_status WHERE robot_id = ?",
                Boolean.class, fixtures.getRobotId());
        assertThat(active).isFalse();
    }

    @Test
    void rOBOT_016_disable_blocks_subsequent_command() {
        // Free Drive 활성화 후 비활성화 → 이후 ROBOT-004 명령 정상 수행 가능 검증
        restTemplate.exchange(
                baseUrl() + "/robots/" + fixtures.getRobotId() + "/free-drive/enable",
                HttpMethod.POST,
                HttpHelper.postIdem(adminToken,
                        Map.of("confirmText", "ENABLE_FREE_DRIVE"),
                        UUID.randomUUID().toString()),
                new ParameterizedTypeReference<Map<String, Object>>() {});

        restTemplate.exchange(
                baseUrl() + "/robots/" + fixtures.getRobotId() + "/free-drive/disable",
                HttpMethod.POST,
                HttpHelper.postIdem(adminToken, Map.of(), UUID.randomUUID().toString()),
                new ParameterizedTypeReference<Map<String, Object>>() {});

        // Free Drive 해제 후 START 명령 성공해야 함 (ROBOT_010 에러 없음)
        ResponseEntity<Map<String, Object>> cmd = restTemplate.exchange(
                baseUrl() + "/robots/" + fixtures.getRobotId() + "/commands",
                HttpMethod.POST,
                HttpHelper.postIdem(adminToken,
                        Map.of("commandType", "START"),
                        UUID.randomUUID().toString()),
                new ParameterizedTypeReference<>() {});

        assertThat(cmd.getStatusCode().is2xxSuccessful()).isTrue();
    }

    // ── ROBOT-017 Free Drive 상태 조회 ────────────────────────────────────────

    @Test
    void rOBOT_017_get_free_drive_status_when_inactive() {
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/robots/" + fixtures.getRobotId() + "/free-drive",
                HttpMethod.GET,
                HttpHelper.get(adminToken),
                new ParameterizedTypeReference<>() {});

        assertThat(res.getStatusCode().is2xxSuccessful()).isTrue();
        @SuppressWarnings("unchecked")
        Map<String, Object> data = (Map<String, Object>) res.getBody().get("data");
        assertThat(data.get("freeDriveActive")).isEqualTo(false);
    }

    @Test
    void rOBOT_017_get_free_drive_status_when_active() {
        restTemplate.exchange(
                baseUrl() + "/robots/" + fixtures.getRobotId() + "/free-drive/enable",
                HttpMethod.POST,
                HttpHelper.postIdem(adminToken,
                        Map.of("confirmText", "ENABLE_FREE_DRIVE"),
                        UUID.randomUUID().toString()),
                new ParameterizedTypeReference<Map<String, Object>>() {});

        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/robots/" + fixtures.getRobotId() + "/free-drive",
                HttpMethod.GET,
                HttpHelper.get(adminToken),
                new ParameterizedTypeReference<>() {});

        assertThat(res.getStatusCode().is2xxSuccessful()).isTrue();
        @SuppressWarnings("unchecked")
        Map<String, Object> data = (Map<String, Object>) res.getBody().get("data");
        assertThat(data.get("freeDriveActive")).isEqualTo(true);
    }
}
