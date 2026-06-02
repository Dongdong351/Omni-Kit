package com.omnikit.config;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.security.crypto.bcrypt.BCryptPasswordEncoder;
import org.springframework.security.crypto.password.PasswordEncoder;

/**
 * BCrypt 비밀번호 인코더 (정책 user-2-d, strength 12).
 *
 * <p>Spring Security 전체 의존성 없이 {@code spring-security-crypto}만 사용한다.
 */
@Configuration
public class PasswordEncoderConfig {

    @Bean
    public PasswordEncoder passwordEncoder(@Value("${auth.bcrypt.strength:12}") int strength) {
        return new BCryptPasswordEncoder(strength);
    }
}
