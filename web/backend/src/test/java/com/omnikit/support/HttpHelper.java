package com.omnikit.support;

import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpEntity;
import org.springframework.http.MediaType;

/**
 * 테스트 HTTP 요청 헬퍼 — Authorization + Content-Type + Idempotency-Key 등 헤더 셋팅.
 */
public final class HttpHelper {

    private HttpHelper() {}

    public static HttpEntity<Void> get(String bearer) {
        return new HttpEntity<>(headers(bearer, null, null));
    }

    public static <T> HttpEntity<T> post(String bearer, T body) {
        return new HttpEntity<>(body, headers(bearer, MediaType.APPLICATION_JSON, null));
    }

    public static <T> HttpEntity<T> postIdem(String bearer, T body, String idempotencyKey) {
        return new HttpEntity<>(body, headers(bearer, MediaType.APPLICATION_JSON, idempotencyKey));
    }

    public static <T> HttpEntity<T> put(String bearer, T body) {
        return new HttpEntity<>(body, headers(bearer, MediaType.APPLICATION_JSON, null));
    }

    public static <T> HttpEntity<T> delete(String bearer, T body) {
        return new HttpEntity<>(body, headers(bearer, MediaType.APPLICATION_JSON, null));
    }

    private static HttpHeaders headers(String bearer, MediaType contentType, String idempotencyKey) {
        HttpHeaders h = new HttpHeaders();
        if (bearer != null) h.set(HttpHeaders.AUTHORIZATION, bearer);
        if (contentType != null) h.setContentType(contentType);
        if (idempotencyKey != null) h.set("Idempotency-Key", idempotencyKey);
        h.setAccept(java.util.List.of(MediaType.APPLICATION_JSON));
        return h;
    }
}
