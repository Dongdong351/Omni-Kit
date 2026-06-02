package com.omnikit.robot.service;

import jakarta.persistence.EntityManager;
import jakarta.persistence.PersistenceContext;
import java.time.OffsetDateTime;
import java.util.List;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

/**
 * Free Drive 자동 해제 워커 (정책 RG-5).
 *
 * <p>5초 주기로 {@code robot_status WHERE free_drive_active=true AND free_drive_expires_at < now()}
 * 폴링 (부분 인덱스 {@code ix_robot_status_free_drive_expiry} 활용). 만료 발견된 각 robotId 에 대해
 * {@link FreeDriveService#autoDisableExpired} 를 호출 — row-level lock 으로 race 보호.
 *
 * <p>E-Stop / 연결 해제 트리거는 본 워커가 아닌 이벤트 핸들러에서 즉시 동일 메서드 호출 (1차 MVP 는 폴링만).
 * MQTT disable 발행은 SIMULATED 어댑터 도입 시 통합 — 현재는 DB 갱신 + audit 만.
 */
@Component
@RequiredArgsConstructor
@Slf4j
public class FreeDriveAutoDisableWorker {

    private final FreeDriveService freeDriveService;

    @PersistenceContext
    private EntityManager entityManager;

    @Scheduled(fixedDelayString = "${robot.free-drive.auto-disable-poll-seconds:5}000")
    public void sweep() {
        List<Long> expiredIds = findExpired();
        if (expiredIds.isEmpty()) return;
        log.debug("FreeDrive sweep — {} expired robots", expiredIds.size());
        for (Long robotId : expiredIds) {
            try {
                freeDriveService.autoDisableExpired(robotId);
            } catch (Exception e) {
                log.warn("FreeDrive auto-disable failed robotId={}: {}", robotId, e.getMessage());
            }
        }
    }

    @Transactional(readOnly = true, propagation = Propagation.REQUIRES_NEW)
    public List<Long> findExpired() {
        @SuppressWarnings("unchecked")
        List<Number> rows = entityManager.createNativeQuery(
                "SELECT robot_id FROM robot_status "
                        + "WHERE free_drive_active = true AND free_drive_expires_at < :now")
                .setParameter("now", OffsetDateTime.now())
                .getResultList();
        return rows.stream().map(Number::longValue).toList();
    }
}
