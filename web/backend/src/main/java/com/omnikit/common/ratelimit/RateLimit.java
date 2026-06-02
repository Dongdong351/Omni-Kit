package com.omnikit.common.ratelimit;

import java.lang.annotation.ElementType;
import java.lang.annotation.Retention;
import java.lang.annotation.RetentionPolicy;
import java.lang.annotation.Target;

/**
 * Redis 기반 sliding window 카운터를 적용한다 (정책 P-CMN-13).
 *
 * <p>스코프 키: {@code rate:{name}:{userId}}. 초과 시 {@code SYS_002}.
 * 컨트롤러 메서드 또는 클래스에 부착.
 */
@Target({ElementType.METHOD, ElementType.TYPE})
@Retention(RetentionPolicy.RUNTIME)
public @interface RateLimit {

    /** 카운터 이름 (예: "login", "robot.command"). */
    String name();

    /** 윈도우 길이(초). */
    int windowSeconds() default 60;

    /** 윈도우 내 최대 호출 수. */
    int maxRequests() default 30;
}
