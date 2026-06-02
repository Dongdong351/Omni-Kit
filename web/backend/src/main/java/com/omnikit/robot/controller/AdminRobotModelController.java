package com.omnikit.robot.controller;

import com.omnikit.common.auth.AuthSupport;
import com.omnikit.common.jwt.JwtClaims;
import com.omnikit.common.response.ApiResponse;
import com.omnikit.robot.dto.RobotModelCreateRequest;
import com.omnikit.robot.dto.RobotModelDeleteRequest;
import com.omnikit.robot.dto.RobotModelUpdateRequest;
import com.omnikit.robot.dto.RobotModelView;
import com.omnikit.robot.service.RobotModelService;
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

/** MODEL-003 / MODEL-004 / MODEL-005 — admin 전용 로봇 모델 CUD. */
@RestController
@RequestMapping("/api/v1/admin/robot-models")
@RequiredArgsConstructor
public class AdminRobotModelController {

    private final RobotModelService robotModelService;
    private final AuthSupport authSupport;

    /** MODEL-003 POST — 모델 등록. */
    @PostMapping
    public ApiResponse<RobotModelView> create(
            HttpServletRequest request,
            @Valid @RequestBody RobotModelCreateRequest body) {
        JwtClaims claims = authSupport.required(request);
        return ApiResponse.ok(robotModelService.create(claims, body));
    }

    /** MODEL-004 PUT /{robotModelId} — 모델 PATCH-like 수정. */
    @PutMapping("/{robotModelId}")
    public ApiResponse<RobotModelView> update(
            HttpServletRequest request,
            @PathVariable Long robotModelId,
            @Valid @RequestBody RobotModelUpdateRequest body) {
        JwtClaims claims = authSupport.required(request);
        return ApiResponse.ok(robotModelService.update(claims, robotModelId, body));
    }

    /** MODEL-005 DELETE /{robotModelId} — soft delete. confirmText="DELETE_ROBOT_MODEL". */
    @DeleteMapping("/{robotModelId}")
    public ApiResponse<RobotModelView> delete(
            HttpServletRequest request,
            @PathVariable Long robotModelId,
            @Valid @RequestBody RobotModelDeleteRequest body) {
        JwtClaims claims = authSupport.required(request);
        return ApiResponse.ok(robotModelService.delete(claims, robotModelId, body));
    }
}
