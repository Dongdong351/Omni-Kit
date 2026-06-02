package com.omnikit.robot.entity;

import jakarta.persistence.*;
import java.time.OffsetDateTime;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;
import org.hibernate.annotations.UpdateTimestamp;

/**
 * 등록된 실제 로봇 (SQL {@code robot}, omni-kit.sql §4 도메인 4).
 *
 * <p>{@code group_id} NULL 허용(정책 RG-1, 2026-05-11) — 사이트 풀(그룹 미배정) 허용.
 * 권한 검증은 어플리케이션 레이어에서 {@code user_group} vs {@code robot.group_id} 매핑으로 수행.
 *
 * <p>soft-delete {@code deleted_at}. {@code uq_robot_serial_active}는 활성 serial 글로벌 UNIQUE.
 * SIMULATED 로봇은 {@code serial_number} prefix {@code 'SIM-'} + {@code mqtt_topic IS NULL}로 식별.
 */
@Entity
@Table(name = "robot")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class Robot {

    @Id
    @Column(name = "robot_id")
    private Long robotId;

    /** NULL 허용 — 사이트 풀(그룹 미배정). */
    @Column(name = "group_id")
    private Long groupId;

    @Column(name = "robot_model_id", nullable = false)
    private Long robotModelId;

    @Column(name = "serial_number", nullable = false)
    private String serialNumber;

    @Column(nullable = false)
    private String name;

    @Column(name = "mqtt_topic")
    private String mqttTopic;

    @Column(name = "firmware_version")
    private String firmwareVersion;

    @Column(name = "installed_at")
    private OffsetDateTime installedAt;

    @Column(name = "last_maintenance_at")
    private OffsetDateTime lastMaintenanceAt;

    @Column(name = "created_at", nullable = false, updatable = false)
    private OffsetDateTime createdAt;

    @UpdateTimestamp
    @Column(name = "updated_at")
    private OffsetDateTime updatedAt;

    @Column(name = "deleted_at")
    private OffsetDateTime deletedAt;

    public boolean isDeleted() {
        return this.deletedAt != null;
    }

    /** SIMULATED 어댑터 식별 (정책 P-ROB-02). */
    public boolean isSimulated() {
        return this.serialNumber != null && this.serialNumber.startsWith("SIM-");
    }

    /** ROBOT-008: 일반 사용자 표시명 변경. 다른 메타는 admin 전용 ROBOT-011 에서 처리. */
    public void rename(String name) {
        if (name == null || name.isBlank()) {
            throw new IllegalArgumentException("name must not be blank");
        }
        this.name = name;
    }

    /** ROBOT-009 admin soft delete. 실행 이력 보존을 위해 hard delete 금지. */
    public void softDelete(OffsetDateTime at) {
        this.deletedAt = at;
    }

    /** ROBOT-011 admin master 수정 (PATCH-like — null 인 필드는 미변경). */
    public void updateAdminMeta(Long groupId, Long robotModelId, String serialNumber, String name,
                                String mqttTopic, String firmwareVersion,
                                OffsetDateTime installedAt, OffsetDateTime lastMaintenanceAt) {
        if (groupId != null) this.groupId = groupId;
        if (robotModelId != null) this.robotModelId = robotModelId;
        if (serialNumber != null) this.serialNumber = serialNumber;
        if (name != null && !name.isBlank()) this.name = name;
        if (mqttTopic != null) this.mqttTopic = mqttTopic;
        if (firmwareVersion != null) this.firmwareVersion = firmwareVersion;
        if (installedAt != null) this.installedAt = installedAt;
        if (lastMaintenanceAt != null) this.lastMaintenanceAt = lastMaintenanceAt;
    }

    /** Admin 등록 시점 풀 빌더 (ROBOT-010/014). */
    public static Robot newRegistration(long robotId, Long groupId, long robotModelId, String serialNumber,
                                        String name, String mqttTopic, String firmwareVersion,
                                        OffsetDateTime installedAt, OffsetDateTime lastMaintenanceAt) {
        Robot r = new Robot();
        r.robotId = robotId;
        r.groupId = groupId;
        r.robotModelId = robotModelId;
        r.serialNumber = serialNumber;
        r.name = name;
        r.mqttTopic = mqttTopic;
        r.firmwareVersion = firmwareVersion;
        r.installedAt = installedAt;
        r.lastMaintenanceAt = lastMaintenanceAt;
        r.createdAt = OffsetDateTime.now();
        return r;
    }
}
