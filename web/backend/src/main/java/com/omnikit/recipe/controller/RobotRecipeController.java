package com.omnikit.recipe.controller;

import com.omnikit.common.auth.AuthSupport;
import com.omnikit.common.jwt.JwtClaims;
import com.omnikit.common.response.ApiResponse;
import com.omnikit.recipe.dto.RobotRecipeAssignRequest;
import com.omnikit.recipe.dto.RobotRecipeSummary;
import com.omnikit.recipe.service.RobotRecipeService;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.validation.Valid;
import java.util.List;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

/**
 * robot_recipe 매핑 조회 — 작업 운영 카드 그리드의 그룹/로봇/미할당 필터에 사용.
 *
 * <p>페이지네이션 없음: 사이트당 레시피 N × 매핑 M 합쳐도 보통 수백 행 수준. 필요해지면 page/size 추가.
 */
@RestController
@RequestMapping("/api/v1/robot-recipes")
@RequiredArgsConstructor
public class RobotRecipeController {

    private final RobotRecipeService robotRecipeService;
    private final AuthSupport authSupport;

    /** GET /robot-recipes — 사이트 내 robot_recipe 매핑 전체. */
    @GetMapping
    public ApiResponse<List<RobotRecipeSummary>> list(HttpServletRequest request) {
        JwtClaims claims = authSupport.required(request);
        return ApiResponse.ok(robotRecipeService.list(claims));
    }

    /** POST /robot-recipes — 로봇-레시피 매핑 신규 또는 기존 행 재사용. */
    @PostMapping
    public ApiResponse<RobotRecipeSummary> assign(
            HttpServletRequest request,
            @Valid @RequestBody RobotRecipeAssignRequest body) {
        JwtClaims claims = authSupport.required(request);
        return ApiResponse.ok(robotRecipeService.assign(claims, body));
    }
}
