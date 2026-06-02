package com.omnikit;

import com.omnikit.support.AbstractIntegrationTest;
import org.junit.jupiter.api.Test;

/**
 * 컨텍스트 로드 + 스키마 정합 검증.
 *
 * <p>Postgres 18 + Redis 7 (Testcontainers) 로 부팅 → omni-kit.sql 자동 적용 → JPA {@code ddl-auto=validate}
 * 가 모든 엔티티 컬럼·타입 정합을 검사한다.
 */
class OmnikitApplicationTests extends AbstractIntegrationTest {

    @Test
    void contextLoads() {
        // @SpringBootTest 가 context 를 부팅한 시점에 schema validation,
        // 모든 @Service · @Component 등록까지 검증.
    }
}
