package com.omnikit.robot.controller;

import com.omnikit.common.auth.AuthSupport;
import com.omnikit.common.jwt.JwtClaims;
import com.omnikit.common.response.ApiResponse;
import com.omnikit.robot.dto.FreeDriveDisableRequest;
import com.omnikit.robot.dto.FreeDriveDisableResponse;
import com.omnikit.robot.dto.FreeDriveEnableRequest;
import com.omnikit.robot.dto.FreeDriveEnableResponse;
import com.omnikit.robot.dto.FreeDriveStatusResponse;
import com.omnikit.robot.service.FreeDriveService;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

/** ROBOT-015 / ROBOT-016 / ROBOT-017 — Free Drive 모드 enable / disable / status. */
@RestController
@RequestMapping("/api/v1/robots/{robotId}/free-drive")
@RequiredArgsConstructor
public class FreeDriveController {

    private final FreeDriveService freeDriveService;
    private final AuthSupport authSupport;

    /** ROBOT-015 POST — Free Drive 진입. confirmText="ENABLE_FREE_DRIVE", Idempotency-Key 필수. */
    @PostMapping("/enable")
    public ApiResponse<FreeDriveEnableResponse> enable(
            HttpServletRequest request,
            @PathVariable Long robotId,
            @RequestHeader(value = "Idempotency-Key", required = false) String idempotencyKey,
            @Valid @RequestBody FreeDriveEnableRequest body) {
        JwtClaims claims = authSupport.required(request);
        return ApiResponse.ok(freeDriveService.enable(claims, robotId, body, idempotencyKey));
    }

    /** ROBOT-016 POST — Free Drive 종료. confirmText 미요구. */
    @PostMapping("/disable")
    public ApiResponse<FreeDriveDisableResponse> disable(
            HttpServletRequest request,
            @PathVariable Long robotId,
            @RequestHeader(value = "Idempotency-Key", required = false) String idempotencyKey,
            @Valid @RequestBody(required = false) FreeDriveDisableRequest body) {
        JwtClaims claims = authSupport.required(request);
        return ApiResponse.ok(freeDriveService.disable(claims, robotId, body, idempotencyKey));
    }

    /** ROBOT-017 GET — Free Drive 상태. */
    @GetMapping
    public ApiResponse<FreeDriveStatusResponse> status(
            HttpServletRequest request, @PathVariable Long robotId) {
        JwtClaims claims = authSupport.required(request);
        return ApiResponse.ok(freeDriveService.status(claims, robotId));
    }
}
