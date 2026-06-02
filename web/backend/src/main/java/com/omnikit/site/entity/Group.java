package com.omnikit.site.entity;

import jakarta.persistence.*;
import java.time.OffsetDateTime;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;
import org.hibernate.annotations.UpdateTimestamp;

/**
 * 그룹 ({@code "group"} 테이블 — PostgreSQL 예약어라 쌍따옴표 필수).
 */
@Entity
@Table(name = "\"group\"")
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class Group {

    @Id
    @Column(name = "group_id")
    private Long groupId;

    @Column(name = "site_id", nullable = false)
    private Long siteId;

    @Column(nullable = false)
    private String name;

    @Column(columnDefinition = "TEXT")
    private String description;

    @Column(name = "created_at", nullable = false, updatable = false)
    private OffsetDateTime createdAt;

    @UpdateTimestamp
    @Column(name = "updated_at")
    private OffsetDateTime updatedAt;

    public Group(Long groupId, Long siteId, String name, String description) {
        this.groupId = groupId;
        this.siteId = siteId;
        this.name = name;
        this.description = description;
        this.createdAt = OffsetDateTime.now();
        this.updatedAt = this.createdAt;
    }

    public void update(String name, String description, boolean updateDescription) {
        if (name != null) {
            this.name = name;
        }
        if (updateDescription) {
            this.description = description;
        }
    }
}
