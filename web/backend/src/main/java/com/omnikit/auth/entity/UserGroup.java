package com.omnikit.auth.entity;

import jakarta.persistence.*;
import java.io.Serializable;
import java.time.OffsetDateTime;
import java.util.Objects;
import java.util.UUID;
import lombok.AccessLevel;
import lombok.Getter;
import lombok.NoArgsConstructor;
import org.hibernate.annotations.CreationTimestamp;

/**
 * 유저-그룹 매핑 (정책 user-D).
 * <ul>
 *   <li>{@code operator}: 최대 1행 (SITE_009 가드)</li>
 *   <li>{@code manager}: 다수 가능</li>
 *   <li>{@code admin}: 매핑 무관 (사이트 전체 권한)</li>
 * </ul>
 */
@Entity
@Table(name = "user_group")
@IdClass(UserGroup.UserGroupId.class)
@Getter
@NoArgsConstructor(access = AccessLevel.PROTECTED)
public class UserGroup {

    @Id
    @Column(name = "user_id", columnDefinition = "uuid")
    private UUID userId;

    @Id
    @Column(name = "group_id")
    private Long groupId;

    @CreationTimestamp
    @Column(name = "created_at", nullable = false, updatable = false)
    private OffsetDateTime createdAt;

    public UserGroup(UUID userId, Long groupId) {
        this.userId = userId;
        this.groupId = groupId;
    }

    public static class UserGroupId implements Serializable {
        private UUID userId;
        private Long groupId;

        public UserGroupId() {}

        public UserGroupId(UUID userId, Long groupId) {
            this.userId = userId;
            this.groupId = groupId;
        }

        @Override
        public boolean equals(Object o) {
            if (this == o) return true;
            if (!(o instanceof UserGroupId that)) return false;
            return Objects.equals(userId, that.userId) && Objects.equals(groupId, that.groupId);
        }

        @Override
        public int hashCode() {
            return Objects.hash(userId, groupId);
        }
    }
}
