package com.omnikit.auth.security;

import com.omnikit.common.exception.DomainException;
import com.omnikit.common.exception.ErrorCode;
import com.omnikit.device.entity.Device;
import com.omnikit.device.entity.DeviceStatus;
import com.omnikit.device.entity.DeviceType;
import com.omnikit.device.repository.DeviceRepository;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import lombok.RequiredArgsConstructor;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;
import org.springframework.util.AntPathMatcher;
import org.springframework.web.servlet.HandlerInterceptor;

/** D8 device guard for dangerous APIs. */
@Component
@RequiredArgsConstructor
public class AuthSessionGuard implements HandlerInterceptor {

    private static final AntPathMatcher PATH_MATCHER = new AntPathMatcher();

    private final DeviceRepository deviceRepository;

    /** 로컬 개발용 우회 — WebAuthn/device 검증 전체 스킵. 운영에는 false 유지. */
    @Value("${omnikit.security.dev-skip-device-check:false}")
    private boolean devSkipDeviceCheck;

    @Override
    public boolean preHandle(HttpServletRequest request, HttpServletResponse response, Object handler) {
        String method = request.getMethod();
        String path = request.getRequestURI();
        if ("OPTIONS".equalsIgnoreCase(method)) {
            return true;
        }

        AuthPrincipal me = AuthContext.get();
        if (me == null) {
            throw new DomainException(ErrorCode.AUTH_002, "Authenticated session required");
        }

        // dev-skip 옵션 — 인증된 세션이면 device/WebAuthn 검증 우회.
        if (devSkipDeviceCheck) {
            return true;
        }

        // ⚠ 시현용 우회 — Linux 데스크톱(Ubuntu 등) 클라이언트는 OS platform authenticator
        // (Windows Hello / Touch ID 등) 부재로 Chrome 의 WebAuthn 흐름이 동작 X. 시현 환경에서
        // 우분투 접속을 허용하기 위해 User-Agent 기반으로 WebAuthn/device 검증을 우회한다.
        //
        // 실 서비스에서는 USB 보안키(YubiKey 등) 또는 휴대폰 hybrid 인증을 사용해야 한다.
        // 시현 종료 후 본 분기는 제거 또는 환경 변수로 게이팅 필요.
        //
        // Android 의 User-Agent 도 "Linux" 토큰을 포함하므로 명시적 제외 (operator MOBILE 정책 영향 방지).
        if (isLinuxDesktopUserAgent(request)) {
            return true;
        }

        if (isBootstrapPath(method, path)) {
            return true;
        }

        // operator: path 차원의 모바일 전용 whitelist 는 유지 (관리 API 차단). 그 외엔 admin/manager 와
        // 동일하게 WebAuthn credential + device 검증을 강제한다 (정책 2026-05-20 — 모든 role 하드웨어 락).
        if (me.isOperator() && !isOperatorAllowedPath(method, path)) {
            throw new DomainException(ErrorCode.MOBILE_002, "operator path not allowed");
        }

        // 모든 role 공통 — WebAuthn credential → site → APPROVED → type 검증.
        if (me.webauthnCredentialId() == null || me.webauthnCredentialId().isBlank()) {
            throw new DomainException(ErrorCode.CLIENT_005, "WebAuthn-authenticated session required");
        }

        Device device = deviceRepository.findByWebauthnCredentialId(me.webauthnCredentialId())
                .orElseThrow(() -> new DomainException(ErrorCode.CLIENT_005));
        if (!device.getSiteId().equals(me.siteId())) {
            throw new DomainException(ErrorCode.CLIENT_005, "device site mismatch");
        }
        if (device.getStatus() != DeviceStatus.APPROVED) {
            throw new DomainException(ErrorCode.CLIENT_005, "device is not approved");
        }
        if (!isDeviceTypeAllowed(device.getDeviceType(), me)) {
            throw new DomainException(ErrorCode.MOBILE_002);
        }
        return true;
    }

    private boolean isBootstrapPath(String method, String path) {
        return (("GET".equalsIgnoreCase(method) || "PATCH".equalsIgnoreCase(method))
                && "/api/v1/auth/me".equals(path))
                || ("POST".equalsIgnoreCase(method) && "/api/v1/auth/logout".equals(path))
                || PATH_MATCHER.match("/api/v1/auth/webauthn/registration/**", path)
                || PATH_MATCHER.match("/api/v1/auth/webauthn/authentication/**", path)
                || ("GET".equalsIgnoreCase(method) && "/api/v1/client-devices/me".equals(path))
                // CLIENT-014: 사용자가 자신의 REVOKED 기기 재승인 요청 — WebAuthn 통과 전 상태에서 호출 허용.
                || ("POST".equalsIgnoreCase(method)
                    && PATH_MATCHER.match("/api/v1/client-devices/*/request-reapproval", path));
    }

    private boolean isOperatorAllowedPath(String method, String path) {
        if (isBootstrapPath(method, path)) {
            return true;
        }
        if ("GET".equalsIgnoreCase(method) && "/api/v1/auth/sessions".equals(path)) {
            return true;
        }
        if ("PATCH".equalsIgnoreCase(method) && PATH_MATCHER.match("/api/v1/auth/sessions/**", path)) {
            return true;
        }
        if (("GET".equalsIgnoreCase(method) || "PATCH".equalsIgnoreCase(method))
                && PATH_MATCHER.match("/api/v1/alerts/**", path)) {
            return true;
        }
        if ("GET".equalsIgnoreCase(method)
                && ("/api/v1/robots".equals(path)
                || PATH_MATCHER.match("/api/v1/robots/*", path)
                || PATH_MATCHER.match("/api/v1/robots/*/status", path))) {
            return true;
        }
        if ("POST".equalsIgnoreCase(method)
                && (PATH_MATCHER.match("/api/v1/robots/*/stop", path)
                || "/api/v1/robots/batch/stop".equals(path))) {
            return true;
        }
        if ("GET".equalsIgnoreCase(method)
                && ("/api/v1/recipes".equals(path) || PATH_MATCHER.match("/api/v1/recipes/*", path))) {
            return true;
        }
        if ("POST".equalsIgnoreCase(method) && PATH_MATCHER.match("/api/v1/recipes/*/execute", path)) {
            return true;
        }
        return "GET".equalsIgnoreCase(method)
                && ("/api/v1/executions".equals(path) || PATH_MATCHER.match("/api/v1/executions/*", path));
    }

    /**
     * ⚠ 시현용 우회 — User-Agent 가 Linux 데스크톱인지 판정. Android 는 제외.
     * 운영 시 제거 또는 ENV 플래그로 게이팅 필요.
     */
    private boolean isLinuxDesktopUserAgent(HttpServletRequest request) {
        String ua = request.getHeader("User-Agent");
        if (ua == null) return false;
        return ua.contains("Linux") && !ua.contains("Android");
    }

    private boolean isDeviceTypeAllowed(DeviceType deviceType, AuthPrincipal me) {
        // operator는 MOBILE 전용 — PC/TABLET으로 접근 불가 (manager 흐름에서는 도달 안 함, 안전망)
        if (me.isOperator()) {
            return deviceType == DeviceType.MOBILE;
        }
        // manager/admin은 모든 디바이스 허용
        return true;
    }
}
