package com.omnikit.recipe.dto;

import com.fasterxml.jackson.annotation.JsonInclude;
import java.math.BigDecimal;
import java.time.OffsetDateTime;
import java.util.UUID;

/** 작업 좌표 (waypoint) 응답 1행 — 사이트 스코프 풀. */
@JsonInclude(JsonInclude.Include.ALWAYS)
public record WaypointSummary(
        // Long Snowflake ID 는 JS Number 안전범위(2^53) 초과로 정밀도 손실 → String 직렬화.
        String waypointId,
        String siteId,
        String name,
        BigDecimal posX,
        BigDecimal posY,
        BigDecimal posZ,
        BigDecimal rotX,
        BigDecimal rotY,
        BigDecimal rotZ,
        UUID createdBy,
        String createdByName,
        OffsetDateTime createdAt) {
}
