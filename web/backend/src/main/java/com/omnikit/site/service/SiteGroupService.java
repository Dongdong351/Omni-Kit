package com.omnikit.site.service;

import com.omnikit.auth.repository.UserGroupRepository;
import com.omnikit.auth.security.AuthPrincipal;
import com.omnikit.common.exception.DomainException;
import com.omnikit.common.exception.ErrorCode;
import com.omnikit.site.dto.CreateGroupRequest;
import com.omnikit.site.dto.DeleteGroupRequest;
import com.omnikit.site.dto.SiteGroupListResponse;
import com.omnikit.site.dto.SiteGroupResponse;
import com.omnikit.site.dto.UpdateGroupRequest;
import com.omnikit.site.entity.Group;
import com.omnikit.site.repository.GroupRepository;
import com.omnikit.site.repository.SiteRepository;
import java.util.Collection;
import java.util.Comparator;
import java.util.List;
import java.util.Map;
import java.util.function.Function;
import java.util.stream.Collectors;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/** SITE-021 / 022 / 023 / 024 group CRUD. */
@Service
@RequiredArgsConstructor
@Slf4j
public class SiteGroupService {

    private static final String CONFIRM_DELETE_GROUP = "DELETE_GROUP";

    private final SiteRepository siteRepository;
    private final GroupRepository groupRepository;
    private final UserGroupRepository userGroupRepository;

    @Transactional
    public SiteGroupResponse create(Long siteId, CreateGroupRequest req, AuthPrincipal me) {
        requireSameSite(siteId, me);
        requireAdmin(me);
        ensureSiteExists(siteId);

        String name = requireName(req.name());
        String description = normalizeOptional(req.description());
        if (groupRepository.existsBySiteIdAndName(siteId, name)) {
            throw new DomainException(ErrorCode.SITE_004, "group name already exists in site");
        }

        Long groupId = nextGroupId();
        Group group = groupRepository.save(new Group(groupId, siteId, name, description));

        // TODO: user_log INSERT (log_type='GROUP', title='CREATE', content={"groupId":...})
        log.info("SITE-021 create group siteId={} groupId={} by={}", siteId, groupId, me.userId());

        return toResponse(group, 0, 0);
    }

    @Transactional(readOnly = true)
    public SiteGroupListResponse list(Long siteId, AuthPrincipal me) {
        requireSameSite(siteId, me);
        ensureSiteExists(siteId);

        List<Group> groups = groupRepository.findAllBySiteId(siteId).stream()
                .sorted(Comparator.comparing(Group::getGroupId))
                .toList();
        Map<Long, GroupRepository.GroupMemberCount> counts = countsByGroupId(
                groups.stream().map(Group::getGroupId).toList());

        List<SiteGroupResponse> items = groups.stream()
                .map(g -> {
                    GroupRepository.GroupMemberCount count = counts.get(g.getGroupId());
                    return toResponse(g,
                            count == null ? 0 : count.getManagerCount(),
                            count == null ? 0 : count.getWorkerCount());
                })
                .toList();

        return new SiteGroupListResponse(items);
    }

    @Transactional
    public SiteGroupResponse update(Long siteId, Long groupId, UpdateGroupRequest req, AuthPrincipal me) {
        requireSameSite(siteId, me);
        requireAdmin(me);
        if (req.isEmpty()) {
            throw new DomainException(ErrorCode.SYS_003, "At least one field must be present");
        }

        Group group = groupRepository.findByGroupIdAndSiteId(groupId, siteId)
                .orElseThrow(() -> new DomainException(ErrorCode.SITE_008, "group not found"));

        String name = req.name() == null ? null : requireName(req.name());
        boolean updateDescription = req.description() != null;
        String description = updateDescription ? normalizeOptional(req.description()) : null;
        if (name != null
                && !name.equals(group.getName())
                && groupRepository.existsBySiteIdAndNameAndGroupIdNot(siteId, name, groupId)) {
            throw new DomainException(ErrorCode.SITE_004, "group name already exists in site");
        }

        group.update(name, description, updateDescription);

        GroupRepository.GroupMemberCount count = countsByGroupId(List.of(groupId)).get(groupId);
        log.info("SITE-023 update group siteId={} groupId={} by={}", siteId, groupId, me.userId());

        return toResponse(group,
                count == null ? 0 : count.getManagerCount(),
                count == null ? 0 : count.getWorkerCount());
    }

    @Transactional
    public void delete(Long siteId, Long groupId, DeleteGroupRequest req, AuthPrincipal me) {
        requireSameSite(siteId, me);
        requireAdmin(me);
        if (!CONFIRM_DELETE_GROUP.equals(req.confirmText())) {
            throw new DomainException(ErrorCode.SEC_001, "confirmText must be DELETE_GROUP");
        }

        Group group = groupRepository.findByGroupIdAndSiteId(groupId, siteId)
                .orElseThrow(() -> new DomainException(ErrorCode.SITE_008, "group not found"));
        if (hasDependentReferences(groupId)) {
            throw new DomainException(ErrorCode.SITE_004, "group has dependent references");
        }

        groupRepository.delete(group);

        // TODO: user_log INSERT (log_type='GROUP', title='DELETE', content={"groupId":...})
        log.info("SITE-024 delete group siteId={} groupId={} by={}", siteId, groupId, me.userId());
    }

    private Long nextGroupId() {
        groupRepository.lockGroupTable();
        return groupRepository.findMaxGroupId() + 1;
    }

    private Map<Long, GroupRepository.GroupMemberCount> countsByGroupId(Collection<Long> groupIds) {
        if (groupIds.isEmpty()) {
            return Map.of();
        }
        return groupRepository.countActiveMembersByGroupIds(groupIds).stream()
                .collect(Collectors.toMap(GroupRepository.GroupMemberCount::getGroupId, Function.identity()));
    }

    private boolean hasDependentReferences(Long groupId) {
        return userGroupRepository.existsByGroupId(groupId)
                || groupRepository.existsActiveRobotReference(groupId)
                || groupRepository.existsUserLogReference(groupId);
    }

    private SiteGroupResponse toResponse(Group group, long managerCount, long workerCount) {
        return new SiteGroupResponse(
                group.getGroupId().toString(),
                group.getSiteId().toString(),
                group.getName(),
                group.getDescription(),
                group.getCreatedAt(),
                group.getUpdatedAt(),
                managerCount,
                workerCount);
    }

    private String requireName(String raw) {
        String value = raw == null ? "" : raw.trim();
        if (value.isBlank()) {
            throw new DomainException(ErrorCode.SYS_003, "name must not be blank");
        }
        return value;
    }

    private String normalizeOptional(String raw) {
        if (raw == null) {
            return null;
        }
        String value = raw.trim();
        return value.isBlank() ? null : value;
    }

    private void ensureSiteExists(Long siteId) {
        if (!siteRepository.existsById(siteId)) {
            throw new DomainException(ErrorCode.SITE_001);
        }
    }

    private void requireSameSite(Long siteId, AuthPrincipal me) {
        if (!siteId.equals(me.siteId())) {
            throw new DomainException(ErrorCode.SITE_001, "site mismatch");
        }
    }

    private void requireAdmin(AuthPrincipal me) {
        if (!me.isAdmin()) {
            throw new DomainException(ErrorCode.AUTH_009, "admin only");
        }
    }
}
