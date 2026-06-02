package com.omnikit.auth.dto;

/**
 * AUTH-001 응답.
 *
 * <p>id 직렬화는 string으로 통일 (BIGINT vs UUID 혼합 PK 처리).
 */
public record SignupResponse(
        String userId,
        String siteCode,
        String siteId,
        String employeeNumber,
        String name,
        String authority,
        String status) {
}
