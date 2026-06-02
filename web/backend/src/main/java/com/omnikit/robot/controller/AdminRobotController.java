package com.omnikit.robot.controller;

import com.omnikit.common.auth.AuthSupport;
import com.omnikit.common.jwt.JwtClaims;
import com.omnikit.common.response.ApiResponse;
import com.omnikit.robot.dto.AdminRobotRegisterRequest;
import com.omnikit.robot.dto.AdminRobotResponse;
import com.omnikit.robot.dto.AdminRobotSimulatedRegisterRequest;
import com.omnikit.robot.dto.AdminRobotUpdateRequest;
import com.omnikit.robot.service.AdminRobotService;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.PatchMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

/**
 * ROBOT-010 / ROBOT-011 / ROBOT-014 admin 전용 엔드포인트.
 */
@RestController
@RequestMapping("/api/v1/admin/robots")
@RequiredArgsConstructor
public class AdminRobotController {

    private final AdminRobotService adminRobotService;
    private final AuthSupport authSupport;

    /** ROBOT-010 POST /admin/robots — 실제 로봇 등록. 초기 상태 DISCONNECTED/IDLE. */
    @PostMapping
    public ApiResponse<AdminRobotResponse> register(
            HttpServletRequest request,
            @Valid @RequestBody AdminRobotRegisterRequest body) {
        JwtClaims claims = authSupport.required(request);
        return ApiResponse.ok(adminRobotService.register(claims, body));
    }

    /** ROBOT-011 PUT /admin/robots/{robotId} — admin 마스터 PATCH-like 수정. */
    @PutMapping("/{robotId}")
    public ApiResponse<AdminRobotResponse> update(
            HttpServletRequest request,
            @PathVariable Long robotId,
            @Valid @RequestBody AdminRobotUpdateRequest body) {
        JwtClaims claims = authSupport.required(request);
        return ApiResponse.ok(adminRobotService.update(claims, robotId, body));
    }

    /** ROBOT-014 POST /admin/robots/simulated — SIMULATED 로봇 등록. 초기 상태 CONNECTED/IDLE. */
    @PostMapping("/simulated")
    public ApiResponse<AdminRobotResponse> registerSimulated(
            HttpServletRequest request,
            @Valid @RequestBody AdminRobotSimulatedRegisterRequest body) {
        JwtClaims claims = authSupport.required(request);
        return ApiResponse.ok(adminRobotService.registerSimulated(claims, body));
    }

    /**
     * Dev/QA PATCH /admin/robots/{robotId}/dev/status — admin 전용 강제 상태 변경.
     * operation_status + connection_status 를 한 번에 설정 — ERROR + DISCONNECTED 같은 데모 조합용.
            */

    @PatchMapping("/{robotId}/dev/status")
    public ApiResponse<Void> applyDevStatus(
            HttpServletRequest request,
            @PathVariable Long robotId,
            @RequestBody DevStatusRequest body) {
        JwtClaims claims = authSupport.required(request);
        adminRobotService.applyDevStatus(claims, robotId, body.operationStatus(), body.connectionStatus());
        return ApiResponse.ok(null);
    }

    public record DevStatusRequest(String operationStatus, Boolean connectionStatus) {}
}
