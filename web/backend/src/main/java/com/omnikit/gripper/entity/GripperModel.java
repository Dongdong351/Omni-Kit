package com.omnikit.gripper.entity;

import jakarta.persistence.*;
import java.math.BigDecimal;
import java.time.OffsetDateTime;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;
import org.hibernate.annotations.JdbcTypeCode;
import org.hibernate.annotations.UpdateTimestamp;
import org.hibernate.type.SqlTypes;

/**
 * 그리퍼 모델 마스터 (SQL {@code gripper_model}, omni-kit.sql §4 도메인 4, 정책 변경 12).
 *
 * <p>BIGINT PK (UUID→BIGINT 정합화). soft-delete + 활성 (manufacturer, model_name) 글로벌 UNIQUE
 * (`uq_gripper_model_name_active`).
 *
 * <p>1차 MVP는 ROBOT-002/003 응답의 그리퍼 모델 표시 + ROBOT-005 명령 검증 한계 참조용. CRUD 는 GRIPPER-MODEL-001~005
 * (이지언 #5)에서 노출.
 */
@Entity
@Table(name = "gripper_model")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class GripperModel {

    @Id
    @Column(name = "gripper_model_id")
    private Long gripperModelId;

    @Column(nullable = false)
    private String manufacturer;

    @Column(name = "model_name", nullable = false)
    private String modelName;

    @Column(name = "payload_force_fit_kg", nullable = false, precision = 5, scale = 2)
    private BigDecimal payloadForceFitKg;

    @Column(name = "stroke_mm", nullable = false)
    private Integer strokeMm;

    @Column(name = "grip_force_min_n", nullable = false, precision = 8, scale = 2)
    private BigDecimal gripForceMinN;

    @Column(name = "grip_force_max_n", nullable = false, precision = 8, scale = 2)
    private BigDecimal gripForceMaxN;

    @Column(name = "grip_speed_min_mm_s", nullable = false)
    private Integer gripSpeedMinMmS;

    @Column(name = "grip_speed_max_mm_s", nullable = false)
    private Integer gripSpeedMaxMmS;

    @JdbcTypeCode(SqlTypes.JSON)
    @Column(name = "grip_width_ranges_json", nullable = false, columnDefinition = "jsonb")
    private String gripWidthRangesJson;

    @Column(name = "weight_kg", nullable = false, precision = 5, scale = 2)
    private BigDecimal weightKg;

    @Column(name = "mount_type", nullable = false)
    private String mountType;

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

    /** GRIPPER-MODEL-003 admin 카탈로그 등록. */
    public static GripperModel newRegistration(long gripperModelId, String manufacturer, String modelName,
                                               BigDecimal payloadForceFitKg, Integer strokeMm,
                                               BigDecimal gripForceMinN, BigDecimal gripForceMaxN,
                                               Integer gripSpeedMinMmS, Integer gripSpeedMaxMmS,
                                               String gripWidthRangesJson, BigDecimal weightKg, String mountType) {
        GripperModel m = new GripperModel();
        m.gripperModelId = gripperModelId;
        m.manufacturer = manufacturer;
        m.modelName = modelName;
        m.payloadForceFitKg = payloadForceFitKg;
        m.strokeMm = strokeMm;
        m.gripForceMinN = gripForceMinN;
        m.gripForceMaxN = gripForceMaxN;
        m.gripSpeedMinMmS = gripSpeedMinMmS;
        m.gripSpeedMaxMmS = gripSpeedMaxMmS;
        m.gripWidthRangesJson = gripWidthRangesJson;
        m.weightKg = weightKg;
        m.mountType = mountType;
        m.createdAt = OffsetDateTime.now();
        return m;
    }

    /** GRIPPER-MODEL-004 PATCH-like — null 필드는 미변경. */
    public void updateMeta(String manufacturer, String modelName, BigDecimal payloadForceFitKg, Integer strokeMm,
                           BigDecimal gripForceMinN, BigDecimal gripForceMaxN,
                           Integer gripSpeedMinMmS, Integer gripSpeedMaxMmS,
                           String gripWidthRangesJson, BigDecimal weightKg, String mountType) {
        if (manufacturer != null && !manufacturer.isBlank()) this.manufacturer = manufacturer;
        if (modelName != null && !modelName.isBlank()) this.modelName = modelName;
        if (payloadForceFitKg != null) this.payloadForceFitKg = payloadForceFitKg;
        if (strokeMm != null) this.strokeMm = strokeMm;
        if (gripForceMinN != null) this.gripForceMinN = gripForceMinN;
        if (gripForceMaxN != null) this.gripForceMaxN = gripForceMaxN;
        if (gripSpeedMinMmS != null) this.gripSpeedMinMmS = gripSpeedMinMmS;
        if (gripSpeedMaxMmS != null) this.gripSpeedMaxMmS = gripSpeedMaxMmS;
        if (gripWidthRangesJson != null) this.gripWidthRangesJson = gripWidthRangesJson;
        if (weightKg != null) this.weightKg = weightKg;
        if (mountType != null && !mountType.isBlank()) this.mountType = mountType;
    }

    /** GRIPPER-MODEL-005 soft delete. */
    public void softDelete(OffsetDateTime at) {
        this.deletedAt = at;
    }
}
