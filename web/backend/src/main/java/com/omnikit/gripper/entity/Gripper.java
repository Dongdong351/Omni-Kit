package com.omnikit.gripper.entity;

import jakarta.persistence.*;
import java.time.OffsetDateTime;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;
import org.hibernate.annotations.UpdateTimestamp;

/**
 * 실제 그리퍼 (SQL {@code gripper}, omni-kit.sql §4 도메인 4).
 *
 * <p>{@code site_id} 직접 보유 (사이트 풀, robot 과 달리 group 우회 불필요).
 * 연결 상태는 본 테이블에 없고 {@link GripperStatus#connectionStatus} (BOOLEAN, 1:1) 단일 관리 (정책 변경 14).
 *
 * <p>SIMULATED 식별은 robot 과 동일하게 {@code serial_number} prefix {@code 'SIM-'} 관례.
 */
@Entity
@Table(name = "gripper")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class Gripper {

    @Id
    @Column(name = "gripper_id")
    private Long gripperId;

    @Column(name = "gripper_model_id", nullable = false)
    private Long gripperModelId;

    @Column(name = "site_id", nullable = false)
    private Long siteId;

    @Column(name = "serial_number", nullable = false)
    private String serialNumber;

    @Column(name = "firmware_version")
    private String firmwareVersion;

    @Column(name = "is_external_grip")
    private String isExternalGrip;

    @Column(name = "is_finger_inward")
    private String isFingerInward;

    @Column(name = "registered_at")
    private OffsetDateTime registeredAt;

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

    /** SIMULATED 식별 (정책 P-ROB-02 — SQL 컬럼 부재, serial prefix 로 판별). */
    public boolean isSimulated() {
        return this.serialNumber != null && this.serialNumber.startsWith("SIM-");
    }

    /** GRIPPER-003 / GRIPPER-006 admin 등록. */
    public static Gripper newRegistration(long gripperId, long gripperModelId, long siteId, String serialNumber,
                                          String firmwareVersion, String isExternalGrip, String isFingerInward,
                                          OffsetDateTime registeredAt) {
        Gripper g = new Gripper();
        g.gripperId = gripperId;
        g.gripperModelId = gripperModelId;
        g.siteId = siteId;
        g.serialNumber = serialNumber;
        g.firmwareVersion = firmwareVersion;
        g.isExternalGrip = isExternalGrip;
        g.isFingerInward = isFingerInward;
        g.registeredAt = registeredAt != null ? registeredAt : OffsetDateTime.now();
        g.createdAt = OffsetDateTime.now();
        return g;
    }

    /** GRIPPER-004 PATCH-like — null 필드는 미변경. gripperModelId/siteId 불변. */
    public void updateMeta(String serialNumber, String firmwareVersion, String isExternalGrip, String isFingerInward) {
        if (serialNumber != null && !serialNumber.isBlank()) this.serialNumber = serialNumber;
        if (firmwareVersion != null) this.firmwareVersion = firmwareVersion;
        if (isExternalGrip != null) this.isExternalGrip = isExternalGrip;
        if (isFingerInward != null) this.isFingerInward = isFingerInward;
    }

    /** GRIPPER-005 soft delete. */
    public void softDelete(OffsetDateTime at) {
        this.deletedAt = at;
    }
}
