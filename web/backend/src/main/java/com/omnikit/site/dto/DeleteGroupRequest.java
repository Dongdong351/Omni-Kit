package com.omnikit.site.dto;

import jakarta.validation.constraints.NotBlank;

/** SITE-024 request. */
public record DeleteGroupRequest(@NotBlank String confirmText) {
}
