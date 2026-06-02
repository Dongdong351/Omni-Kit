package com.omnikit.auth.repository;

import com.omnikit.auth.entity.UserGroup;
import java.util.List;
import java.util.UUID;
import org.springframework.data.jpa.repository.JpaRepository;

public interface UserGroupRepository extends JpaRepository<UserGroup, UserGroup.UserGroupId> {

    List<UserGroup> findAllByUserId(UUID userId);

    List<UserGroup> findAllByUserIdIn(java.util.Collection<UUID> userIds);

    List<UserGroup> findAllByGroupId(Long groupId);

    void deleteAllByUserId(UUID userId);

    boolean existsByUserIdAndGroupId(UUID userId, Long groupId);

    boolean existsByGroupId(Long groupId);
}
