package com.omnikit.common.response;

import com.fasterxml.jackson.annotation.JsonInclude;

/**
 * 공통 응답 형식 (정책 §1 공통 규칙).
 *
 * <pre>
 * { "success": true,  "data": {...}, "error": null }
 * { "success": false, "data": null,  "error": { "code": "...", "message": "..." } }
 * </pre>
 */
@JsonInclude(JsonInclude.Include.ALWAYS)
public record ApiResponse<T>(boolean success, T data, ErrorBody error) {

    public static <T> ApiResponse<T> ok(T data) {
        return new ApiResponse<>(true, data, null);
    }

    public static ApiResponse<Void> ok() {
        return new ApiResponse<>(true, null, null);
    }

    public static ApiResponse<Void> error(String code, String message) {
        return new ApiResponse<>(false, null, new ErrorBody(code, message));
    }

    public record ErrorBody(String code, String message) {}
}
