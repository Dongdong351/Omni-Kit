package com.omnikit.mfa.repository;

import com.omnikit.mfa.entity.MfaRecoveryCode;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import org.springframework.data.jpa.repository.JpaRepository;

public interface MfaRecoveryCodeRepository extends JpaRepository<MfaRecoveryCode, UUID> {

    List<MfaRecoveryCode> findAllByUserIdAndUsedAtIsNull(UUID userId);

    Optional<MfaRecoveryCode> findByCodeHashAndUsedAtIsNull(String codeHash);

    void deleteAllByUserId(UUID userId);

    void deleteAllByUserIdAndUsedAtIsNull(UUID userId);
}
