package com.omnikit.dashboard.controller;

import com.omnikit.common.auth.AuthSupport;
import com.omnikit.common.jwt.JwtClaims;
import com.omnikit.common.response.ApiResponse;
import com.omnikit.dashboard.dto.DashboardSummary;
import com.omnikit.dashboard.service.DashboardService;
import jakarta.servlet.http.HttpServletRequest;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

/** DASH-001 GET /dashboard/summary — 메인 대시보드 통합 요약. */
@RestController
@RequestMapping("/api/v1/dashboard")
@RequiredArgsConstructor
public class DashboardController {

    private final DashboardService dashboardService;
    private final AuthSupport authSupport;

    @GetMapping("/summary")
    public ApiResponse<DashboardSummary> summary(
            HttpServletRequest request,
            @RequestParam(required = false) Long selectedRobotId) {
        JwtClaims claims = authSupport.required(request);
        return ApiResponse.ok(dashboardService.summary(claims, selectedRobotId));
    }
}
