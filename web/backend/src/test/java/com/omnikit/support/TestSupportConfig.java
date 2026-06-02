package com.omnikit.support;

import javax.sql.DataSource;
import org.springframework.boot.test.context.TestConfiguration;
import org.springframework.context.annotation.Bean;
import org.springframework.jdbc.core.JdbcTemplate;

/**
 * 테스트 보조 빈. JdbcTemplate auto-config 가 어떤 이유로든 누락될 경우의 안전망.
 */
@TestConfiguration
public class TestSupportConfig {

    @Bean
    public JdbcTemplate testJdbcTemplate(DataSource dataSource) {
        return new JdbcTemplate(dataSource);
    }
}
