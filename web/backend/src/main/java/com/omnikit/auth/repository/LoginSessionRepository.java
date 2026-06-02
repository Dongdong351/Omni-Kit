package com.omnikit.auth.repository;

import com.omnikit.auth.entity.LoginSession;
import java.time.OffsetDateTime;
import java.util.Collection;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

public interface LoginSessionRepository extends JpaRepository<LoginSession, UUID> {

    Optional<LoginSession> findBySessionTokenHash(String sessionTokenHash);

    java.util.List<LoginSession> findAllByUserId(UUID userId);

    java.util.List<LoginSession> findAllByUserIdAndRevokedAtIsNull(UUID userId);

    /**
     * 단일 세션 정책 — 사용자의 모든 활성 세션을 일괄 revoke.
     *
     * <p>호출 측에서 새 세션 INSERT 직전에 호출 → 후입선출 보장.
     * N+1 회피용 modifying 쿼리. flushAutomatically/clearAutomatically 는 트랜잭션 끝에서 자동 처리.
     */
    @Modifying
    @Query("UPDATE LoginSession s SET s.revokedAt = :now, s.revokedReason = :reason "
         + "WHERE s.userId = :userId AND s.revokedAt IS NULL")
    int revokeAllByUserId(@Param("userId") UUID userId,
                          @Param("now") OffsetDateTime now,
                          @Param("reason") String reason);

    @Query("select max(s.lastSeenAt) from LoginSession s where s.deviceId = :deviceId")
    OffsetDateTime findMaxLastSeenAtByDeviceId(@Param("deviceId") UUID deviceId);

    /** 주어진 사용자들의 모든 세션. 세션관리 페이지 admin 뷰에서 2단계 쿼리로 사용. */
    List<LoginSession> findAllByUserIdIn(Collection<UUID> userIds);
}
