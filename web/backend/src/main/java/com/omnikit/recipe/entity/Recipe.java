package com.omnikit.recipe.entity;

import jakarta.persistence.*;
import java.time.OffsetDateTime;
import java.util.UUID;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;

/**
 * 레시피 (SQL {@code recipe}, omni-kit.sql §5).
 *
 * <p>{@code (site_id, name)} UNIQUE. 라이프사이클은 {@link RecipeStatus} 로 표현 — 별도 deleted_at 컬럼 없음
 * (JOB-005 는 status='ARCHIVED' 로 비활성화).
 *
 * <p>{@code copy_from} 은 자기 참조 — JOB-004 편집은 원본을 유지하고 새 레시피를 생성한다.
 */
@Entity
@Table(name = "recipe")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class Recipe {

    @Id
    @Column(name = "recipe_id")
    private Long recipeId;

    @Column(name = "site_id", nullable = false)
    private Long siteId;

    @Column(nullable = false)
    private String name;

    @Column(columnDefinition = "TEXT")
    private String description;

    @Enumerated(EnumType.STRING)
    @Column(nullable = false, length = 20)
    private RecipeStatus status;

    @Column(nullable = false)
    private boolean smartskill;

    @Column(name = "recipe_type", nullable = false)
    private String recipeType;

    @Enumerated(EnumType.STRING)
    @Column(name = "motion_type", length = 20)
    private MotionType motionType;

    @Column(name = "approach_offset_z")
    private Integer approachOffsetZ;

    @Column(name = "grip_width")
    private Integer gripWidth;

    @Column(name = "release_width")
    private Integer releaseWidth;

    @Column(name = "grip_force")
    private Integer gripForce;

    @Column(name = "home")
    private Long home;

    @Column(name = "source")
    private Long source;

    @Column(name = "target", nullable = false)
    private Long target;

    @Column(name = "created_by", nullable = false, columnDefinition = "uuid")
    private UUID createdBy;

    @Column(name = "copy_from")
    private Long copyFrom;

    @Column(name = "created_at", nullable = false, updatable = false)
    private OffsetDateTime createdAt;

    public boolean isArchived() {
        return this.status == RecipeStatus.ARCHIVED;
    }

    /** JOB-002 신규 생성 (DRAFT). */
    public static Recipe newDraft(long recipeId, Long siteId, String name, String description,
                                  boolean smartskill, String recipeType, MotionType motionType,
                                  Integer approachOffsetZ, Integer gripWidth, Integer releaseWidth,
                                  Integer gripForce, Long home, Long source, Long target,
                                  UUID createdBy, Long copyFrom) {
        Recipe r = new Recipe();
        r.recipeId = recipeId;
        r.siteId = siteId;
        r.name = name;
        r.description = description;
        r.status = RecipeStatus.DRAFT;
        r.smartskill = smartskill;
        r.applyDefinition(recipeType, motionType, approachOffsetZ, gripWidth, releaseWidth,
                gripForce, home, source, target);
        r.createdBy = createdBy;
        r.copyFrom = copyFrom;
        r.createdAt = OffsetDateTime.now();
        return r;
    }

    /** 레시피 이름/설명 갱신. 일반 편집 API 는 원본을 직접 수정하지 않고 수정본을 생성한다. */
    public void rename(String name, String description, Boolean smartskill) {
        if (name != null && !name.isBlank()) this.name = name;
        if (description != null) this.description = description;
        if (smartskill != null) this.smartskill = smartskill;
    }

    public void applyDefinition(String recipeType, MotionType motionType, Integer approachOffsetZ,
                                Integer gripWidth, Integer releaseWidth, Integer gripForce,
                                Long home, Long source, Long target) {
        this.recipeType = recipeType;
        this.motionType = motionType;
        this.approachOffsetZ = approachOffsetZ;
        this.gripWidth = gripWidth;
        this.releaseWidth = releaseWidth;
        this.gripForce = gripForce;
        this.home = home;
        this.source = source;
        this.target = target;
    }

    public void publish() {
        this.status = RecipeStatus.PUBLISHED;
    }

    /** JOB-005 비활성화. */
    public void archive() {
        this.status = RecipeStatus.ARCHIVED;
    }
}
