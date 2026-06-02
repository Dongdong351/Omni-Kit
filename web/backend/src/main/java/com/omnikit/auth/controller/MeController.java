package com.omnikit.auth.controller;

import com.omnikit.auth.dto.MeResponse;
import com.omnikit.auth.dto.UpdateMeRequest;
import com.omnikit.auth.dto.UpdateMeResponse;
import com.omnikit.auth.security.AuthPrincipal;
import com.omnikit.auth.security.CurrentUser;
import com.omnikit.auth.service.MeService;
import com.omnikit.common.response.ApiResponse;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PatchMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

/** AUTH-011 / AUTH-012 — 본인 회원정보 조회·수정 (정책 user-5-b: name 외 수정 불가). */
@RestController
@RequestMapping("/api/v1/auth/me")
@RequiredArgsConstructor
public class MeController {

    private final MeService meService;

    @GetMapping
    public ApiResponse<MeResponse> me(@CurrentUser AuthPrincipal me) {
        return ApiResponse.ok(meService.me(me.userId()));
    }

    @PatchMapping
    public ApiResponse<UpdateMeResponse> update(@CurrentUser AuthPrincipal me,
                                                @Valid @RequestBody UpdateMeRequest req) {
        return ApiResponse.ok(meService.updateName(me.userId(), req.name()));
    }
}
