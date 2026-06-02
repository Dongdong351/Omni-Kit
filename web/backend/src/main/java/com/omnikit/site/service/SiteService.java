package com.omnikit.site.service;

import com.omnikit.auth.entity.User;
import com.omnikit.auth.entity.UserGroup;
import com.omnikit.auth.entity.UserStatus;
import com.omnikit.auth.repository.UserGroupRepository;
import com.omnikit.auth.repository.UserRepository;
import com.omnikit.auth.security.AuthPrincipal;
import com.omnikit.common.exception.DomainException;
import com.omnikit.common.exception.ErrorCode;
import com.omnikit.site.dto.SiteDetailResponse;
import com.omnikit.site.dto.SiteMemberResponse;
import com.omnikit.site.dto.UpdateSiteRequest;
import com.omnikit.site.dto.UpdateSiteResponse;
import com.omnikit.site.entity.Group;
import com.omnikit.site.entity.Site;
import com.omnikit.site.repository.GroupRepository;
import com.omnikit.site.repository.SiteRepository;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.stream.Collectors;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/**
 * SITE-010 / 011 / 025 — 사이트 조회·멤버 목록·메타 수정.
 *
 * <p>SITE-012(권한 변경)·SITE-018(멤버 추가)·SITE-019(멤버 제거)·SITE-020(admin 위임)·SITE-021~024(그룹 CRUD)는
 * {@link SiteMembershipService}/{@code SiteGroupService}로 분리한다.
 */
@Service
@RequiredArgsConstructor
@Slf4j
public class SiteService {

    private final SiteRepository siteRepository;
    private final UserRepository userRepository;
    private final UserGroupRepository userGroupRepository;
    private final GroupRepository groupRepository;

    /** SITE-010: 사이트 상세 + 멤버/그룹 카운트. */
    @Transactional(readOnly = true)
    public SiteDetailResponse detail(Long siteId, AuthPrincipal me) {
        ensureSameSite(siteId, me);
        Site site = siteRepository.findById(siteId)
                .orElseThrow(() -> new DomainException(ErrorCode.SITE_001));

        long memberCount = userRepository.countBySiteIdAndStatus(siteId, UserStatus.ACTIVE);
        long groupCount = groupRepository.countBySiteId(siteId);

        return new SiteDetailResponse(
                site.getSiteId().toString(),
                site.getSiteCode(),
                site.getName(),
                site.getAddress(),
                site.getContactNumber(),
                "ACTIVE",   // Site 엔티티에 status 컬럼 없음 — 1차 MVP 항상 ACTIVE 가정
                site.getCreatedAt(),
                memberCount,
                groupCount);
    }

    /** SITE-011: 사이트 멤버 목록. user_group 펼침으로 그룹 정보 포함. */
    @Transactional(readOnly = true)
    public List<SiteMemberResponse> members(Long siteId, AuthPrincipal me) {
        ensureSameSite(siteId, me);

        List<User> users = userRepository.findAllBySiteId(siteId);
        if (users.isEmpty()) {
            return List.of();
        }

        List<UUID> userIds = users.stream().map(User::getUserId).toList();
        List<UserGroup> mappings = userGroupRepository.findAllByUserIdIn(userIds);

        // group_id → name (한 번에 조회)
        List<Long> groupIds = mappings.stream().map(UserGroup::getGroupId).distinct().toList();
        Map<Long, String> groupNameById = groupIds.isEmpty()
                ? Map.of()
                : groupRepository.findAllById(groupIds).stream()
                        .collect(Collectors.toMap(Group::getGroupId, Group::getName));

        Map<UUID, List<SiteMemberResponse.GroupRef>> groupsByUser = new HashMap<>();
        for (UserGroup ug : mappings) {
            groupsByUser
                    .computeIfAbsent(ug.getUserId(), k -> new java.util.ArrayList<>())
                    .add(new SiteMemberResponse.GroupRef(
                            ug.getGroupId().toString(),
                            groupNameById.getOrDefault(ug.getGroupId(), "")));
        }

        return users.stream()
                .map(u -> new SiteMemberResponse(
                        u.getUserId().toString(),
                        u.getEmployeeNumber(),
                        u.getName(),
                        u.getAuthority().name(),
                        u.getStatus().name(),
                        groupsByUser.getOrDefault(u.getUserId(), List.of()),
                        u.getCreatedAt()))
                .toList();
    }

    /**
     * SITE-025: 사이트 메타 수정 (`name`/`address`/`contactNumber`).
     *
     * <p>호출자는 같은 사이트 admin이어야 한다. {@code site_code}는 본 API에서 변경 불가 — 요청에 포함되더라도 무시한다.
     */
    @Transactional
    public UpdateSiteResponse updateMeta(Long siteId, UpdateSiteRequest req, AuthPrincipal me) {
        ensureSameSite(siteId, me);
        if (!me.isAdmin()) {
            throw new DomainException(ErrorCode.AUTH_009, "admin only");
        }
        if (req.isEmpty()) {
            throw new DomainException(ErrorCode.SYS_003, "At least one field must be present");
        }

        Site site = siteRepository.findById(siteId)
                .orElseThrow(() -> new DomainException(ErrorCode.SITE_001));

        site.updateMeta(req.name(), req.address(), req.contactNumber());

        // TODO: user_log INSERT (log_type='SITE', title='UPDATE', content=diff)
        log.info("SITE-025 update siteId={} by userId={}", siteId, me.userId());

        return new UpdateSiteResponse(
                site.getSiteId().toString(),
                site.getSiteCode(),
                site.getName(),
                site.getAddress(),
                site.getContactNumber(),
                site.getUpdatedAt());
    }

    /** JWT siteId와 path siteId가 일치하는지. 1차 MVP 단일 사이트 가정이지만 가드는 유지. */
    private void ensureSameSite(Long siteId, AuthPrincipal me) {
        if (!siteId.equals(me.siteId())) {
            throw new DomainException(ErrorCode.SITE_001, "Site mismatch");
        }
    }
}
