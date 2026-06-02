package com.omnikit.robot.controller;

import com.omnikit.common.auth.AuthSupport;
import com.omnikit.common.jwt.JwtClaims;
import com.omnikit.common.response.ApiResponse;
import com.omnikit.common.response.PageResponse;
import com.omnikit.robot.dto.RobotModelView;
import com.omnikit.robot.service.RobotModelService;
import jakarta.servlet.http.HttpServletRequest;
import lombok.RequiredArgsConstructor;
import org.springframework.data.domain.PageRequest;
import org.springframework.data.domain.Sort;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

/** MODEL-001 / MODEL-002 — 로봇 모델 카탈로그 조회 (사이트 전 멤버). */
@RestController
@RequestMapping("/api/v1/robot-models")
@RequiredArgsConstructor
public class RobotModelController {

    private final RobotModelService robotModelService;
    private final AuthSupport authSupport;

    /** MODEL-001 GET — 로봇 모델 목록. */
    @GetMapping
    public ApiResponse<PageResponse<RobotModelView>> list(
            HttpServletRequest request,
            @RequestParam(required = false) String keyword,
            @RequestParam(required = false, defaultValue = "false") boolean includeDeleted,
            @RequestParam(required = false, defaultValue = "0") int page,
            @RequestParam(required = false, defaultValue = "20") int size) {
        JwtClaims claims = authSupport.required(request);
        return ApiResponse.ok(PageResponse.of(robotModelService.list(claims, keyword, includeDeleted,
                PageRequest.of(page, size, Sort.by(Sort.Direction.ASC, "robotModelId")))));
    }

    /** MODEL-002 GET /{robotModelId} — 단일 모델 상세. */
    @GetMapping("/{robotModelId}")
    public ApiResponse<RobotModelView> detail(HttpServletRequest request, @PathVariable Long robotModelId) {
        JwtClaims claims = authSupport.required(request);
        return ApiResponse.ok(robotModelService.detail(claims, robotModelId));
    }
}
