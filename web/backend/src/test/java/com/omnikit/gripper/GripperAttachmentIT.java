package com.omnikit.gripper;

import static org.assertj.core.api.Assertions.assertThat;

import com.omnikit.support.AbstractIntegrationTest;
import com.omnikit.support.HttpHelper;
import java.math.BigDecimal;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.core.ParameterizedTypeReference;
import org.springframework.http.HttpMethod;
import org.springframework.http.ResponseEntity;

/**
 * GRIPPER-007 그리퍼 부착 / GRIPPER-008 그리퍼 탈착 / ROBOT-005 그리퍼 명령 통합 테스트.
 *
 * <p>부착·탈착은 모두 로봇이 MAINTENANCE 상태일 때만 허용된다.
 * 매 테스트 직전 cleanup.sql 로 데이터가 초기화되므로 테스트 간 격리가 보장된다.
 */
class GripperAttachmentIT extends AbstractIntegrationTest {

    private String adminToken;
    private String operatorToken;

    @BeforeEach
    void setup() {
        fixtures.seedBasic();
        adminToken = tokens.bearer(tokens.admin(
                fixtures.getAdminUserId(), fixtures.getSiteId(), fixtures.getSiteCode()));
        operatorToken = tokens.bearer(tokens.operator(
                fixtures.getOperatorUserId(), fixtures.getSiteId(), fixtures.getSiteCode(),
                List.of(fixtures.getGroupId())));
    }

    // ── GRIPPER-007 부착 ──────────────────────────────────────────────────────

    @Test
    void gRIPPER_007_attach_from_maintenance_succeeds() {
        enterMaintenance(fixtures.getRobotId());

        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/robots/" + fixtures.getRobotId() + "/gripper-attach",
                HttpMethod.POST,
                HttpHelper.postIdem(adminToken,
                        Map.of("gripperId", fixtures.getGripperId(), "confirmText", "ATTACH_GRIPPER"),
                        UUID.randomUUID().toString()),
                new ParameterizedTypeReference<>() {});

        assertThat(res.getStatusCode().is2xxSuccessful()).isTrue();

        Long assignmentId = jdbcTemplate.queryForObject(
                "SELECT robot_gripper_assignment_id FROM robot_status WHERE robot_id = ?",
                Long.class, fixtures.getRobotId());
        assertThat(assignmentId).isNotNull();

