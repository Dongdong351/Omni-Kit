package com.omnikit.auth.security;

import java.lang.annotation.ElementType;
import java.lang.annotation.Retention;
import java.lang.annotation.RetentionPolicy;
import java.lang.annotation.Target;

/**
 * 컨트롤러 메서드 파라미터에 인증 주체({@link AuthPrincipal})를 주입한다.
 *
 * <pre>
 *   public ApiResponse&lt;MeResponse&gt; me(&#64;CurrentUser AuthPrincipal me) { ... }
 * </pre>
 *
 * <p>{@link JwtAuthFilter}가 {@link AuthContext}를 채운 뒤
 * {@code AuthPrincipalArgumentResolver}가 본 어노테이션을 읽어 주입한다.
 */
@Target(ElementType.PARAMETER)
@Retention(RetentionPolicy.RUNTIME)
public @interface CurrentUser {
}
