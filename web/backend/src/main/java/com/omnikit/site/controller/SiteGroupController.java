package com.omnikit.site.controller;

import com.omnikit.auth.security.AuthPrincipal;
import com.omnikit.auth.security.CurrentUser;
import com.omnikit.common.response.ApiResponse;
import com.omnikit.site.dto.CreateGroupRequest;
import com.omnikit.site.dto.DeleteGroupRequest;
import com.omnikit.site.dto.SiteGroupListResponse;
import com.omnikit.site.dto.SiteGroupResponse;
import com.omnikit.site.dto.UpdateGroupRequest;
import com.omnikit.site.service.SiteGroupService;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PatchMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

/** SITE-021 / 022 / 023 / 024. */
@RestController
@RequestMapping("/api/v1/sites/{siteId}/groups")
@RequiredArgsConstructor
public class SiteGroupController {

    private final SiteGroupService siteGroupService;

    @PostMapping
    public ApiResponse<SiteGroupResponse> create(@PathVariable Long siteId,
                                                 @Valid @RequestBody CreateGroupRequest req,
                                                 @CurrentUser AuthPrincipal me) {
        return ApiResponse.ok(siteGroupService.create(siteId, req, me));
    }

    @GetMapping
    public ApiResponse<SiteGroupListResponse> list(@PathVariable Long siteId,
                                                   @CurrentUser AuthPrincipal me) {
        return ApiResponse.ok(siteGroupService.list(siteId, me));
    }

    @PatchMapping("/{groupId}")
    public ApiResponse<SiteGroupResponse> update(@PathVariable Long siteId,
                                                 @PathVariable Long groupId,
                                                 @Valid @RequestBody UpdateGroupRequest req,
                                                 @CurrentUser AuthPrincipal me) {
        return ApiResponse.ok(siteGroupService.update(siteId, groupId, req, me));
    }

    @DeleteMapping("/{groupId}")
    public ApiResponse<Void> delete(@PathVariable Long siteId,
                                    @PathVariable Long groupId,
                                    @Valid @RequestBody DeleteGroupRequest req,
                                    @CurrentUser AuthPrincipal me) {
        siteGroupService.delete(siteId, groupId, req, me);
        return ApiResponse.ok();
    }
}
