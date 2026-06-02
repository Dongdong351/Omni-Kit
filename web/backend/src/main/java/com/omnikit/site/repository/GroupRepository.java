package com.omnikit.site.repository;

import com.omnikit.site.entity.Group;
import java.util.Collection;
import java.util.List;
import java.util.Optional;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

public interface GroupRepository extends JpaRepository<Group, Long> {

    List<Group> findAllBySiteId(Long siteId);

    long countBySiteId(Long siteId);

    Optional<Group> findBySiteIdAndName(Long siteId, String name);

    Optional<Group> findByGroupIdAndSiteId(Long groupId, Long siteId);

    boolean existsBySiteIdAndName(Long siteId, String name);

    boolean existsBySiteIdAndNameAndGroupIdNot(Long siteId, String name, Long groupId);

    @Modifying
    @Query(value = "LOCK TABLE \"group\" IN EXCLUSIVE MODE", nativeQuery = true)
    void lockGroupTable();

    @Query(value = "SELECT COALESCE(MAX(group_id), 0) FROM \"group\"", nativeQuery = true)
    Long findMaxGroupId();

    @Query(value = """
            SELECT ug.group_id AS "groupId",
                   COALESCE(SUM(CASE WHEN u.authority = 'manager' AND u.status = 'ACTIVE' THEN 1 ELSE 0 END), 0) AS "managerCount",
                   COALESCE(SUM(CASE WHEN u.authority = 'operator' AND u.status = 'ACTIVE' THEN 1 ELSE 0 END), 0) AS "workerCount"
            FROM user_group ug
            JOIN "user" u ON u.user_id = ug.user_id
            WHERE ug.group_id IN (:groupIds)
            GROUP BY ug.group_id
            """, nativeQuery = true)
    List<GroupMemberCount> countActiveMembersByGroupIds(@Param("groupIds") Collection<Long> groupIds);

    @Query(value = """
            SELECT EXISTS (
                SELECT 1
                FROM robot
                WHERE group_id = :groupId
                  AND deleted_at IS NULL
            )
            """, nativeQuery = true)
    boolean existsActiveRobotReference(@Param("groupId") Long groupId);

    @Query(value = """
            SELECT EXISTS (
                SELECT 1
                FROM user_log
                WHERE group_id = :groupId
            )
            """, nativeQuery = true)
    boolean existsUserLogReference(@Param("groupId") Long groupId);

    interface GroupMemberCount {
        Long getGroupId();

        long getManagerCount();

        long getWorkerCount();
    }
}
