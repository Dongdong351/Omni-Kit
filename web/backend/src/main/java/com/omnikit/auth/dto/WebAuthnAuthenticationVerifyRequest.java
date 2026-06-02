package com.omnikit.auth.dto;

import com.fasterxml.jackson.databind.JsonNode;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;

/** AUTH-022 request. */
public record WebAuthnAuthenticationVerifyRequest(
        @NotBlank String challengeId,
        @NotNull JsonNode credential) {
}
