package com.omnikit.recipe.controller;

import com.omnikit.common.auth.AuthSupport;
import com.omnikit.common.jwt.JwtClaims;
import com.omnikit.common.response.ApiResponse;
import com.omnikit.recipe.dto.WaypointCreateRequest;
import com.omnikit.recipe.dto.WaypointSummary;
import com.omnikit.recipe.dto.WaypointUpdateRequest;
import com.omnikit.recipe.service.WaypointService;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.validation.Valid;
import java.util.List;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

/**
 * 작업 좌표 풀 CRUD. 모든 액션 사이트 스코프 — JWT.siteId 기준.
 */
@RestController
@RequestMapping("/api/v1/waypoints")
@RequiredArgsConstructor
public class WaypointController {

    private final WaypointService waypointService;
    private final AuthSupport authSupport;

    /** GET /waypoints — 사이트 내 waypoint 전체. */
    @GetMapping
    public ApiResponse<List<WaypointSummary>> list(HttpServletRequest request) {
        JwtClaims claims = authSupport.required(request);
        return ApiResponse.ok(waypointService.list(claims));
    }

    /** POST /waypoints — 신규 등록. 사이트 내 name UNIQUE 충돌 시 JOB_005. */
    @PostMapping
    public ApiResponse<WaypointSummary> create(
            HttpServletRequest request,
            @Valid @RequestBody WaypointCreateRequest body) {
        JwtClaims claims = authSupport.required(request);
        return ApiResponse.ok(waypointService.create(claims, body));
    }

    /** PUT /waypoints/{id} — PATCH-like 부분 수정. null 컬럼은 미변경. */
    @PutMapping("/{id}")
    public ApiResponse<WaypointSummary> update(
            HttpServletRequest request,
            @PathVariable Long id,
            @Valid @RequestBody WaypointUpdateRequest body) {
        JwtClaims claims = authSupport.required(request);
        return ApiResponse.ok(waypointService.update(claims, id, body));
    }

    /** DELETE /waypoints/{id} — hard delete (1차 MVP). step 참조 시 FK 충돌. */
    @DeleteMapping("/{id}")
    public ApiResponse<Void> delete(HttpServletRequest request, @PathVariable Long id) {
        JwtClaims claims = authSupport.required(request);
        waypointService.delete(claims, id);
        return ApiResponse.ok();
    }
}