        Integer eventCount = jdbcTemplate.queryForObject(
                "SELECT count(*) FROM robot_gripper_assignment WHERE robot_id = ? AND work_type = true",
                Integer.class, fixtures.getRobotId());
        assertThat(eventCount).isEqualTo(1);
    }

    @Test
    void gRIPPER_007_operator_in_group_can_attach() {
        enterMaintenance(fixtures.getRobotId());

        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/robots/" + fixtures.getRobotId() + "/gripper-attach",
                HttpMethod.POST,
                HttpHelper.postIdem(operatorToken,
                        Map.of("gripperId", fixtures.getGripperId(), "confirmText", "ATTACH_GRIPPER"),
                        UUID.randomUUID().toString()),
                new ParameterizedTypeReference<>() {});

        assertThat(res.getStatusCode().is2xxSuccessful()).isTrue();
    }

    @Test
    void gRIPPER_007_robot_not_in_maintenance_returns_ROBOT_002() {
        // seedBasic 기본 상태: IDLE
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/robots/" + fixtures.getRobotId() + "/gripper-attach",
                HttpMethod.POST,
                HttpHelper.postIdem(adminToken,
                        Map.of("gripperId", fixtures.getGripperId(), "confirmText", "ATTACH_GRIPPER"),
                        UUID.randomUUID().toString()),
                new ParameterizedTypeReference<>() {});

        assertThat(res.getStatusCode().value()).isEqualTo(409);
        assertThat(errorCode(res)).isEqualTo("ROBOT_002");
    }

    @Test
    void gRIPPER_007_already_attached_returns_GRIPPER_004() {
        enterMaintenance(fixtures.getRobotId());

        String key1 = UUID.randomUUID().toString();
        restTemplate.exchange(
                baseUrl() + "/robots/" + fixtures.getRobotId() + "/gripper-attach",
                HttpMethod.POST,
                HttpHelper.postIdem(adminToken,
                        Map.of("gripperId", fixtures.getGripperId(), "confirmText", "ATTACH_GRIPPER"),
                        key1),
                new ParameterizedTypeReference<Map<String, Object>>() {});

        // 같은 로봇에 두 번째 부착 시도 (다른 idempotency key)
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/robots/" + fixtures.getRobotId() + "/gripper-attach",
                HttpMethod.POST,
                HttpHelper.postIdem(adminToken,
                        Map.of("gripperId", fixtures.getGripperId(), "confirmText", "ATTACH_GRIPPER"),
                        UUID.randomUUID().toString()),
                new ParameterizedTypeReference<>() {});

        assertThat(res.getStatusCode().value()).isEqualTo(409);
        assertThat(errorCode(res)).isEqualTo("GRIPPER_004");
    }

    @Test
    void gRIPPER_007_gripper_occupied_by_other_robot_returns_GRIPPER_005() {
        // 두 번째 로봇 생성 + 그리퍼 부착
        long robot2Id = fixtures.seedRobot("로봇 2호기", "UR-002", fixtures.getGroupId());
        enterMaintenance(robot2Id);
        restTemplate.exchange(
                baseUrl() + "/robots/" + robot2Id + "/gripper-attach",
                HttpMethod.POST,
                HttpHelper.postIdem(adminToken,
                        Map.of("gripperId", fixtures.getGripperId(), "confirmText", "ATTACH_GRIPPER"),
                        UUID.randomUUID().toString()),
                new ParameterizedTypeReference<Map<String, Object>>() {});

        // 로봇 1도 MAINTENANCE 진입 후 같은 그리퍼 부착 시도
        enterMaintenance(fixtures.getRobotId());
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/robots/" + fixtures.getRobotId() + "/gripper-attach",
                HttpMethod.POST,
                HttpHelper.postIdem(adminToken,
                        Map.of("gripperId", fixtures.getGripperId(), "confirmText", "ATTACH_GRIPPER"),
                        UUID.randomUUID().toString()),
                new ParameterizedTypeReference<>() {});

        assertThat(res.getStatusCode().value()).isEqualTo(409);
        assertThat(errorCode(res)).isEqualTo("GRIPPER_005");
    }

    @Test
    void gRIPPER_007_unknown_gripper_returns_GRIPPER_001() {
        enterMaintenance(fixtures.getRobotId());

        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/robots/" + fixtures.getRobotId() + "/gripper-attach",
                HttpMethod.POST,
                HttpHelper.postIdem(adminToken,
                        Map.of("gripperId", 99999999L, "confirmText", "ATTACH_GRIPPER"),
                        UUID.randomUUID().toString()),
                new ParameterizedTypeReference<>() {});

        assertThat(res.getStatusCode().value()).isEqualTo(404);
        assertThat(errorCode(res)).isEqualTo("GRIPPER_001");
    }

    @Test
    void gRIPPER_007_idempotency_replay_does_not_duplicate_assignment() {
        enterMaintenance(fixtures.getRobotId());

        String key = UUID.randomUUID().toString();
        restTemplate.exchange(
                baseUrl() + "/robots/" + fixtures.getRobotId() + "/gripper-attach",
                HttpMethod.POST,
                HttpHelper.postIdem(adminToken,
                        Map.of("gripperId", fixtures.getGripperId(), "confirmText", "ATTACH_GRIPPER"),
                        key),
                new ParameterizedTypeReference<Map<String, Object>>() {});

        // 같은 key 재시도
        restTemplate.exchange(
                baseUrl() + "/robots/" + fixtures.getRobotId() + "/gripper-attach",
                HttpMethod.POST,
                HttpHelper.postIdem(adminToken,
                        Map.of("gripperId", fixtures.getGripperId(), "confirmText", "ATTACH_GRIPPER"),
                        key),
                new ParameterizedTypeReference<Map<String, Object>>() {});

        Integer eventCount = jdbcTemplate.queryForObject(
                "SELECT count(*) FROM robot_gripper_assignment WHERE robot_id = ? AND work_type = true",
                Integer.class, fixtures.getRobotId());
        assertThat(eventCount).isEqualTo(1);
    }

    // ── GRIPPER-008 탈착 ──────────────────────────────────────────────────────

    @Test
    void gRIPPER_008_detach_after_attach_succeeds() {
        enterMaintenance(fixtures.getRobotId());

        restTemplate.exchange(
                baseUrl() + "/robots/" + fixtures.getRobotId() + "/gripper-attach",
                HttpMethod.POST,
                HttpHelper.postIdem(adminToken,
                        Map.of("gripperId", fixtures.getGripperId(), "confirmText", "ATTACH_GRIPPER"),
                        UUID.randomUUID().toString()),
                new ParameterizedTypeReference<Map<String, Object>>() {});

        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/robots/" + fixtures.getRobotId() + "/gripper-detach",
                HttpMethod.POST,
                HttpHelper.postIdem(adminToken,
                        Map.of("confirmText", "DETACH_GRIPPER"),
                        UUID.randomUUID().toString()),
                new ParameterizedTypeReference<>() {});

        assertThat(res.getStatusCode().is2xxSuccessful()).isTrue();

        // robot_status.robot_gripper_assignment_id = NULL 확인
        Long assignmentId = jdbcTemplate.queryForObject(
                "SELECT robot_gripper_assignment_id FROM robot_status WHERE robot_id = ?",
                Long.class, fixtures.getRobotId());
        assertThat(assignmentId).isNull();

        // 탈착 이벤트 (work_type = false) INSERT 확인
        Integer detachCount = jdbcTemplate.queryForObject(
                "SELECT count(*) FROM robot_gripper_assignment WHERE robot_id = ? AND work_type = false",
                Integer.class, fixtures.getRobotId());
        assertThat(detachCount).isEqualTo(1);
    }

    @Test
    void gRIPPER_008_detach_not_attached_returns_ROBOT_013() {
        enterMaintenance(fixtures.getRobotId());

        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/robots/" + fixtures.getRobotId() + "/gripper-detach",
                HttpMethod.POST,
                HttpHelper.postIdem(adminToken,
                        Map.of("confirmText", "DETACH_GRIPPER"),
                        UUID.randomUUID().toString()),
                new ParameterizedTypeReference<>() {});

        assertThat(res.getStatusCode().value()).isEqualTo(409);
        assertThat(errorCode(res)).isEqualTo("ROBOT_013");
    }

    @Test
    void gRIPPER_008_robot_not_in_maintenance_returns_ROBOT_002() {
        // IDLE 상태에서 탈착 시도
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/robots/" + fixtures.getRobotId() + "/gripper-detach",
                HttpMethod.POST,
                HttpHelper.postIdem(adminToken,
                        Map.of("confirmText", "DETACH_GRIPPER"),
                        UUID.randomUUID().toString()),
                new ParameterizedTypeReference<>() {});

        assertThat(res.getStatusCode().value()).isEqualTo(409);
        assertThat(errorCode(res)).isEqualTo("ROBOT_002");
    }

    @Test
    void gRIPPER_008_full_lifecycle_attach_then_detach_then_reattach() {
        enterMaintenance(fixtures.getRobotId());

        // 1차 부착
        restTemplate.exchange(
                baseUrl() + "/robots/" + fixtures.getRobotId() + "/gripper-attach",
                HttpMethod.POST,
                HttpHelper.postIdem(adminToken,
                        Map.of("gripperId", fixtures.getGripperId(), "confirmText", "ATTACH_GRIPPER"),
                        UUID.randomUUID().toString()),
                new ParameterizedTypeReference<Map<String, Object>>() {});

        // 탈착
        restTemplate.exchange(
                baseUrl() + "/robots/" + fixtures.getRobotId() + "/gripper-detach",
                HttpMethod.POST,
                HttpHelper.postIdem(adminToken,
                        Map.of("confirmText", "DETACH_GRIPPER"),
                        UUID.randomUUID().toString()),
                new ParameterizedTypeReference<Map<String, Object>>() {});

        // 2차 부착 (그리퍼는 다시 free 상태)
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/robots/" + fixtures.getRobotId() + "/gripper-attach",
                HttpMethod.POST,
                HttpHelper.postIdem(adminToken,
                        Map.of("gripperId", fixtures.getGripperId(), "confirmText", "ATTACH_GRIPPER"),
                        UUID.randomUUID().toString()),
                new ParameterizedTypeReference<>() {});

        assertThat(res.getStatusCode().is2xxSuccessful()).isTrue();

        // 이벤트 로그: attach(1) + detach(1) + attach(1) = 3건
        Integer totalEvents = jdbcTemplate.queryForObject(
                "SELECT count(*) FROM robot_gripper_assignment WHERE robot_id = ?",
                Integer.class, fixtures.getRobotId());
        assertThat(totalEvents).isEqualTo(3);
    }

    // ── ROBOT-005 그리퍼 명령 ──────────────────────────────────────────────────

    @Test
    void rOBOT_005_gripper_command_without_attachment_returns_ROBOT_013() {
        fixtures.setRobotOperationStatus(fixtures.getRobotId(), "RUNNING");

        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/robots/" + fixtures.getRobotId() + "/gripper/commands",
                HttpMethod.POST,
                HttpHelper.postIdem(adminToken,
                        Map.of("width", BigDecimal.valueOf(50), "force", BigDecimal.valueOf(100),
                                "speed", BigDecimal.valueOf(100)),
                        UUID.randomUUID().toString()),
                new ParameterizedTypeReference<>() {});

        assertThat(res.getStatusCode().value()).isEqualTo(409);
        assertThat(errorCode(res)).isEqualTo("ROBOT_013");
    }

    // ── private helpers ───────────────────────────────────────────────────────

    private void enterMaintenance(long robotId) {
        restTemplate.exchange(
                baseUrl() + "/robots/" + robotId + "/maintenance/enter",
                HttpMethod.POST,
                HttpHelper.postIdem(adminToken,
                        Map.of("confirmText", "ENTER_MAINTENANCE", "reason", "그리퍼 교체"),
                        UUID.randomUUID().toString()),
                new ParameterizedTypeReference<Map<String, Object>>() {});
    }

    @SuppressWarnings("unchecked")
    private String errorCode(ResponseEntity<Map<String, Object>> res) {
        Map<String, Object> error = (Map<String, Object>) res.getBody().get("error");
        return (String) error.get("code");
    }
}
