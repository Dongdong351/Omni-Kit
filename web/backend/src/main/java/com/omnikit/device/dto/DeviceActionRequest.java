package com.omnikit.device.dto;

import jakarta.validation.constraints.NotBlank;

/** Confirmed admin action request for CLIENT-005/006/011/012/013. */
public record DeviceActionRequest(
        @NotBlank String confirmText,
        String memo,
        String reason) {
}
