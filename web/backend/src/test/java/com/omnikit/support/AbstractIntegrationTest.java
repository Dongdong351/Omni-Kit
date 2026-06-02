package com.omnikit.support;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.omnikit.OmnikitBackendApplication;
import org.junit.jupiter.api.BeforeEach;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.web.client.TestRestTemplate;
import org.springframework.boot.test.web.server.LocalServerPort;
import org.springframework.context.annotation.Import;
import org.springframework.jdbc.core.JdbcTemplate;
import com.omnikit.websocket.handler.AlertWsHandler;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.test.context.jdbc.Sql;
import org.springframework.test.context.jdbc.SqlConfig;
import org.testcontainers.containers.GenericContainer;
import org.testcontainers.containers.PostgreSQLContainer;
import org.testcontainers.junit.jupiter.Testcontainers;
import org.testcontainers.utility.DockerImageName;
import org.testcontainers.utility.MountableFile;

/**
 * 통합 테스트 추상 기반.
 *
 * <p>JVM 당 Postgres 18 + Redis 7 컨테이너 1쌍 공유. {@code omni-kit.sql} 을 init script 로 자동 로드 →
 * JPA {@code ddl-auto=validate} 검증. 매 테스트 직전 {@code cleanup.sql} 로 data truncate (스키마 유지).
 *
 * <p>Docker 가 없으면 {@code @Testcontainers(disabledWithoutDocker=true)} 로 자동 skip.
 */
@SpringBootTest(
        classes = OmnikitBackendApplication.class,
        webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT,
        properties = {
                "spring.autoconfigure.exclude=",
                "omnikit.security.dev-skip-device-check=true"
        })
@Import(TestSupportConfig.class)
@ActiveProfiles("test")
@Testcontainers(disabledWithoutDocker = true)
@Sql(scripts = "/cleanup.sql", config = @SqlConfig(transactionMode = SqlConfig.TransactionMode.ISOLATED))
public abstract class AbstractIntegrationTest {

    static final PostgreSQLContainer<?> POSTGRES = new PostgreSQLContainer<>(
            DockerImageName.parse("postgres:18-alpine"))
            .withDatabaseName("omnikit")
            .withUsername("omnikit")
            .withPassword("omnikit")
            .withCopyFileToContainer(
                    MountableFile.forClasspathResource("omni-kit.sql"),
                    "/docker-entrypoint-initdb.d/01-schema.sql")
            .withReuse(true);

    @SuppressWarnings("resource")
    static final GenericContainer<?> REDIS = new GenericContainer<>(
            DockerImageName.parse("redis:7-alpine"))
            .withExposedPorts(6379)
            .withReuse(true);

    static {
        org.junit.jupiter.api.Assumptions.assumeTrue(
                org.testcontainers.DockerClientFactory.instance().isDockerAvailable(),
                "Docker not available — integration tests skipped");
        POSTGRES.start();
        REDIS.start();
    }

    @DynamicPropertySource
    static void registerProps(DynamicPropertyRegistry registry) {
        registry.add("spring.datasource.url", POSTGRES::getJdbcUrl);
        registry.add("spring.datasource.username", POSTGRES::getUsername);
        registry.add("spring.datasource.password", POSTGRES::getPassword);
        registry.add("spring.data.redis.host", REDIS::getHost);
        registry.add("spring.data.redis.port", () -> REDIS.getMappedPort(6379));
    }

    @MockitoBean
    protected AlertWsHandler alertWsHandler;

    @LocalServerPort
    protected int port;

    @Autowired
    protected TestRestTemplate restTemplate;

    @Autowired
    protected JdbcTemplate jdbcTemplate;

    @Autowired
    protected ObjectMapper objectMapper;

    @Autowired
    protected TestFixtures fixtures;

    @Autowired
    protected TestJwtIssuer tokens;

    @BeforeEach
    void resetFixtures() {
        fixtures.reset();
    }

    protected String baseUrl() {
        return "http://localhost:" + port + "/api/v1";
    }
}
