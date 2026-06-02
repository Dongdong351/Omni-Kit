package com.omnikit.mfa.controller;

import com.omnikit.auth.dto.LoginResponse;
import com.omnikit.auth.security.AuthPrincipal;
import com.omnikit.auth.security.CurrentUser;
import com.omnikit.common.response.ApiResponse;
import com.omnikit.mfa.dto.ConfirmTotpRequest;
import com.omnikit.mfa.dto.ConfirmTotpResponse;
import com.omnikit.mfa.dto.MfaChallengeVerifyRequest;
import com.omnikit.mfa.dto.MfaFactorListResponse;
import com.omnikit.mfa.dto.RotateRecoveryCodesResponse;
import com.omnikit.mfa.dto.SetupTotpRequest;
import com.omnikit.mfa.dto.SetupTotpResponse;
import com.omnikit.mfa.service.MfaChallengeService;
import com.omnikit.mfa.service.MfaService;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.validation.Valid;
import java.time.Duration;
import java.util.UUID;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpHeaders;
import org.springframework.http.ResponseCookie;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

/** AUTH-013~018 — admin MFA. */
@RestController
@RequestMapping("/api/v1/auth/mfa")
@RequiredArgsConstructor
public class MfaController {

    private final MfaService mfaService;
    private final MfaChallengeService mfaChallengeService;

    @GetMapping("/factors")
    public ApiResponse<MfaFactorListResponse> factors(@CurrentUser AuthPrincipal me) {
        return ApiResponse.ok(mfaService.listFactors(me));
    }

    @PostMapping("/totp/setup")
    public ApiResponse<SetupTotpResponse> setupTotp(
            @RequestBody(required = false) SetupTotpRequest req,
            @CurrentUser AuthPrincipal me) {
        return ApiResponse.ok(mfaService.setupTotp(me, req));
    }

    @PostMapping("/totp/confirm")
    public ApiResponse<ConfirmTotpResponse> confirmTotp(
            @Valid @RequestBody ConfirmTotpRequest req,
            @CurrentUser AuthPrincipal me) {
        return ApiResponse.ok(mfaService.confirmTotp(me, req));
    }

    @DeleteMapping("/factors/{factorId}")
    public ApiResponse<Void> removeFactor(@PathVariable UUID factorId, @CurrentUser AuthPrincipal me) {
        mfaService.removeFactor(me, factorId);
        return ApiResponse.ok();
    }

    @PostMapping("/recovery-codes/rotate")
    public ApiResponse<RotateRecoveryCodesResponse> rotateRecoveryCodes(@CurrentUser AuthPrincipal me) {
        return ApiResponse.ok(mfaService.rotateRecoveryCodes(me));
    }

    @PostMapping("/challenge/verify")
    public ResponseEntity<ApiResponse<LoginResponse>> verifyChallenge(
            @Valid @RequestBody MfaChallengeVerifyRequest req,
            HttpServletRequest servletRequest) {
        MfaChallengeService.AuthenticationResult result = mfaChallengeService.verifyChallenge(req, servletRequest);
        ResponseEntity.BodyBuilder response = ResponseEntity.ok();
        if (result.refreshToken() != null) {
            ResponseCookie cookie = ResponseCookie.from("refresh_token", result.refreshToken())
                    .httpOnly(true)
                    .secure(true)
                    .sameSite("Strict")
                    .path("/api/v1/auth/refresh")
                    .maxAge(Duration.ofDays(30))
                    .build();
            response.header(HttpHeaders.SET_COOKIE, cookie.toString());
        }
        return response.body(ApiResponse.ok(result.loginResponse()));
    }
}
