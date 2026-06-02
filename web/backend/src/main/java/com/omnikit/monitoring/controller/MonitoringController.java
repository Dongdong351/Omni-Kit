package com.omnikit.monitoring.controller;

import com.omnikit.common.auth.AuthSupport;
import com.omnikit.common.jwt.JwtClaims;
import com.omnikit.common.response.ApiResponse;
import com.omnikit.monitoring.dto.MonitoringStatus;
import com.omnikit.monitoring.service.MonitoringService;
import jakarta.servlet.http.HttpServletRequest;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

/** MON-001 GET /monitoring/status — admin/manager 운영 모니터링. */
@RestController
@RequestMapping("/api/v1/monitoring")
@RequiredArgsConstructor
public class MonitoringController {

    private final MonitoringService monitoringService;
    private final AuthSupport authSupport;

    @GetMapping("/status")
    public ApiResponse<MonitoringStatus> status(HttpServletRequest request) {
        JwtClaims claims = authSupport.required(request);
        return ApiResponse.ok(monitoringService.snapshot(claims));
    }
}
