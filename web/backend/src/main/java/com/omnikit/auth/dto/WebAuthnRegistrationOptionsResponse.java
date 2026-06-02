package com.omnikit.auth.dto;

import com.fasterxml.jackson.databind.JsonNode;

/** AUTH-019 response. */
public record WebAuthnRegistrationOptionsResponse(
        String challengeId,
        JsonNode publicKey) {
}
