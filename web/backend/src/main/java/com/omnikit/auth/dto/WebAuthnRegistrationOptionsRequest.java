package com.omnikit.auth.dto;

import com.omnikit.device.entity.DeviceType;

/** AUTH-019 request. All fields are optional to tolerate the current web client bootstrap flow. */
public record WebAuthnRegistrationOptionsRequest(
        String installId,
        String deviceName,
        DeviceType deviceType) {
}
