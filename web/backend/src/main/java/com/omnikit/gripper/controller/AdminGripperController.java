package com.omnikit.gripper.controller;

import com.omnikit.common.auth.AuthSupport;
import com.omnikit.common.jwt.JwtClaims;
import com.omnikit.common.response.ApiResponse;
import com.omnikit.gripper.dto.GripperCreateRequest;
import com.omnikit.gripper.dto.GripperDeleteRequest;
import com.omnikit.gripper.dto.GripperDetail;
import com.omnikit.gripper.dto.GripperSimulatedCreateRequest;
import com.omnikit.gripper.dto.GripperSimulatedResponse;
import com.omnikit.gripper.dto.GripperUpdateRequest;
import com.omnikit.gripper.service.GripperService;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

/** GRIPPER-003/004/005/006 — admin 전용 그리퍼 CUD + SIMULATED 등록. */
@RestController
@RequestMapping("/api/v1/admin/grippers")
@RequiredArgsConstructor
public class AdminGripperController {

    private final GripperService gripperService;
    private final AuthSupport authSupport;

    /** GRIPPER-003 POST — 그리퍼 등록. site_id 는 JWT 에서 자동. */
    @PostMapping
    public ApiResponse<GripperDetail> create(
            HttpServletRequest request, @Valid @RequestBody GripperCreateRequest body) {
        JwtClaims claims = authSupport.required(request);
        return ApiResponse.ok(gripperService.create(claims, body));
    }

    /** GRIPPER-004 PUT /{gripperId} — PATCH-like 수정. */
    @PutMapping("/{gripperId}")
    public ApiResponse<GripperDetail> update(
            HttpServletRequest request,
            @PathVariable Long gripperId,
            @Valid @RequestBody GripperUpdateRequest body) {
        JwtClaims claims = authSupport.required(request);
        return ApiResponse.ok(gripperService.update(claims, gripperId, body));
    }

    /** GRIPPER-005 DELETE /{gripperId} — soft delete. confirmText="DELETE_GRIPPER". */
    @DeleteMapping("/{gripperId}")
    public ApiResponse<GripperDetail> delete(
            HttpServletRequest request,
            @PathVariable Long gripperId,
            @Valid @RequestBody GripperDeleteRequest body) {
        JwtClaims claims = authSupport.required(request);
        return ApiResponse.ok(gripperService.delete(claims, gripperId, body));
    }

    /** GRIPPER-006 POST /simulated — SIM 그리퍼 등록. 초기 CONNECTED. */
    @PostMapping("/simulated")
    public ApiResponse<GripperSimulatedResponse> createSimulated(
            HttpServletRequest request, @Valid @RequestBody GripperSimulatedCreateRequest body) {
        JwtClaims claims = authSupport.required(request);
        return ApiResponse.ok(gripperService.createSimulated(claims, body));
    }
}
