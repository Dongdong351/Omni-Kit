package com.omnikit.alert.controller;

import com.omnikit.alert.dto.AlertListResponse;
import com.omnikit.alert.dto.AlertResponse;
import com.omnikit.alert.dto.AnnouncementRequest;
import com.omnikit.alert.service.AlertService;
import com.omnikit.auth.security.AuthPrincipal;
import com.omnikit.auth.security.CurrentUser;
import com.omnikit.common.response.ApiResponse;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PatchMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

/** ALERT-001 / 002 / 003 / 004. */
@RestController
@RequiredArgsConstructor
public class AlertController {

    private final AlertService alertService;

    @GetMapping("/api/v1/alerts")
    public ApiResponse<AlertListResponse> myAlerts(@RequestParam(required = false) String alertType,
                                                   @RequestParam(required = false) String isRead,
                                                   @RequestParam(required = false) Integer limit,
                                                   @CurrentUser AuthPrincipal me) {
        return ApiResponse.ok(alertService.myAlerts(me, alertType, isRead, limit));
    }

    @PatchMapping("/api/v1/alerts/{alertId}/ack")
    public ApiResponse<AlertResponse> ack(@PathVariable Long alertId,
                                          @CurrentUser AuthPrincipal me) {
        return ApiResponse.ok(alertService.ack(alertId, me));
    }

    @PostMapping("/api/v1/sites/{siteId}/announcements")
    public ApiResponse<AlertResponse> sendAnnouncement(@PathVariable Long siteId,
                                                       @Valid @RequestBody AnnouncementRequest req,
                                                       @RequestHeader("Idempotency-Key") String idempotencyKey,
                                                       @CurrentUser AuthPrincipal me) {
        return ApiResponse.ok(alertService.sendAnnouncement(siteId, req, idempotencyKey, me));
    }

    @GetMapping("/api/v1/sites/{siteId}/announcements/sent")
    public ApiResponse<AlertListResponse> sentAnnouncements(@PathVariable Long siteId,
                                                            @RequestParam(required = false) Integer limit,
                                                            @CurrentUser AuthPrincipal me) {
        return ApiResponse.ok(alertService.sentAnnouncements(siteId, me, limit));
    }
}
