package com.omnikit.site.service;

import com.omnikit.auth.entity.Authority;
import com.omnikit.auth.entity.LoginSession;
import com.omnikit.auth.entity.User;
import com.omnikit.auth.entity.UserGroup;
import com.omnikit.auth.entity.UserStatus;
import com.omnikit.auth.repository.LoginSessionRepository;
import com.omnikit.auth.repository.UserGroupRepository;
import com.omnikit.auth.repository.UserRepository;
import com.omnikit.auth.security.AuthPrincipal;
import com.omnikit.common.exception.DomainException;
import com.omnikit.common.exception.ErrorCode;
import com.omnikit.mfa.repository.MfaFactorRepository;
import com.omnikit.mfa.repository.MfaRecoveryCodeRepository;
import com.omnikit.site.dto.AddMemberRequest;
import com.omnikit.site.dto.AdminTransferRequest;
import com.omnikit.site.dto.DeleteMemberRequest;
import com.omnikit.site.dto.SiteMemberResponse;
import com.omnikit.site.dto.UpdateMemberAuthorityRequest;
import com.omnikit.site.entity.Group;
import com.omnikit.site.repository.GroupRepository;
import java.time.OffsetDateTime;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import java.util.UUID;
import java.util.stream.Collectors;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/**
 * SITE-012 / 018 / 019 / 020 — 사이트 멤버십 변경(권한·그룹·위임).
 *
 * <p>정책 user-C(권한 변경 admin only) + user-D(그룹 매핑: admin 0, manager 1+, operator 0~1) +
 * 정책 7-b(admin 비활성화 차단, 위임만 가능).
 */
@Service
@RequiredArgsConstructor
@Slf4j
public class SiteMembershipService {

    private static final String CONFIRM_TRANSFER = "TRANSFER_ADMIN";
    private static final String CONFIRM_DELETE_MEMBER = "DELETE_MEMBER";

    private final UserRepository userRepository;
    private final UserGroupRepository userGroupRepository;
    private final GroupRepository groupRepository;
    private final LoginSessionRepository loginSessionRepository;
    private final MfaFactorRepository mfaFactorRepository;
    private final MfaRecoveryCodeRepository mfaRecoveryCodeRepository;

    /** SITE-012: 멤버 권한 변경. admin 임명은 SITE-020만 허용. */
    @Transactional
    public SiteMemberResponse updateAuthority(Long siteId, UUID targetUserId,
                                              UpdateMemberAuthorityRequest req, AuthPrincipal me) {
        requireSameSite(siteId, me);
        requireAdmin(me);

        Authority newAuth = parseAuthority(req.authority());
        if (newAuth == Authority.admin) {
            throw new DomainException(ErrorCode.SITE_006,
                    "admin assignment is forbidden; use SITE-020 admin-transfer");
        }

        User target = userRepository.findById(targetUserId)
                .orElseThrow(() -> new DomainException(ErrorCode.SITE_003, "user not found"));
        if (!target.getSiteId().equals(siteId)) {
            throw new DomainException(ErrorCode.SITE_003, "user belongs to another site");
        }
        if (target.getAuthority() == Authority.admin) {
            throw new DomainException(ErrorCode.SITE_005,
                    "current admin cannot be changed via SITE-012; use SITE-020");
        }

        List<Long> requestedGroupIds = req.groupIdsAsLong();
        validateGroupCardinality(newAuth, requestedGroupIds);
        validateGroupsBelongToSite(siteId, requestedGroupIds);

        target.changeAuthority(newAuth);
        rewriteUserGroups(target.getUserId(), requestedGroupIds);

        return buildMemberResponse(target);
    }

