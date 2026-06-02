package com.omnikit.mfa.repository;

import com.omnikit.mfa.entity.MfaFactor;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import org.springframework.data.jpa.repository.JpaRepository;

public interface MfaFactorRepository extends JpaRepository<MfaFactor, UUID> {

    List<MfaFactor> findAllByUserIdOrderByCreatedAtDesc(UUID userId);

    Optional<MfaFactor> findByMfaFactorIdAndUserId(UUID mfaFactorId, UUID userId);

    List<MfaFactor> findAllByUserIdAndEnabledTrueOrderByCreatedAtDesc(UUID userId);

    boolean existsByUserIdAndEnabledTrue(UUID userId);

    long countByUserIdAndEnabledTrue(UUID userId);

    boolean existsByUserIdAndEnabledTrueAndMfaFactorIdNot(UUID userId, UUID mfaFactorId);

    void deleteAllByUserId(UUID userId);
}
