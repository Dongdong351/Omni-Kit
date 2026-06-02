package com.omnikit.device.dto;

import jakarta.validation.constraints.Size;

/**
 * CLIENT-014 request body. message 는 선택 — admin 에게 전달할 사유 (최대 500자).
 * alert.content 끝에 합쳐져 표시됨.
 */
public record RequestReapprovalRequest(
        @Size(max = 500) String message) {
}
