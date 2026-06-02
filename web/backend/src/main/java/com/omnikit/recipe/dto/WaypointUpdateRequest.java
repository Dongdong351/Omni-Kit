package com.omnikit.recipe.dto;

import jakarta.validation.constraints.Size;
import java.math.BigDecimal;

/** PATCH-like — null 인 필드는 미변경. */
public record WaypointUpdateRequest(
        @Size(max = 100) String name,
        BigDecimal posX,
        BigDecimal posY,
        BigDecimal posZ,
        BigDecimal rotX,
        BigDecimal rotY,
        BigDecimal rotZ) {
}
