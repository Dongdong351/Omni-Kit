package com.omnikit.site.controller;

import com.omnikit.auth.security.AuthPrincipal;
import com.omnikit.auth.security.CurrentUser;
import com.omnikit.common.response.ApiResponse;
import com.omnikit.site.dto.SiteDetailResponse;
import com.omnikit.site.dto.SiteMemberListResponse;
import com.omnikit.site.dto.UpdateSiteRequest;
import com.omnikit.site.dto.UpdateSiteResponse;
import com.omnikit.site.service.SiteService;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PatchMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

/**
 * SITE-010 / 011 / 025 컨트롤러.
 *
 * <p>그룹 CRUD(SITE-021~024)·멤버 권한(SITE-012)·멤버 추가/제거(SITE-018/019)·admin 위임(SITE-020)은 별도 컨트롤러.
 */
@RestController
@RequestMapping("/api/v1/sites/{siteId}")
@RequiredArgsConstructor
public class SiteController {

    private final SiteService siteService;

    @GetMapping
    public ApiResponse<SiteDetailResponse> detail(@PathVariable Long siteId, @CurrentUser AuthPrincipal me) {
        return ApiResponse.ok(siteService.detail(siteId, me));
    }

    @GetMapping("/members")
    public ApiResponse<SiteMemberListResponse> members(@PathVariable Long siteId, @CurrentUser AuthPrincipal me) {
        return ApiResponse.ok(new SiteMemberListResponse(siteService.members(siteId, me)));
    }

    @PatchMapping
    public ApiResponse<UpdateSiteResponse> update(@PathVariable Long siteId,
                                                  @Valid @RequestBody UpdateSiteRequest req,
                                                  @CurrentUser AuthPrincipal me) {
        return ApiResponse.ok(siteService.updateMeta(siteId, req, me));
    }
}
