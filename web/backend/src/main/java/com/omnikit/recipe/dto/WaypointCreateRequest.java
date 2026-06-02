package com.omnikit.recipe.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;
import java.math.BigDecimal;

public record WaypointCreateRequest(
        @NotBlank @Size(max = 100) String name,
        @NotNull BigDecimal posX,
        @NotNull BigDecimal posY,
        @NotNull BigDecimal posZ,
        @NotNull BigDecimal rotX,
        @NotNull BigDecimal rotY,
        @NotNull BigDecimal rotZ) {
}
