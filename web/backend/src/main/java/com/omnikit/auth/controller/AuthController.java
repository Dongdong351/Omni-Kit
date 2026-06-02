package com.omnikit.auth.controller;

import com.omnikit.auth.dto.LoginRequest;
import com.omnikit.auth.dto.LoginResponse;
import com.omnikit.auth.dto.RevokeSessionRequest;
import com.omnikit.auth.dto.SessionListResponse;
import com.omnikit.auth.dto.SessionResponse;
import com.omnikit.auth.dto.SignupRequest;
import com.omnikit.auth.dto.SignupResponse;
import com.omnikit.auth.security.AccessTokenDenylist;
import com.omnikit.auth.security.AuthPrincipal;
import com.omnikit.auth.security.CurrentUser;
import com.omnikit.auth.service.AuthSessionService;
import com.omnikit.auth.service.AuthService;
import com.omnikit.common.jwt.JwtClaims;
import com.omnikit.common.jwt.JwtTokenProvider;
import com.omnikit.common.response.ApiResponse;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.validation.Valid;
import java.time.Duration;
import java.util.UUID;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseCookie;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.CookieValue;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PatchMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

/**
 * AUTH-001 회원가입 / AUTH-002 비밀번호 로그인.
 *
 * <p>MFA(AUTH-013~018)·WebAuthn(AUTH-019~022)은 별도 컨트롤러.
 */
@RestController
@RequestMapping("/api/v1/auth")
@RequiredArgsConstructor
public class AuthController {

    private final AuthService authService;
    private final AuthSessionService authSessionService;
    private final JwtTokenProvider jwtTokenProvider;
    private final AccessTokenDenylist denylist;

    /** AUTH-001: 자동 가입(operator·ACTIVE). 성공 시 201. */
    @PostMapping("/signup")
    public ResponseEntity<ApiResponse<SignupResponse>> signup(@Valid @RequestBody SignupRequest req) {
        SignupResponse body = authService.signup(req);
        return ResponseEntity.status(HttpStatus.CREATED).body(ApiResponse.ok(body));
    }

    /** AUTH-002: 비밀번호 로그인. WebAuthn 단계는 AUTH-021/022에서 이어짐. */
    @PostMapping("/login")
    public ResponseEntity<ApiResponse<LoginResponse>> login(@Valid @RequestBody LoginRequest req,
                                                            HttpServletRequest servletRequest) {
        AuthService.LoginResult result = authService.login(req, servletRequest);
        ResponseEntity.BodyBuilder response = ResponseEntity.ok();
        if (result.refreshToken() != null) {
            ResponseCookie cookie = ResponseCookie.from("refresh_token", result.refreshToken())
                    .httpOnly(true)
                    .secure(true)
                    .sameSite("Strict")
                    .path("/api/v1/auth/refresh")
                    .maxAge(Duration.ofHours(12))
                    .build();
            response.header(HttpHeaders.SET_COOKIE, cookie.toString());
        }
        return response.body(ApiResponse.ok(result.loginResponse()));
    }

    /** AUTH-004: refresh token rotation. */
    @PostMapping("/refresh")
    public ResponseEntity<ApiResponse<LoginResponse>> refresh(
            @CookieValue(name = "refresh_token", required = false) String refreshToken,
            @RequestHeader(name = "Authorization", required = false) String authorization) {
        AuthSessionService.RefreshResult result = authSessionService.refresh(refreshToken);
        revokeOldAccessTokenIfPresent(authorization);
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

    /** AUTH-005: session list. */
    @GetMapping("/sessions")
    public ApiResponse<SessionListResponse> sessions(@RequestParam(required = false) String userId,
                                                     @RequestParam(defaultValue = "false") boolean activeOnly,
                                                     @CurrentUser AuthPrincipal me) {
        return ApiResponse.ok(authSessionService.sessions(me, userId, activeOnly));
    }

    /** AUTH-006: admin session revoke. */
    @PatchMapping("/sessions/{sessionId}/revoke")
    public ApiResponse<SessionResponse> revokeSession(@PathVariable UUID sessionId,
                                                      @Valid @RequestBody RevokeSessionRequest req,
                                                      @CurrentUser AuthPrincipal me) {
        return ApiResponse.ok(authSessionService.revoke(sessionId, req, me));
    }

    /**
     * AUTH-003: 로그아웃. 현재 Access Token의 {@code jti}를 denylist에 등록.
     *
     * <p>1차 MVP는 Refresh Token rotation 미구현 (AUTH-022 이후 도입). 따라서 본 단계는
     * Access Token denylist만 수행하고, Access Token 자연 만료(15분)에 의존한다.
     */
    @PostMapping("/logout")
    public ApiResponse<Void> logout(@CurrentUser AuthPrincipal me) {
        denylist.revoke(me.jti(), me.expiresAt());
        return ApiResponse.ok();
    }

    private void revokeOldAccessTokenIfPresent(String authorization) {
        if (authorization == null || !authorization.startsWith("Bearer ")) {
            return;
        }
        try {
            JwtClaims claims = jwtTokenProvider.parse(authorization.substring("Bearer ".length()).trim());
            denylist.revoke(claims.jti(), claims.exp());
        } catch (RuntimeException ignored) {
            // Refresh token remains the authority; an invalid old access token does not block rotation.
        }
    }
}
