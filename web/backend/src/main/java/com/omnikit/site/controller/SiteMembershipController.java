package com.omnikit.site.controller;

import com.omnikit.auth.security.AuthPrincipal;
import com.omnikit.auth.security.CurrentUser;
import com.omnikit.common.response.ApiResponse;
import com.omnikit.site.dto.AddMemberRequest;
import com.omnikit.site.dto.AdminTransferRequest;
import com.omnikit.site.dto.AdminTransferResponse;
import com.omnikit.site.dto.DeleteMemberRequest;
import com.omnikit.site.dto.SiteMemberResponse;
import com.omnikit.site.dto.UpdateMemberAuthorityRequest;
import com.omnikit.site.service.SiteMembershipService;
import jakarta.validation.Valid;
import java.util.UUID;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.PatchMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

/** SITE-012 / 018 / 019 / 020. */
@RestController
@RequestMapping("/api/v1/sites/{siteId}")
@RequiredArgsConstructor
public class SiteMembershipController {

    private final SiteMembershipService membershipService;

    /** SITE-012 권한 변경. admin 임명은 거부 — SITE-020만 허용. */
    @PatchMapping("/members/{userId}/authority")
    public ApiResponse<SiteMemberResponse> updateAuthority(@PathVariable Long siteId,
                                                           @PathVariable UUID userId,
                                                           @Valid @RequestBody UpdateMemberAuthorityRequest req,
                                                           @CurrentUser AuthPrincipal me) {
        return ApiResponse.ok(membershipService.updateAuthority(siteId, userId, req, me));
    }

    /** SITE-018 멤버 추가. */
    @PostMapping("/members")
    public ApiResponse<SiteMemberResponse> addMember(@PathVariable Long siteId,
                                                     @Valid @RequestBody AddMemberRequest req,
                                                     @CurrentUser AuthPrincipal me) {
        return ApiResponse.ok(membershipService.addMember(siteId, req, me));
    }

    /** SITE-019 멤버 제거 (soft delete). admin은 차단. */
    @DeleteMapping("/members/{userId}")
    public ApiResponse<Void> deleteMember(@PathVariable Long siteId,
                                          @PathVariable UUID userId,
                                          @Valid @RequestBody DeleteMemberRequest req,
                                          @CurrentUser AuthPrincipal me) {
        membershipService.deleteMember(siteId, userId, req, me);
        return ApiResponse.ok();
    }

    /** SITE-020 admin 위임. */
    @PostMapping("/admin-transfer")
    public ApiResponse<AdminTransferResponse> adminTransfer(@PathVariable Long siteId,
                                                            @Valid @RequestBody AdminTransferRequest req,
                                                            @CurrentUser AuthPrincipal me) {
        SiteMembershipService.AdminTransferResult result = membershipService.adminTransfer(siteId, req, me);
        AdminTransferResponse body = new AdminTransferResponse(
                new AdminTransferResponse.NewAdmin(
                        result.newAdmin().getUserId().toString(),
                        result.newAdmin().getEmployeeNumber(),
                        result.newAdmin().getAuthority().name()),
                new AdminTransferResponse.DemotedAdmin(
                        result.demoted().getUserId().toString(),
                        result.demoted().getAuthority().name(),
                        result.fallbackGroupIds().stream().map(String::valueOf).toList()));
        return ApiResponse.ok(body);
    }
}
