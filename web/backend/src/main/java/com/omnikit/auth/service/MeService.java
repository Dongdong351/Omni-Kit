package com.omnikit.auth.service;

import com.omnikit.auth.dto.MeResponse;
import com.omnikit.auth.dto.UpdateMeResponse;
import com.omnikit.auth.entity.User;
import com.omnikit.auth.repository.UserRepository;
import com.omnikit.common.exception.DomainException;
import com.omnikit.common.exception.ErrorCode;
import com.omnikit.site.entity.Site;
import com.omnikit.site.repository.SiteRepository;
import java.util.UUID;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/** AUTH-011 GET /auth/me + AUTH-012 PATCH /auth/me. */
@Service
@RequiredArgsConstructor
public class MeService {

    private final UserRepository userRepository;
    private final SiteRepository siteRepository;

    @Transactional(readOnly = true)
    public MeResponse me(UUID userId) {
        User user = userRepository.findById(userId)
                .orElseThrow(() -> new DomainException(ErrorCode.AUTH_001, "User not found"));
        Site site = siteRepository.findById(user.getSiteId())
                .orElseThrow(() -> new DomainException(ErrorCode.SITE_001));

        return new MeResponse(
                user.getUserId().toString(),
                user.getEmployeeNumber(),
                user.getName(),
                user.getAuthority().name(),
                user.getStatus().name(),
                site.getSiteId().toString(),
                site.getSiteCode(),
                site.getName(),
                user.getCreatedAt());
    }

    @Transactional
    public UpdateMeResponse updateName(UUID userId, String newName) {
        User user = userRepository.findById(userId)
                .orElseThrow(() -> new DomainException(ErrorCode.AUTH_001, "User not found"));
        user.updateName(newName);
        return new UpdateMeResponse(user.getUserId().toString(), user.getName(), user.getUpdatedAt());
    }
}
