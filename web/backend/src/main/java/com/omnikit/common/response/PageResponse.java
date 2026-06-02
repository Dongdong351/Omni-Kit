package com.omnikit.common.response;

import java.util.List;
import org.springframework.data.domain.Page;

/**
 * 공통 페이지 응답 형식 (정책 §1 공통 페이지 규칙).
 */
public record PageResponse<T>(
        List<T> items,
        int page,
        int size,
        long totalElements,
        int totalPages) {

    public static <T> PageResponse<T> of(Page<T> page) {
        return new PageResponse<>(
                page.getContent(),
                page.getNumber(),
                page.getSize(),
                page.getTotalElements(),
                page.getTotalPages());
    }

    public static <T> PageResponse<T> ofItems(List<T> items) {
        return new PageResponse<>(items, 0, items.size(), items.size(), 1);
    }
}
