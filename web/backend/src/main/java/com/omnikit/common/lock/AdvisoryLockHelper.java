package com.omnikit.common.lock;

import com.omnikit.common.exception.DomainException;
import com.omnikit.common.exception.ErrorCode;
import java.util.function.Supplier;
import lombok.RequiredArgsConstructor;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

/**
 * 로봇 단위 advisory lock (정책 P-CMN-03).
 *
 * <p>{@code pg_try_advisory_xact_lock(robotId)} 으로 같은 robotId 의 모션·하드웨어 구성 변경 명령을 직렬화한다.
 * 트랜잭션 끝나면 자동 해제. lock 획득 실패는 {@code ROBOT_002} 로 즉시 거부.
 *
 * <p>호출은 반드시 트랜잭션 내부에서 발생해야 한다. {@code REQUIRES_NEW} 로 별도 트랜잭션을 강제하지 않는 이유는
 * 호출 측 서비스가 SIMULATED dispatch + user_log 까지 하나의 TX 로 묶기 때문 (정책 P-CMN-08 일관성).
 */
@Component
@RequiredArgsConstructor
public class AdvisoryLockHelper {

    private final JdbcTemplate jdbcTemplate;

    @Transactional(propagation = Propagation.REQUIRED)
    public <T> T runWithRobotLock(long robotId, Supplier<T> action) {
        Boolean acquired = jdbcTemplate.queryForObject(
                "SELECT pg_try_advisory_xact_lock(?)",
                Boolean.class,
                robotId);
        if (!Boolean.TRUE.equals(acquired)) {
            throw new DomainException(ErrorCode.ROBOT_002, "Robot is busy; advisory lock not acquired");
        }
        return action.get();
    }
}
