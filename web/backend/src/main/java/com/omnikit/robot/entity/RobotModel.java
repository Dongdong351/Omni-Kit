package com.omnikit.robot.entity;

import jakarta.persistence.*;
import java.math.BigDecimal;
import java.time.OffsetDateTime;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;
import org.hibernate.annotations.UpdateTimestamp;

/**
 * 로봇 기종 마스터 (SQL {@code robot_model}, omni-kit.sql §4 도메인 4).
 *
 * <p>soft-delete: {@code deleted_at} NOT NULL이면 비활성. {@code uq_robot_model_name_active} 부분 인덱스로
 * 활성 (manufacturer, model_name) 글로벌 UNIQUE 보장 (정책 변경 13).
 *
 * <p>1차 MVP는 ROBOT-001/002/003 응답의 {@code model.{manufacturer,modelName}} 표시용으로 사용.
 * MODEL-001~005 마스터 CRUD는 5번 작업 분담에서 노출.
 */
@Entity
@Table(name = "robot_model")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class RobotModel {

    @Id
    @Column(name = "robot_model_id")
    private Long robotModelId;

    @Column(nullable = false)
    private String manufacturer;

    @Column(name = "model_name", nullable = false)
    private String modelName;

    @Column(name = "payload_kg", nullable = false, precision = 5, scale = 2)
    private BigDecimal payloadKg;

    @Column(name = "weight_kg", nullable = false, precision = 5, scale = 2)
    private BigDecimal weightKg;

    @Column(name = "max_tcp_speed_mm_s", nullable = false, precision = 10, scale = 3)
    private BigDecimal maxTcpSpeedMmS;

    @Column(name = "max_tcp_acceleration_mm_s2", nullable = false, precision = 10, scale = 3)
    private BigDecimal maxTcpAccelerationMmS2;

    @Column(name = "model_3d_path", nullable = false)
    private String model3dPath;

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

    /** MODEL-003 admin 카탈로그 등록. */
    public static RobotModel newRegistration(long robotModelId, String manufacturer, String modelName,
                                             BigDecimal payloadKg, BigDecimal weightKg,
                                             BigDecimal maxTcpSpeedMmS, BigDecimal maxTcpAccelerationMmS2,
                                             String model3dPath) {
        RobotModel m = new RobotModel();
        m.robotModelId = robotModelId;
        m.manufacturer = manufacturer;
        m.modelName = modelName;
        m.payloadKg = payloadKg;
        m.weightKg = weightKg;
        m.maxTcpSpeedMmS = maxTcpSpeedMmS;
        m.maxTcpAccelerationMmS2 = maxTcpAccelerationMmS2;
        m.model3dPath = model3dPath;
        m.createdAt = OffsetDateTime.now();
        return m;
    }

    /** MODEL-004 admin PATCH-like 수정 — null 필드는 미변경. */
    public void updateMeta(String manufacturer, String modelName, BigDecimal payloadKg, BigDecimal weightKg,
                           BigDecimal maxTcpSpeedMmS, BigDecimal maxTcpAccelerationMmS2, String model3dPath) {
        if (manufacturer != null && !manufacturer.isBlank()) this.manufacturer = manufacturer;
        if (modelName != null && !modelName.isBlank()) this.modelName = modelName;
        if (payloadKg != null) this.payloadKg = payloadKg;
        if (weightKg != null) this.weightKg = weightKg;
        if (maxTcpSpeedMmS != null) this.maxTcpSpeedMmS = maxTcpSpeedMmS;
        if (maxTcpAccelerationMmS2 != null) this.maxTcpAccelerationMmS2 = maxTcpAccelerationMmS2;
        if (model3dPath != null && !model3dPath.isBlank()) this.model3dPath = model3dPath;
    }

    /** MODEL-005 soft delete. */
    public void softDelete(OffsetDateTime at) {
        this.deletedAt = at;
    }
}
