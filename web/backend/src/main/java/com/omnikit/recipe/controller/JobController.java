package com.omnikit.recipe.controller;

import com.omnikit.common.auth.AuthSupport;
import com.omnikit.common.jwt.JwtClaims;
import com.omnikit.common.response.ApiResponse;
import com.omnikit.common.response.PageResponse;
import com.omnikit.recipe.dto.JobBatchExecuteRequest;
import com.omnikit.recipe.dto.JobBatchExecuteResponse;
import com.omnikit.recipe.dto.JobCreateRequest;
import com.omnikit.recipe.dto.JobDetail;
import com.omnikit.recipe.dto.JobExecuteRequest;
import com.omnikit.recipe.dto.JobExecuteResponse;
import com.omnikit.recipe.dto.JobPreviewResponse;
import com.omnikit.recipe.dto.JobSummary;
import com.omnikit.recipe.dto.JobUpdateRequest;
import com.omnikit.recipe.dto.JobValidateRequest;
import com.omnikit.recipe.dto.JobValidateResponse;
import com.omnikit.recipe.service.JobExecutionService;
import com.omnikit.recipe.service.RecipeService;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.data.domain.PageRequest;
import org.springframework.data.domain.Sort;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

/** JOB-001 ~ JOB-009 통합 컨트롤러 (recipe 도메인). */
@RestController
@RequestMapping("/api/v1")
@RequiredArgsConstructor
public class JobController {

    private final RecipeService recipeService;
    private final JobExecutionService jobExecutionService;
    private final AuthSupport authSupport;

    /** RECIPE-001 GET /recipes — 사이트 내 active 레시피 목록. */
    @GetMapping("/recipes")
    public ApiResponse<PageResponse<JobSummary>> list(
            HttpServletRequest request,
            @RequestParam(required = false) String keyword,
            @RequestParam(required = false, defaultValue = "0") int page,
            @RequestParam(required = false, defaultValue = "20") int size) {
        JwtClaims claims = authSupport.required(request);
        return ApiResponse.ok(PageResponse.of(recipeService.list(claims, keyword,
                PageRequest.of(page, size, Sort.by(Sort.Direction.DESC, "createdAt")))));
    }

    /** RECIPE-002 POST /recipes — 신규 레시피(DRAFT) 등록. */
    @PostMapping("/recipes")
    public ApiResponse<JobDetail> create(
            HttpServletRequest request, @Valid @RequestBody JobCreateRequest body) {
        JwtClaims claims = authSupport.required(request);
        return ApiResponse.ok(recipeService.create(claims, body));
    }

    /** RECIPE-003 GET /recipes/{recipeId} — 레시피 상세. */
    @GetMapping("/recipes/{recipeId}")
    public ApiResponse<JobDetail> detail(HttpServletRequest request, @PathVariable Long recipeId) {
        JwtClaims claims = authSupport.required(request);
        return ApiResponse.ok(recipeService.detail(claims, recipeId));
    }

    /** RECIPE-004 PUT /recipes/{recipeId} — 원본 유지 + 수정본 recipe 생성. */
    @PutMapping("/recipes/{recipeId}")
    public ApiResponse<JobDetail> update(
            HttpServletRequest request,
            @PathVariable Long recipeId,
            @Valid @RequestBody JobUpdateRequest body) {
        JwtClaims claims = authSupport.required(request);
        return ApiResponse.ok(recipeService.update(claims, recipeId, body));
    }

    /** RECIPE-005 DELETE /recipes/{recipeId} — status=ARCHIVED 로 비활성화. */
    @DeleteMapping("/recipes/{recipeId}")
    public ApiResponse<Void> delete(HttpServletRequest request, @PathVariable Long recipeId) {
        JwtClaims claims = authSupport.required(request);
        recipeService.delete(claims, recipeId);
        return ApiResponse.ok();
    }

    /** RECIPE-006 POST /recipes/{recipeId}/execute — robot_recipe INSERT + robot_status=RUNNING. */
    @PostMapping("/recipes/{recipeId}/execute")
    public ApiResponse<JobExecuteResponse> execute(
            HttpServletRequest request,
            @PathVariable Long recipeId,
            @RequestHeader(value = "Idempotency-Key", required = false) String idempotencyKey,
            @Valid @RequestBody JobExecuteRequest body) {
        JwtClaims claims = authSupport.required(request);
        return ApiResponse.ok(jobExecutionService.execute(claims, recipeId, body, idempotencyKey));
    }

    /** RECIPE-007 POST /recipes/{recipeId}/validate — 실행 전 사전 검증 (DB write 없음). */
    @PostMapping("/recipes/{recipeId}/validate")
    public ApiResponse<JobValidateResponse> validate(
            HttpServletRequest request,
            @PathVariable Long recipeId,
            @Valid @RequestBody JobValidateRequest body) {
        JwtClaims claims = authSupport.required(request);
        return ApiResponse.ok(jobExecutionService.validate(claims, recipeId, body.robotId()));
    }

    /** RECIPE-008 POST /recipes/{recipeId}/execute/batch — 다중 로봇 일괄 실행 (per-robot 결과 누적). */
    @PostMapping("/recipes/{recipeId}/execute/batch")
    public ApiResponse<JobBatchExecuteResponse> executeBatch(
            HttpServletRequest request,
            @PathVariable Long recipeId,
            @RequestHeader(value = "Idempotency-Key", required = false) String idempotencyKey,
            @Valid @RequestBody JobBatchExecuteRequest body) {
        JwtClaims claims = authSupport.required(request);
        return ApiResponse.ok(jobExecutionService.executeBatch(claims, recipeId, body, idempotencyKey));
    }

    /** RECIPE-009 POST /recipes/{recipeId}/preview — 실행 없이 step 시퀀스 + 검증 결과 반환. */
    @PostMapping("/recipes/{recipeId}/preview")
    public ApiResponse<JobPreviewResponse> preview(
            HttpServletRequest request,
            @PathVariable Long recipeId,
            @Valid @RequestBody JobValidateRequest body) {
        JwtClaims claims = authSupport.required(request);
        return ApiResponse.ok(jobExecutionService.preview(claims, recipeId, body.robotId()));
    }
}
