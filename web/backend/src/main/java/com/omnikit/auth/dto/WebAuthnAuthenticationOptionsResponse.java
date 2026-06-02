package com.omnikit.auth.dto;

import com.fasterxml.jackson.databind.JsonNode;

/** AUTH-021 response. */
public record WebAuthnAuthenticationOptionsResponse(
        String challengeId,
        JsonNode publicKey) {
}
