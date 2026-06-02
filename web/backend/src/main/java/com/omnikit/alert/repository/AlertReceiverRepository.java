package com.omnikit.alert.repository;

import com.omnikit.alert.entity.AlertReceiver;
import java.util.Collection;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

public interface AlertReceiverRepository extends JpaRepository<AlertReceiver, Long> {

    @Query("""
            select receiver
            from AlertReceiver receiver
            join Alert alert on alert.alertId = receiver.alertId
            where receiver.userId = :userId
              and (:alertType is null or alert.alertType = :alertType)
              and (:isRead is null or receiver.read = :isRead)
            order by receiver.alertReceiverId desc
            """)
    List<AlertReceiver> findFilteredByUserId(
            @Param("userId") UUID userId,
            @Param("alertType") String alertType,
            @Param("isRead") Boolean isRead,
            Pageable pageable);

    List<AlertReceiver> findAllByAlertIdInAndUserId(Collection<Long> alertIds, UUID userId);

    Optional<AlertReceiver> findByAlertIdAndUserId(Long alertId, UUID userId);

    @Modifying
    @Query(value = "LOCK TABLE alert_receiver IN EXCLUSIVE MODE", nativeQuery = true)
    void lockAlertReceiverTable();

    @Query(value = "SELECT COALESCE(MAX(alert_receiver_id), 0) FROM alert_receiver", nativeQuery = true)
    Long findMaxAlertReceiverId();
}
