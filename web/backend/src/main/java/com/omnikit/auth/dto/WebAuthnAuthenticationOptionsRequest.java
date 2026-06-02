package com.omnikit.auth.dto;

import jakarta.validation.constraints.NotBlank;

/** AUTH-021 request. */
public record WebAuthnAuthenticationOptionsRequest(
        @NotBlank String siteCode,
        @NotBlank String employeeNumber) {
}
