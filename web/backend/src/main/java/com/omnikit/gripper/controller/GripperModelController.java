package com.omnikit.gripper.controller;

import com.omnikit.common.auth.AuthSupport;
import com.omnikit.common.jwt.JwtClaims;
import com.omnikit.common.response.ApiResponse;
import com.omnikit.common.response.PageResponse;
import com.omnikit.gripper.dto.GripperModelView;
import com.omnikit.gripper.service.GripperModelService;
import jakarta.servlet.http.HttpServletRequest;
import lombok.RequiredArgsConstructor;
import org.springframework.data.domain.PageRequest;
import org.springframework.data.domain.Sort;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

/** GRIPPER-MODEL-001/002 — 그리퍼 모델 카탈로그 조회. */
@RestController
@RequestMapping("/api/v1/gripper-models")
@RequiredArgsConstructor
public class GripperModelController {

    private final GripperModelService gripperModelService;
    private final AuthSupport authSupport;

    @GetMapping
    public ApiResponse<PageResponse<GripperModelView>> list(
            HttpServletRequest request,
            @RequestParam(required = false) String keyword,
            @RequestParam(required = false, defaultValue = "false") boolean includeDeleted,
            @RequestParam(required = false, defaultValue = "0") int page,
            @RequestParam(required = false, defaultValue = "20") int size) {
        JwtClaims claims = authSupport.required(request);
        return ApiResponse.ok(PageResponse.of(gripperModelService.list(claims, keyword, includeDeleted,
                PageRequest.of(page, size, Sort.by(Sort.Direction.ASC, "gripperModelId")))));
    }

    @GetMapping("/{gripperModelId}")
    public ApiResponse<GripperModelView> detail(HttpServletRequest request, @PathVariable Long gripperModelId) {
        JwtClaims claims = authSupport.required(request);
        return ApiResponse.ok(gripperModelService.detail(claims, gripperModelId));
    }
}
