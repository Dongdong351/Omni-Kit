package com.omnikit.recipe.dto;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.omnikit.recipe.entity.MotionType;
import java.math.BigDecimal;

/**
 * 단계 응답 표현 — recipe 단일 행을 source/home/target 단계처럼 펼쳐 보여주는 호환용 DTO.
 *
 * <p>{@code waypointId} 는 FK. {@code waypointName}/{@code posX..rotZ} 는 응답 편의 — request 에서는 무시.
 * 1차 MVP는 {@code editorMode="SEQUENTIAL"} 만 지원. {@code stepOrder} 는 recipe 내 정렬 인덱스.
 *
 * <p>{@code actionType} 자유 라벨 (예: PICK/PLACE/HOME/MOVE).
 * {@code motionType} 은 {@code MOVEL}/{@code MOVEJ} 또는 null (정지·그립·대기 등 무이동 액션).
 */
@JsonInclude(JsonInclude.Include.ALWAYS)
public record JobStepDto(
        // Long Snowflake ID 는 JS Number 정밀도 한계로 String 직렬화 (waypointId / stepId 동일).
        String stepId,
        Integer stepOrder,
        String name,
        String actionType,
        MotionType motionType,
        String waypointId,
        String waypointName,
        BigDecimal posX,
        BigDecimal posY,
        BigDecimal posZ,
        BigDecimal rotX,
        BigDecimal rotY,
        BigDecimal rotZ) {
}