    /** SITE-018: 멤버 추가 (기 가입자에게 권한·그룹 부여). manager는 본인 그룹에 operator만. */
    @Transactional
    public SiteMemberResponse addMember(Long siteId, AddMemberRequest req, AuthPrincipal me) {
        requireSameSite(siteId, me);
        Authority newAuth = parseAuthority(req.authority());
        if (newAuth == Authority.admin) {
            throw new DomainException(ErrorCode.SITE_006,
                    "admin assignment is forbidden; use SITE-020");
        }

        UUID targetUserId = req.userIdAsUuid();
        User target = userRepository.findById(targetUserId)
                .orElseThrow(() -> new DomainException(ErrorCode.AUTH_001, "user not found"));
        if (!target.getSiteId().equals(siteId)) {
            throw new DomainException(ErrorCode.SITE_003, "user belongs to another site");
        }
        if (target.getStatus() != UserStatus.ACTIVE) {
            throw new DomainException(ErrorCode.SITE_003, "user is not active");
        }

        List<Long> requestedGroupIds = req.groupIdsAsLong();
        validateGroupCardinality(newAuth, requestedGroupIds);
        validateGroupsBelongToSite(siteId, requestedGroupIds);

        if (me.isManager()) {
            if (newAuth != Authority.operator) {
                throw new DomainException(ErrorCode.AUTH_009, "manager can only add operators");
            }
            Set<Long> managerGroups = new HashSet<>(me.groups());
            if (managerGroups.isEmpty()
                    || !managerGroups.containsAll(requestedGroupIds)) {
                throw new DomainException(ErrorCode.AUTH_009, "manager can only add to own groups");
            }
        } else if (!me.isAdmin()) {
            throw new DomainException(ErrorCode.AUTH_009, "admin or manager required");
        }

        target.changeAuthority(newAuth);
        rewriteUserGroups(target.getUserId(), requestedGroupIds);

        return buildMemberResponse(target);
    }

    /**
     * SITE-019: 멤버 제거 (soft delete). admin은 차단 (SITE-020 위임 강제).
     *
     * <p>처리: {@code user.status=INACTIVE|DELETED} + user_group 전체 삭제 + 모든 활성 세션 revoke.
     */
    @Transactional
    public void deleteMember(Long siteId, UUID targetUserId, DeleteMemberRequest req, AuthPrincipal me) {
        requireSameSite(siteId, me);
        requireAdmin(me);
        if (!CONFIRM_DELETE_MEMBER.equals(req.confirmText())) {
            throw new DomainException(ErrorCode.SEC_001, "confirmText must be DELETE_MEMBER");
        }

        User target = userRepository.findById(targetUserId)
                .orElseThrow(() -> new DomainException(ErrorCode.SITE_003, "user not found"));
        if (!target.getSiteId().equals(siteId)) {
            throw new DomainException(ErrorCode.SITE_003, "user belongs to another site");
        }
        if (target.getAuthority() == Authority.admin) {
            throw new DomainException(ErrorCode.SITE_005,
                    "admin cannot be deactivated via SITE-019; use SITE-020 admin-transfer first");
        }

        if ("DELETED".equals(req.resolvedStatus())) {
            target.markDeleted();
        } else {
            target.deactivate();
        }
        userGroupRepository.deleteAllByUserId(target.getUserId());

        OffsetDateTime now = OffsetDateTime.now();
        for (LoginSession s : loginSessionRepository.findAllByUserIdAndRevokedAtIsNull(target.getUserId())) {
            s.revoke(now, "MEMBER_REMOVED");
        }

        log.info("SITE-019 deleteMember site={} target={} status={} by={}",
                siteId, target.getUserId(), target.getStatus(), me.userId());
    }

