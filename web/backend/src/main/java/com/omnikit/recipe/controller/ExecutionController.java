package com.omnikit.recipe.controller;

import com.omnikit.common.auth.AuthSupport;
import com.omnikit.common.jwt.JwtClaims;
import com.omnikit.common.response.ApiResponse;
import com.omnikit.common.response.PageResponse;
import com.omnikit.recipe.dto.ExecutionDetail;
import com.omnikit.recipe.dto.ExecutionSummary;
import com.omnikit.recipe.service.ExecutionService;
import com.omnikit.recipe.service.ExecutionService.ExecutionQuery;
import jakarta.servlet.http.HttpServletRequest;
import java.time.OffsetDateTime;
import lombok.RequiredArgsConstructor;
import org.springframework.data.domain.PageRequest;
import org.springframework.data.domain.Sort;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

/** EXEC-001 / EXEC-002 — 실행 이력. admin/manager 만. */
@RestController
@RequestMapping("/api/v1/executions")
@RequiredArgsConstructor
public class ExecutionController {

    private final ExecutionService executionService;
    private final AuthSupport authSupport;

    /** EXEC-001 GET /executions — 실행 이력 목록. */
    @GetMapping
    public ApiResponse<PageResponse<ExecutionSummary>> list(
            HttpServletRequest request,
            @RequestParam(required = false) Long robotId,
            @RequestParam(required = false) Long recipeId,
            @RequestParam(required = false) String status,
            @RequestParam(required = false) String recipeName,
            @RequestParam(required = false) OffsetDateTime from,
            @RequestParam(required = false) OffsetDateTime to,
            @RequestParam(required = false, defaultValue = "0") int page,
            @RequestParam(required = false, defaultValue = "20") int size) {
        JwtClaims claims = authSupport.required(request);
        ExecutionQuery query = new ExecutionQuery(robotId, recipeId, status, from, to, recipeName);
        return ApiResponse.ok(PageResponse.of(executionService.list(claims, query,
                PageRequest.of(page, size, Sort.by(Sort.Direction.DESC, "createdAt")))));
    }

    /** EXEC-002 GET /executions/{executionId} — 상세 + recipe_log 시계열. */
    @GetMapping("/{executionId}")
    public ApiResponse<ExecutionDetail> detail(HttpServletRequest request, @PathVariable Long executionId) {
        JwtClaims claims = authSupport.required(request);
        return ApiResponse.ok(executionService.detail(claims, executionId));
    }
}
