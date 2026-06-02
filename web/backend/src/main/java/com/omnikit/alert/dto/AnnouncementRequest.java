package com.omnikit.alert.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;
import java.util.List;

/**
 * ALERT-003 요청. 그룹·개인 동시 다중 지정 가능 (2026-05-15부터 합집합·dedup).
 *
 * <p>둘 다 비어있으면 fallback:
 * <ul>
 *   <li>admin: 사이트 active 사용자 전원</li>
 *   <li>manager: 본인 소속 그룹들의 operator 전원</li>
 * </ul>
 *
 * <p>그룹/개인이 동시에 채워져 오면 합집합. manager 권한 스코프 검사는 각 항목별 적용.
 */
public record AnnouncementRequest(
        @NotBlank @Size(max = 200) String title,
        @NotBlank @Size(max = 2000) String content,
        String severity,
        List<String> targetUserIds,
        List<String> targetGroupIds) {
}
