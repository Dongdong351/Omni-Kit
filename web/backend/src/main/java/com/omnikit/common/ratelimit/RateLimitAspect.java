package com.omnikit.common.ratelimit;

import com.omnikit.common.auth.AuthSupport;
import com.omnikit.common.jwt.JwtClaims;
import jakarta.servlet.http.HttpServletRequest;
import lombok.RequiredArgsConstructor;
import org.aspectj.lang.ProceedingJoinPoint;
import org.aspectj.lang.annotation.Around;
import org.aspectj.lang.annotation.Aspect;
import org.aspectj.lang.reflect.MethodSignature;
import org.springframework.stereotype.Component;
import org.springframework.web.context.request.RequestContextHolder;
import org.springframework.web.context.request.ServletRequestAttributes;

/**
 * {@link RateLimit} 어노테이션 처리 AOP.
 *
 * <p>{@code owner} 우선순위:
 * <ol>
 *   <li>현재 요청의 JWT.userId (있으면)</li>
 *   <li>그렇지 않으면 remoteAddr</li>
 * </ol>
 *
 * <p>본 AOP 는 {@code @RateLimit} 가 붙은 메서드 호출 전에 {@link RateLimitService#enforce} 를 1회 호출한다.
 */
@Aspect
@Component
@RequiredArgsConstructor
public class RateLimitAspect {

    private final RateLimitService rateLimitService;
    private final AuthSupport authSupport;

    @Around("@annotation(com.omnikit.common.ratelimit.RateLimit) || @within(com.omnikit.common.ratelimit.RateLimit)")
    public Object intercept(ProceedingJoinPoint pjp) throws Throwable {
        RateLimit meta = resolveAnnotation(pjp);
        if (meta != null) {
            String owner = resolveOwner();
            rateLimitService.enforce(meta.name(), owner, meta.windowSeconds(), meta.maxRequests());
        }
        return pjp.proceed();
    }

    private RateLimit resolveAnnotation(ProceedingJoinPoint pjp) {
        MethodSignature sig = (MethodSignature) pjp.getSignature();
        RateLimit onMethod = sig.getMethod().getAnnotation(RateLimit.class);
        if (onMethod != null) return onMethod;
        return sig.getMethod().getDeclaringClass().getAnnotation(RateLimit.class);
    }

    private String resolveOwner() {
        ServletRequestAttributes attrs = (ServletRequestAttributes) RequestContextHolder.getRequestAttributes();
        if (attrs == null) return "anon";
        HttpServletRequest request = attrs.getRequest();
        try {
            JwtClaims claims = authSupport.required(request);
            return claims.userId().toString();
        } catch (Exception ignored) {
            String fwd = request.getHeader("X-Forwarded-For");
            if (fwd != null && !fwd.isBlank()) return fwd.split(",")[0].trim();
            return request.getRemoteAddr() != null ? request.getRemoteAddr() : "anon";
        }
    }
}
