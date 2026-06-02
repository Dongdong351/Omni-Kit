package com.omnikit.auth.security;

/**
 * 요청 스레드별 인증 주체 홀더. {@link JwtAuthFilter}가 설정하고 컨트롤러/서비스에서 읽는다.
 *
 * <p>servlet thread-per-request 환경에서만 안전. WebFlux/async 환경 도입 시 재설계 필요.
 */
public final class AuthContext {

    private static final ThreadLocal<AuthPrincipal> HOLDER = new ThreadLocal<>();

    private AuthContext() {}

    public static void set(AuthPrincipal principal) {
        HOLDER.set(principal);
    }

    public static AuthPrincipal get() {
        return HOLDER.get();
    }

    public static AuthPrincipal require() {
        AuthPrincipal p = HOLDER.get();
        if (p == null) {
            throw new IllegalStateException("AuthContext is empty — JwtAuthFilter did not populate it");
        }
        return p;
    }

    public static void clear() {
        HOLDER.remove();
    }
}
