package com.omnikit.support;

import com.omnikit.common.id.IdGenerator;
import java.time.OffsetDateTime;
import java.util.UUID;
import lombok.Getter;
import lombok.RequiredArgsConstructor;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

/** 테스트 시드 — JdbcTemplate 네이티브 INSERT. */
@Component
@RequiredArgsConstructor
public class TestFixtures {

    private final JdbcTemplate jdbcTemplate;

    @Getter private Long siteId;
    @Getter private String siteCode;
    @Getter private Long groupId;
    @Getter private Long robotModelId;
    @Getter private Long gripperModelId;
    @Getter private Long robotId;
    @Getter private Long gripperId;
    @Getter private Long sourceWaypointId;
    @Getter private Long homeWaypointId;
    @Getter private Long targetWaypointId;
    @Getter private UUID adminUserId;
    @Getter private UUID managerUserId;
    @Getter private UUID operatorUserId;
    @Getter private UUID outsiderUserId;

    public void reset() {
        siteId = null;
        siteCode = null;
        groupId = null;
        robotModelId = null;
        gripperModelId = null;
        robotId = null;
        gripperId = null;
        sourceWaypointId = null;
        homeWaypointId = null;
        targetWaypointId = null;
        adminUserId = null;
        managerUserId = null;
        operatorUserId = null;
        outsiderUserId = null;
    }

    @Transactional(propagation = Propagation.REQUIRES_NEW)
    public void seedBasic() {
        seedSite("FACTORY01", "포장 공장");
        seedGroup("포장팀 A");
        seedUsers();
        seedDefaultWaypoints();
        seedRobotModel("Universal Robots", "UR5e");
        seedGripperModel("Robotiq", "2F-85");
        seedRobot("로봇 1호기", "UR-001", groupId);
        seedGripper("RBQ-2F85-0001", true);
    }

    public Long seedSite(String code, String name) {
        siteId = IdGenerator.nextId();
        siteCode = code;
        jdbcTemplate.update(
                "INSERT INTO site (site_id, site_code, name, address, contact_number) VALUES (?, ?, ?, ?, ?)",
                siteId, code, name, "서울시 강남구", "02-1234-5678");
        return siteId;
    }

    public Long seedGroup(String name) {
        groupId = IdGenerator.nextId();
        jdbcTemplate.update(
                "INSERT INTO \"group\" (group_id, site_id, name, description) VALUES (?, ?, ?, ?)",
                groupId, siteId, name, "테스트 그룹");
        return groupId;
    }

    public void seedUsers() {
        adminUserId = insertUser("1001", "관리자", "admin");
        managerUserId = insertUser("2001", "매니저", "manager");
        operatorUserId = insertUser("3001", "오퍼레이터", "operator");
        outsiderUserId = insertUser("9999", "외부인", "operator");

        jdbcTemplate.update("INSERT INTO user_group (user_id, group_id) VALUES (?, ?)", managerUserId, groupId);
        jdbcTemplate.update("INSERT INTO user_group (user_id, group_id) VALUES (?, ?)", operatorUserId, groupId);
    }

    public UUID insertUser(String employeeNumber, String name, String authority) {
        UUID userId = UUID.randomUUID();
        jdbcTemplate.update(
                "INSERT INTO \"user\" (user_id, site_id, employee_number, name, password_hash, authority, status) "
                        + "VALUES (?, ?, ?, ?, ?, ?, ?)",
                userId, siteId, employeeNumber, name, "$2a$04$placeholder", authority, "ACTIVE");
        return userId;
    }

    public void seedDefaultWaypoints() {
        sourceWaypointId = seedWaypoint("픽업 위치", 120, 40, 80);
        homeWaypointId = seedWaypoint("홈 자세", 0, 0, 200);
        targetWaypointId = seedWaypoint("배치 위치", 220, 80, 70);
    }

    public Long seedWaypoint(String name, double x, double y, double z) {
        long id = IdGenerator.nextId();
        jdbcTemplate.update(
                "INSERT INTO waypoint (waypoint_id, site_id, name, pos_x, pos_y, pos_z, rot_x, rot_y, rot_z, created_by) "
                        + "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                id, siteId, name, x, y, z, 0.0, 180.0, 0.0, adminUserId);
        return id;
    }

    public Long seedRobotModel(String manufacturer, String modelName) {
        robotModelId = IdGenerator.nextId();
        jdbcTemplate.update(
                "INSERT INTO robot_model (robot_model_id, manufacturer, model_name, payload_kg, weight_kg, "
                        + "max_tcp_speed_mm_s, max_tcp_acceleration_mm_s2, model_3d_path) "
                        + "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                robotModelId, manufacturer, modelName, 5.0, 20.6, 1000.0, 2500.0, "/models/test.glb");
        return robotModelId;
    }

    public Long seedGripperModel(String manufacturer, String modelName) {
        gripperModelId = IdGenerator.nextId();
        jdbcTemplate.update(
                "INSERT INTO gripper_model (gripper_model_id, manufacturer, model_name, payload_force_fit_kg, "
                        + "stroke_mm, grip_force_min_n, grip_force_max_n, grip_speed_min_mm_s, grip_speed_max_mm_s, "
                        + "grip_width_ranges_json, weight_kg, mount_type) "
                        + "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?::jsonb, ?, ?)",
                gripperModelId, manufacturer, modelName, 5.0, 85, 20.0, 235.0, 20, 150,
                "{\"ranges\":[{\"min\":0,\"max\":85}]}", 0.9, "ISO-9409-1-50");
        return gripperModelId;
    }

    public Long seedRobot(String name, String serialNumber, Long groupIdOrNull) {
        long id = IdGenerator.nextId();
        if (robotId == null) robotId = id;
        jdbcTemplate.update(
                "INSERT INTO robot (robot_id, group_id, robot_model_id, serial_number, name) "
                        + "VALUES (?, ?, ?, ?, ?)",
                id, groupIdOrNull, robotModelId, serialNumber, name);
        jdbcTemplate.update(
                "INSERT INTO robot_status (robot_id, user_id, connection_status, operation_status, updated_at) "
                        + "VALUES (?, ?, ?, ?, ?)",
                id, adminUserId, true, "IDLE", OffsetDateTime.now());
        return id;
    }

    public Long seedGripper(String serialNumber, boolean connected) {
        long id = IdGenerator.nextId();
        if (gripperId == null) gripperId = id;
        jdbcTemplate.update(
                "INSERT INTO gripper (gripper_id, gripper_model_id, site_id, serial_number, is_external_grip, is_finger_inward) "
                        + "VALUES (?, ?, ?, ?, ?, ?)",
                id, gripperModelId, siteId, serialNumber, "INTERNAL", "INWARD");
        jdbcTemplate.update(
                "INSERT INTO gripper_status (gripper_id, connection_status, updated_at) VALUES (?, ?, ?)",
                id, connected, OffsetDateTime.now());
        return id;
    }

    public void setRobotOperationStatus(long robotId, String status) {
        jdbcTemplate.update(
                "UPDATE robot_status SET operation_status = ?, updated_at = ? WHERE robot_id = ?",
                status, OffsetDateTime.now(), robotId);
    }
}
