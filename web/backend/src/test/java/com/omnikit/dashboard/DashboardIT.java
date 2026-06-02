package com.omnikit.dashboard;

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

/** DASH-001 GET /dashboard/summary. */
class DashboardIT extends AbstractIntegrationTest {

    @BeforeEach
    void setup() {
        fixtures.seedBasic();
    }

    @Test
    void summary_admin_returns_robots_and_status() {
        String token = tokens.bearer(tokens.admin(
                fixtures.getAdminUserId(), fixtures.getSiteId(), fixtures.getSiteCode()));
        ResponseEntity<Map<String, Object>> res = restTemplate.exchange(
                baseUrl() + "/dashboard/summary", HttpMethod.GET,
                HttpHelper.get(token),
                new ParameterizedTypeReference<>() {});
        assertThat(res.getStatusCode().is2xxSuccessful()).isTrue();
        @SuppressWarnings("unchecked")
        Map<String, Object> data = (Map<String, Object>) res.getBody().get("data");
        assertThat(data.get("selectedRobotId")).isNotNull();
        @SuppressWarnings("unchecked")
        List<Map<String, Object>> robots = (List<Map<String, Object>>) data.get("robots");
        assertThat(robots).hasSize(1);
        assertThat(data.get("currentRobotStatus")).isNotNull();
    }
}
