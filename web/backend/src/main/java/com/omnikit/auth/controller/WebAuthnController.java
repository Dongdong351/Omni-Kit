package com.omnikit.auth.controller;

import com.omnikit.auth.dto.LoginResponse;
import com.omnikit.auth.dto.WebAuthnAuthenticationOptionsRequest;
import com.omnikit.auth.dto.WebAuthnAuthenticationOptionsResponse;
import com.omnikit.auth.dto.WebAuthnAuthenticationVerifyRequest;
import com.omnikit.auth.dto.WebAuthnRegistrationOptionsRequest;
import com.omnikit.auth.dto.WebAuthnRegistrationOptionsResponse;
import com.omnikit.auth.dto.WebAuthnRegistrationResponse;
import com.omnikit.auth.dto.WebAuthnRegistrationVerifyRequest;
import com.omnikit.auth.security.AuthPrincipal;
import com.omnikit.auth.security.CurrentUser;
import com.omnikit.auth.service.WebAuthnService;
import com.omnikit.common.response.ApiResponse;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.validation.Valid;
import java.time.Duration;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpHeaders;
import org.springframework.http.ResponseCookie;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

/** AUTH-019 / 020 / 021 / 022. */
@RestController
@RequestMapping("/api/v1/auth/webauthn")
@RequiredArgsConstructor
public class WebAuthnController {

    private final WebAuthnService webAuthnService;

    @PostMapping("/registration/options")
    public ApiResponse<WebAuthnRegistrationOptionsResponse> registrationOptions(
            @RequestBody(required = false) WebAuthnRegistrationOptionsRequest req,
            @CurrentUser AuthPrincipal me) {
        WebAuthnRegistrationOptionsRequest body = req == null
                ? new WebAuthnRegistrationOptionsRequest(null, null, null)
                : req;
        return ApiResponse.ok(webAuthnService.registrationOptions(body, me));
    }

    @PostMapping("/registration/verify")
    public ApiResponse<WebAuthnRegistrationResponse> registrationVerify(
            @Valid @RequestBody WebAuthnRegistrationVerifyRequest req,
            @CurrentUser AuthPrincipal me) {
        return ApiResponse.ok(webAuthnService.registrationVerify(req, me));
    }

    @PostMapping("/authentication/options")
    public ApiResponse<WebAuthnAuthenticationOptionsResponse> authenticationOptions(
            @Valid @RequestBody WebAuthnAuthenticationOptionsRequest req) {
        return ApiResponse.ok(webAuthnService.authenticationOptions(req));
    }

    @PostMapping("/authentication/verify")
    public ResponseEntity<ApiResponse<LoginResponse>> authenticationVerify(
            @Valid @RequestBody WebAuthnAuthenticationVerifyRequest req,
            HttpServletRequest servletRequest) {
        WebAuthnService.AuthenticationResult result = webAuthnService.authenticationVerify(req, servletRequest);
        ResponseCookie cookie = ResponseCookie.from("refresh_token", result.refreshToken())
                .httpOnly(true)
                .secure(true)
                .sameSite("Strict")
                .path("/api/v1/auth/refresh")
                .maxAge(Duration.ofHours(12))
                .build();
        return ResponseEntity.ok()
                .header(HttpHeaders.SET_COOKIE, cookie.toString())
                .body(ApiResponse.ok(result.loginResponse()));
    }
}
