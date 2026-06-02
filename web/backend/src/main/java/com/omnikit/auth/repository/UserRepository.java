package com.omnikit.auth.repository;

import com.omnikit.auth.entity.Authority;
import com.omnikit.auth.entity.User;
import com.omnikit.auth.entity.UserStatus;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import org.springframework.data.jpa.repository.JpaRepository;

public interface UserRepository extends JpaRepository<User, UUID> {

    Optional<User> findBySiteIdAndEmployeeNumber(Long siteId, String employeeNumber);

    boolean existsBySiteIdAndEmployeeNumber(Long siteId, String employeeNumber);

    long countBySiteIdAndStatus(Long siteId, UserStatus status);

    List<User> findAllBySiteId(Long siteId);

    List<User> findAllBySiteIdAndAuthorityAndStatus(Long siteId, Authority authority, UserStatus status);

    long countBySiteIdAndAuthorityAndStatus(Long siteId, Authority authority, UserStatus status);
}