    /**
     * SITE-020: admin 위임. 호출자(현 admin)는 manager로 강등, target은 admin으로 승격.
     * 본인 그룹 매핑은 비워지고 fallbackGroupIds로 재구성된다 (manager는 그룹 1+ 필수).
     */
    @Transactional
    public AdminTransferResult adminTransfer(Long siteId, AdminTransferRequest req, AuthPrincipal me) {
        requireSameSite(siteId, me);
        requireAdmin(me);
        if (!CONFIRM_TRANSFER.equals(req.confirmText())) {
            throw new DomainException(ErrorCode.SEC_001, "confirmText must be TRANSFER_ADMIN");
        }

        UUID targetUserId = req.targetUserIdAsUuid();
        if (targetUserId.equals(me.userId())) {
            throw new DomainException(ErrorCode.SITE_005, "cannot transfer admin to self");
        }

        User target = userRepository.findById(targetUserId)
                .orElseThrow(() -> new DomainException(ErrorCode.SITE_001, "target user not found"));
        if (!target.getSiteId().equals(siteId) || target.getStatus() != UserStatus.ACTIVE) {
            throw new DomainException(ErrorCode.SITE_003, "target is not an active member of this site");
        }

        List<Long> fallback = req.fallbackGroupIdsAsLong();
        if (fallback.isEmpty()) {
            throw new DomainException(ErrorCode.SITE_008, "fallbackGroupIds required for demoted admin");
        }
        validateGroupsBelongToSite(siteId, fallback);

        // target → admin (그룹 매핑 모두 삭제)
        target.promoteToAdmin();
        userGroupRepository.deleteAllByUserId(target.getUserId());

        // self → manager (fallback 그룹 재구성)
        User self = userRepository.findById(me.userId())
                .orElseThrow(() -> new DomainException(ErrorCode.AUTH_001, "caller user missing"));
        self.demoteToManager();
        rewriteUserGroups(self.getUserId(), fallback);

        mfaFactorRepository.deleteAllByUserId(self.getUserId());
        mfaRecoveryCodeRepository.deleteAllByUserId(self.getUserId());
        // TODO: user_log INSERT (log_type='MFA', title='MFA_DEACTIVATE_ON_DEMOTION', severity='INFO')

        log.info("SITE-020 admin-transfer site={} from={} to={}", siteId, me.userId(), target.getUserId());

        return new AdminTransferResult(target, self, fallback);
    }

    public record AdminTransferResult(User newAdmin, User demoted, List<Long> fallbackGroupIds) {}

    // ────────── helpers ──────────

    private SiteMemberResponse buildMemberResponse(User u) {
        List<UserGroup> mappings = userGroupRepository.findAllByUserId(u.getUserId());
        List<Long> gids = mappings.stream().map(UserGroup::getGroupId).toList();
        var groupRefs = gids.isEmpty()
                ? List.<SiteMemberResponse.GroupRef>of()
                : groupRepository.findAllById(gids).stream()
                        .map(g -> new SiteMemberResponse.GroupRef(g.getGroupId().toString(), g.getName()))
                        .toList();
        return new SiteMemberResponse(
                u.getUserId().toString(),
                u.getEmployeeNumber(),
                u.getName(),
                u.getAuthority().name(),
                u.getStatus().name(),
                groupRefs,
                u.getCreatedAt());
    }

    private void rewriteUserGroups(UUID userId, List<Long> groupIds) {
        userGroupRepository.deleteAllByUserId(userId);
        for (Long gid : groupIds) {
            userGroupRepository.save(new UserGroup(userId, gid));
        }
    }

    private void validateGroupCardinality(Authority authority, List<Long> groupIds) {
        switch (authority) {
            case operator -> {
                if (groupIds.size() > 1) {
                    throw new DomainException(ErrorCode.SITE_009, "operator can belong to at most one group");
                }
            }
            case manager -> {
                if (groupIds.isEmpty()) {
                    throw new DomainException(ErrorCode.SITE_008, "manager requires at least one group");
                }
            }
            case admin -> {
                if (!groupIds.isEmpty()) {
                    throw new DomainException(ErrorCode.SITE_005, "admin must not have group mapping");
                }
            }
        }
    }

    private void validateGroupsBelongToSite(Long siteId, List<Long> groupIds) {
        if (groupIds.isEmpty()) return;
        Set<Long> wanted = new HashSet<>(groupIds);
        Set<Long> found = groupRepository.findAllById(groupIds).stream()
                .filter(g -> g.getSiteId().equals(siteId))
                .map(Group::getGroupId)
                .collect(Collectors.toSet());
        if (!found.containsAll(wanted)) {
            throw new DomainException(ErrorCode.SITE_008, "some groups do not belong to site");
        }
    }

    private Authority parseAuthority(String s) {
        try {
            return Authority.valueOf(s);
        } catch (IllegalArgumentException e) {
            throw new DomainException(ErrorCode.SYS_003, "invalid authority: " + s);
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
