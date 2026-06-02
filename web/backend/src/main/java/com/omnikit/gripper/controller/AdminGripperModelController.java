package com.omnikit.gripper.controller;

import com.omnikit.common.auth.AuthSupport;
import com.omnikit.common.jwt.JwtClaims;
import com.omnikit.common.response.ApiResponse;
import com.omnikit.gripper.dto.GripperModelCreateRequest;
import com.omnikit.gripper.dto.GripperModelDeleteRequest;
import com.omnikit.gripper.dto.GripperModelUpdateRequest;
import com.omnikit.gripper.dto.GripperModelView;
import com.omnikit.gripper.service.GripperModelService;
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

/** GRIPPER-MODEL-003/004/005 — admin 전용 그리퍼 모델 CUD. */
@RestController
@RequestMapping("/api/v1/admin/gripper-models")
@RequiredArgsConstructor
public class AdminGripperModelController {

    private final GripperModelService gripperModelService;
    private final AuthSupport authSupport;

    @PostMapping
    public ApiResponse<GripperModelView> create(
            HttpServletRequest request, @Valid @RequestBody GripperModelCreateRequest body) {
        JwtClaims claims = authSupport.required(request);
        return ApiResponse.ok(gripperModelService.create(claims, body));
    }

    @PutMapping("/{gripperModelId}")
    public ApiResponse<GripperModelView> update(
            HttpServletRequest request,
            @PathVariable Long gripperModelId,
            @Valid @RequestBody GripperModelUpdateRequest body) {
        JwtClaims claims = authSupport.required(request);
        return ApiResponse.ok(gripperModelService.update(claims, gripperModelId, body));
    }

    @DeleteMapping("/{gripperModelId}")
    public ApiResponse<GripperModelView> delete(
            HttpServletRequest request,
            @PathVariable Long gripperModelId,
            @Valid @RequestBody GripperModelDeleteRequest body) {
        JwtClaims claims = authSupport.required(request);
        return ApiResponse.ok(gripperModelService.delete(claims, gripperModelId, body));
    }
}
