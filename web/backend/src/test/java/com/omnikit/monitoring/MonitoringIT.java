package com.omnikit.monitoring;

import static org.assertj.core.api.Assertions.assertThat;

import com.omnikit.support.AbstractIntegrationTest;
import com.omnikit.support.HttpHelper;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.core.ParameterizedTypeReference;
import org.springframework.http.HttpMethod;
import org.springframework.http.ResponseEntity;

/** MON-001 GET /monitoring/status. */
class MonitoringIT extends AbstractIntegrationTest {

    @BeforeEach
    void setup() {
        fixtures.seedBasic();
    }

    @Test
    void admin_sees_full_status_with_postgres_and_redis_up() {
        String token = tokens.bearer(tokens.admin(
                fixtures.getAdminUserId(), fixtures.getSiteId(), fixtures.getSiteCode()));
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/monitoring/status", HttpMethod.GET,
                HttpHelper.get(token),
                new ParameterizedTypeReference<>() {});
        assertThat(res.getStatusCode().is2xxSuccessful()).isTrue();
        @SuppressWarnings("unchecked")
        Map<String, Object> data = (Map<String, Object>) res.getBody().get("data");
        assertThat(data.get("springBootStatus")).isEqualTo("UP");
        assertThat(data.get("postgresStatus")).isEqualTo("UP");
        assertThat(data.get("redisStatus")).isEqualTo("UP");
    }

    @Test
    void operator_forbidden() {
        String token = tokens.bearer(tokens.operator(
                fixtures.getOperatorUserId(), fixtures.getSiteId(), fixtures.getSiteCode(),
                List.of(fixtures.getGroupId())));
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/monitoring/status", HttpMethod.GET,
                HttpHelper.get(token),
                new ParameterizedTypeReference<>() {});
        assertThat(res.getStatusCode().value()).isEqualTo(403);
        @SuppressWarnings("unchecked")
        Map<String, Object> error = (Map<String, Object>) res.getBody().get("error");
        assertThat(error.get("code")).isEqualTo("AUTH_009");
    }
}
