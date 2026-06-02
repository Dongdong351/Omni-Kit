package com.omnikit.recipe.entity;

import jakarta.persistence.*;
import java.math.BigDecimal;
import java.time.OffsetDateTime;
import java.util.UUID;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;

/**
 * 작업 좌표 풀 — 단계가 도달해야 할 TCP 자세 한 점 (SQL {@code waypoint}, omni-kit.sql §5).
 *
 * <p>사이트 단위 풀로 저장되어 여러 step 이 동일 waypoint 를 재사용할 수 있다 (M:1).
 * 단계(Step)는 {@code waypoint_id} FK 로 참조하며 WAIT 등 위치 무관 단계는 FK NULL 허용.
 *
 * <p>좌표 단위: 위치 mm, 회전 도. 변환은 backend IK 가 실행 시점에 로봇 모델별 조인트 각도로 풀이.
 */
@Entity
@Table(name = "waypoint")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class Waypoint {

    @Id
    @Column(name = "waypoint_id")
    private Long waypointId;

    @Column(name = "site_id", nullable = false)
    private Long siteId;

    @Column(nullable = false)
    private String name;

    @Column(name = "pos_x", nullable = false, precision = 10, scale = 3)
    private BigDecimal posX;

    @Column(name = "pos_y", nullable = false, precision = 10, scale = 3)
    private BigDecimal posY;

    @Column(name = "pos_z", nullable = false, precision = 10, scale = 3)
    private BigDecimal posZ;

    @Column(name = "rot_x", nullable = false, precision = 10, scale = 3)
    private BigDecimal rotX;

    @Column(name = "rot_y", nullable = false, precision = 10, scale = 3)
    private BigDecimal rotY;

    @Column(name = "rot_z", nullable = false, precision = 10, scale = 3)
    private BigDecimal rotZ;

    @Column(name = "created_by", nullable = false, columnDefinition = "uuid")
    private UUID createdBy;

    @Column(name = "created_at", nullable = false, updatable = false)
    private OffsetDateTime createdAt;

    @Column(name = "deleted_at")
    private OffsetDateTime deletedAt;

    public boolean isDeleted() {
        return this.deletedAt != null;
    }

    public static Waypoint create(long waypointId, long siteId, String name,
                                   BigDecimal posX, BigDecimal posY, BigDecimal posZ,
                                   BigDecimal rotX, BigDecimal rotY, BigDecimal rotZ,
                                   UUID createdBy) {
        Waypoint w = new Waypoint();
        w.waypointId = waypointId;
        w.siteId = siteId;
        w.name = name;
        w.posX = posX;
        w.posY = posY;
        w.posZ = posZ;
        w.rotX = rotX;
        w.rotY = rotY;
        w.rotZ = rotZ;
        w.createdBy = createdBy;
        w.createdAt = OffsetDateTime.now();
        return w;
    }

    public void rename(String name) {
        if (name == null || name.isBlank()) {
            throw new IllegalArgumentException("name must not be blank");
        }
        this.name = name;
    }

    public void updatePose(BigDecimal posX, BigDecimal posY, BigDecimal posZ,
                            BigDecimal rotX, BigDecimal rotY, BigDecimal rotZ) {
        this.posX = posX;
        this.posY = posY;
        this.posZ = posZ;
        this.rotX = rotX;
        this.rotY = rotY;
        this.rotZ = rotZ;
    }

    public void softDelete(OffsetDateTime at) {
        this.deletedAt = at;
    }
}
