package com.omnikit.device.controller;

import com.omnikit.auth.security.AuthPrincipal;
import com.omnikit.auth.security.CurrentUser;
import com.omnikit.common.response.ApiResponse;
import com.omnikit.device.dto.ClientDeviceListResponse;
import com.omnikit.device.dto.ClientDeviceResponse;
import com.omnikit.device.dto.DeviceActionRequest;
import com.omnikit.device.dto.RequestReapprovalRequest;
import com.omnikit.device.service.ClientDeviceService;
import jakarta.validation.Valid;
import java.util.UUID;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PatchMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

/** CLIENT-003/004/005/006/011/012/013. */
@RestController
@RequiredArgsConstructor
public class ClientDeviceController {

    private final ClientDeviceService clientDeviceService;

    @GetMapping("/api/v1/client-devices/me")
    public ApiResponse<ClientDeviceResponse> current(@CurrentUser AuthPrincipal me) {
        return ApiResponse.ok(clientDeviceService.current(me));
    }

    @GetMapping("/api/v1/admin/client-devices")
    public ApiResponse<ClientDeviceListResponse> list(@RequestParam(required = false) String status,
                                                      @RequestParam(required = false) String deviceType,
                                                      @CurrentUser AuthPrincipal me) {
        return ApiResponse.ok(clientDeviceService.list(me, status, deviceType));
    }

    @PatchMapping("/api/v1/admin/client-devices/{clientDeviceId}/approve")
    public ApiResponse<ClientDeviceResponse> approve(@PathVariable UUID clientDeviceId,
                                                     @Valid @RequestBody DeviceActionRequest req,
                                                     @CurrentUser AuthPrincipal me) {
        return ApiResponse.ok(clientDeviceService.approve(clientDeviceId, req, me));
    }

    @PostMapping("/api/v1/admin/client-devices/{clientDeviceId}/block")
    public ApiResponse<ClientDeviceResponse> block(@PathVariable UUID clientDeviceId,
                                                   @Valid @RequestBody DeviceActionRequest req,
                                                   @CurrentUser AuthPrincipal me) {
        return ApiResponse.ok(clientDeviceService.block(clientDeviceId, req, me));
    }

    @PostMapping("/api/v1/admin/client-devices/{clientDeviceId}/unblock")
    public ApiResponse<ClientDeviceResponse> unblock(@PathVariable UUID clientDeviceId,
                                                     @Valid @RequestBody DeviceActionRequest req,
                                                     @CurrentUser AuthPrincipal me) {
        return ApiResponse.ok(clientDeviceService.unblock(clientDeviceId, req, me));
    }

    @PatchMapping("/api/v1/admin/client-devices/{clientDeviceId}/unlock")
    public ApiResponse<ClientDeviceResponse> unlock(@PathVariable UUID clientDeviceId,
                                                    @Valid @RequestBody DeviceActionRequest req,
                                                    @CurrentUser AuthPrincipal me) {
        return ApiResponse.ok(clientDeviceService.clearLockout(clientDeviceId, req, me));
    }

    @PatchMapping("/api/v1/admin/client-devices/{clientDeviceId}/revoke")
    public ApiResponse<ClientDeviceResponse> revoke(@PathVariable UUID clientDeviceId,
                                                    @Valid @RequestBody DeviceActionRequest req,
                                                    @CurrentUser AuthPrincipal me) {
        return ApiResponse.ok(clientDeviceService.revoke(clientDeviceId, req, me));
    }

    /** CLIENT-014: 사용자가 REVOKED 기기로 재로그인 시 재승인 요청. 본인이 등록한 기기만. message 는 선택. */
    @PostMapping("/api/v1/client-devices/{clientDeviceId}/request-reapproval")
    public ApiResponse<ClientDeviceResponse> requestReapproval(@PathVariable UUID clientDeviceId,
                                                               @Valid @RequestBody(required = false) RequestReapprovalRequest req,
                                                               @CurrentUser AuthPrincipal me) {
        String message = req == null ? null : req.message();
        return ApiResponse.ok(clientDeviceService.requestReapproval(clientDeviceId, message, me));
    }
}
