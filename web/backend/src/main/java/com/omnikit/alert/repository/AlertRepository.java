package com.omnikit.alert.repository;

import com.omnikit.alert.entity.Alert;
import java.util.Collection;
import java.util.List;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

public interface AlertRepository extends JpaRepository<Alert, Long> {

    List<Alert> findAllByAlertIdIn(Collection<Long> alertIds);

    List<Alert> findTop50BySenderIdAndAlertTypeOrderByCreatedAtDesc(String senderId, String alertType);

    @Modifying
    @Query(value = "LOCK TABLE alert IN EXCLUSIVE MODE", nativeQuery = true)
    void lockAlertTable();

    @Query(value = "SELECT COALESCE(MAX(alert_id), 0) FROM alert", nativeQuery = true)
    Long findMaxAlertId();

    @Query(value = """
            SELECT COUNT(*)
            FROM alert_receiver
            WHERE alert_id = :alertId
            """, nativeQuery = true)
    long countReceivers(@Param("alertId") Long alertId);
}
