package com.omnikit.gripper.controller;

import com.omnikit.common.auth.AuthSupport;
import com.omnikit.common.jwt.JwtClaims;
import com.omnikit.common.response.ApiResponse;
import com.omnikit.common.response.PageResponse;
import com.omnikit.gripper.dto.GripperDetail;
import com.omnikit.gripper.dto.GripperSummary;
import com.omnikit.gripper.service.GripperService;
import jakarta.servlet.http.HttpServletRequest;
import lombok.RequiredArgsConstructor;
import org.springframework.data.domain.PageRequest;
import org.springframework.data.domain.Sort;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

/** GRIPPER-001/002 — 사이트 그리퍼 풀 조회. */
@RestController
@RequestMapping("/api/v1/grippers")
@RequiredArgsConstructor
public class GripperController {

    private final GripperService gripperService;
    private final AuthSupport authSupport;

    @GetMapping
    public ApiResponse<PageResponse<GripperSummary>> list(
            HttpServletRequest request,
            @RequestParam(required = false) String connectionStatus,
            @RequestParam(required = false) Long gripperModelId,
            @RequestParam(required = false) String keyword,
            @RequestParam(required = false, defaultValue = "false") boolean includeDeleted,
            @RequestParam(required = false, defaultValue = "0") int page,
            @RequestParam(required = false, defaultValue = "20") int size) {
        JwtClaims claims = authSupport.required(request);
        return ApiResponse.ok(PageResponse.of(
                gripperService.list(claims, connectionStatus, gripperModelId, keyword, includeDeleted,
                        PageRequest.of(page, size, Sort.by(Sort.Direction.ASC, "gripperId")))));
    }

    @GetMapping("/{gripperId}")
    public ApiResponse<GripperDetail> detail(HttpServletRequest request, @PathVariable Long gripperId) {
        JwtClaims claims = authSupport.required(request);
        return ApiResponse.ok(gripperService.detail(claims, gripperId));
    }
}
