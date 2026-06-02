package com.omnikit.robot.controller;

import com.omnikit.common.auth.AuthSupport;
import com.omnikit.common.jwt.JwtClaims;
import com.omnikit.common.response.ApiResponse;
import com.omnikit.common.response.PageResponse;
import com.omnikit.gripper.dto.GripperAssignmentResponse;
import com.omnikit.gripper.dto.GripperAttachRequest;
import com.omnikit.gripper.dto.GripperDetachRequest;
import com.omnikit.gripper.service.GripperAttachmentService;
import com.omnikit.robot.dto.GripperCommandRequest;
import com.omnikit.robot.dto.GripperCommandResponse;
import com.omnikit.robot.dto.RobotBatchCommandRequest;
import com.omnikit.robot.dto.RobotBatchCommandResponse;
import com.omnikit.robot.dto.RobotBatchStopRequest;
import com.omnikit.robot.dto.RobotBatchStopResponse;
import com.omnikit.robot.dto.RobotCommandRequest;
import com.omnikit.robot.dto.RobotCommandResponse;
import com.omnikit.robot.dto.RobotDeleteRequest;
import com.omnikit.robot.dto.RobotDeleteResponse;
import com.omnikit.robot.dto.RobotDetail;
import com.omnikit.robot.dto.RobotFaultClearRequest;
import com.omnikit.robot.dto.RobotFaultMarkRequest;
import com.omnikit.robot.dto.RobotFaultResponse;
import com.omnikit.robot.dto.RobotRecoverRequest;
import com.omnikit.robot.dto.RobotRecoverResponse;
import com.omnikit.robot.dto.RobotMaintenanceEnterRequest;
import com.omnikit.robot.dto.RobotMaintenanceExitRequest;
import com.omnikit.robot.dto.RobotMaintenanceResponse;
import com.omnikit.robot.dto.RobotStatusView;
import com.omnikit.robot.dto.RobotStopRequest;
import com.omnikit.robot.dto.RobotStopResponse;
import com.omnikit.robot.dto.RobotSummary;
import com.omnikit.robot.dto.RobotUpdateRequest;
import com.omnikit.robot.dto.RobotUpdateResponse;
import com.omnikit.robot.entity.OperationStatus;
import com.omnikit.robot.service.RobotBatchCommandService;
import com.omnikit.robot.service.RobotBatchStopService;
import com.omnikit.robot.service.RobotCommandService;
import com.omnikit.robot.service.RobotFaultService;
import com.omnikit.robot.service.RobotGripperCommandService;
import com.omnikit.robot.service.RobotMaintenanceService;
import com.omnikit.robot.service.RobotQuery;
import com.omnikit.robot.service.RobotRecoverService;
import com.omnikit.robot.service.RobotService;
import com.omnikit.robot.service.RobotStopService;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.PageRequest;
import org.springframework.data.domain.Sort;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/v1/robots")
@RequiredArgsConstructor
public class RobotController {

    private final RobotService robotService;
    private final RobotCommandService robotCommandService;
    private final RobotGripperCommandService robotGripperCommandService;
    private final RobotStopService robotStopService;
    private final RobotBatchCommandService robotBatchCommandService;
    private final RobotBatchStopService robotBatchStopService;
    private final RobotMaintenanceService robotMaintenanceService;
    private final RobotFaultService robotFaultService;
    private final RobotRecoverService robotRecoverService;
    private final GripperAttachmentService gripperAttachmentService;
    private final AuthSupport authSupport;

    /** ROBOT-001 GET /robots — 사용자 스코프 로봇 목록. */
    @GetMapping
    public ApiResponse<PageResponse<RobotSummary>> list(
            HttpServletRequest request,
            @RequestParam(required = false) OperationStatus operationStatus,
            @RequestParam(required = false) String connectionStatus,
            @RequestParam(required = false) Long groupId,
            @RequestParam(required = false) String keyword,
            @RequestParam(required = false, defaultValue = "false") boolean includeDeleted,
            @RequestParam(required = false, defaultValue = "0") int page,
            @RequestParam(required = false, defaultValue = "20") int size) {

        JwtClaims claims = authSupport.required(request);
        Boolean conn = parseConnectionStatus(connectionStatus);
        RobotQuery query = new RobotQuery(operationStatus, conn, groupId, keyword, includeDeleted);

        Page<RobotSummary> result = robotService.list(claims, query,
                PageRequest.of(page, size, Sort.by(Sort.Direction.ASC, "robotId")));

        return ApiResponse.ok(PageResponse.of(result));
    }

    /**
     * ROBOT-012 POST /robots/batch/commands — 안전 범위 공통 명령 일괄 전달.
     * 로봇별 결과 반환, 일부 실패 허용.
     */
    @PostMapping("/batch/commands")
    public ApiResponse<RobotBatchCommandResponse> batchCommand(
            HttpServletRequest request,
            @RequestHeader(value = "Idempotency-Key", required = false) String idempotencyKey,
            @Valid @RequestBody RobotBatchCommandRequest body) {
        JwtClaims claims = authSupport.required(request);
        return ApiResponse.ok(robotBatchCommandService.execute(claims, body, idempotencyKey));
    }

    /**
     * ROBOT-013 POST /robots/batch/stop — admin/manager 만. {@code confirmText="STOP_SELECTED_ROBOTS"} 필수.
     */
    @PostMapping("/batch/stop")
    public ApiResponse<RobotBatchStopResponse> batchStop(
            HttpServletRequest request,
            @RequestHeader(value = "Idempotency-Key", required = false) String idempotencyKey,
            @Valid @RequestBody RobotBatchStopRequest body) {
        JwtClaims claims = authSupport.required(request);
        return ApiResponse.ok(robotBatchStopService.execute(claims, body, idempotencyKey));
    }

    /** ROBOT-002 GET /robots/{robotId} — 상세. 스코프 외/미존재/soft-delete → ROBOT_001. */
    @GetMapping("/{robotId}")
    public ApiResponse<RobotDetail> detail(HttpServletRequest request, @PathVariable Long robotId) {
        JwtClaims claims = authSupport.required(request);
        return ApiResponse.ok(robotService.detail(claims, robotId));
    }

    /** ROBOT-008 PUT /robots/{robotId} — 표시명 수정. operator → AUTH_009. */
    @PutMapping("/{robotId}")
    public ApiResponse<RobotUpdateResponse> update(
            HttpServletRequest request,
            @PathVariable Long robotId,
            @Valid @RequestBody RobotUpdateRequest body) {
        JwtClaims claims = authSupport.required(request);
        return ApiResponse.ok(robotService.update(claims, robotId, body));
    }

    /** ROBOT-009 DELETE /robots/{robotId} — admin soft delete. confirmText="DELETE_ROBOT". */
    @DeleteMapping("/{robotId}")
    public ApiResponse<RobotDeleteResponse> delete(
            HttpServletRequest request,
            @PathVariable Long robotId,
            @Valid @RequestBody RobotDeleteRequest body) {
        JwtClaims claims = authSupport.required(request);
        return ApiResponse.ok(robotService.delete(claims, robotId, body));
    }

    /** ROBOT-003 GET /robots/{robotId}/status — 경량 폴링 상태 + 부착 그리퍼. */
    @GetMapping("/{robotId}/status")
    public ApiResponse<RobotStatusView> status(HttpServletRequest request, @PathVariable Long robotId) {
        JwtClaims claims = authSupport.required(request);
        return ApiResponse.ok(robotService.status(claims, robotId));
    }

    /** ROBOT-004 POST /robots/{robotId}/commands — 단일 로봇 제어. Idempotency-Key 필수. */
    @PostMapping("/{robotId}/commands")
    public ApiResponse<RobotCommandResponse> command(
            HttpServletRequest request,
            @PathVariable Long robotId,
            @RequestHeader(value = "Idempotency-Key", required = false) String idempotencyKey,
            @Valid @RequestBody RobotCommandRequest body) {
        JwtClaims claims = authSupport.required(request);
        return ApiResponse.ok(robotCommandService.execute(claims, robotId, body, idempotencyKey));
    }

    /** ROBOT-005 POST /robots/{robotId}/gripper/commands — 부착 그리퍼 명령. */
    @PostMapping("/{robotId}/gripper/commands")
    public ApiResponse<GripperCommandResponse> gripperCommand(
            HttpServletRequest request,
            @PathVariable Long robotId,
            @RequestHeader(value = "Idempotency-Key", required = false) String idempotencyKey,
            @Valid @RequestBody GripperCommandRequest body) {
        JwtClaims claims = authSupport.required(request);
        return ApiResponse.ok(robotGripperCommandService.execute(claims, robotId, body, idempotencyKey));
    }

    /** ROBOT-006 POST /robots/{robotId}/stop — 정지 (lock 우회, FD 자동 해제). */
    @PostMapping("/{robotId}/stop")
    public ApiResponse<RobotStopResponse> stop(
            HttpServletRequest request,
            @PathVariable Long robotId,
            @RequestHeader(value = "Idempotency-Key", required = false) String idempotencyKey,
            @Valid @RequestBody RobotStopRequest body) {
        JwtClaims claims = authSupport.required(request);
        return ApiResponse.ok(robotStopService.execute(claims, robotId, body, idempotencyKey));
    }

    /**
     * ROBOT-018 POST /robots/{robotId}/maintenance/enter — MAINTENANCE 진입.
     * {@code confirmText="ENTER_MAINTENANCE"} · {@code Idempotency-Key} 필수.
     * RUNNING/PAUSED → {@code ROBOT_002}, 이미 MAINTENANCE 에 다른 키 → {@code ROBOT_002}.
     */
    @PostMapping("/{robotId}/maintenance/enter")
    public ApiResponse<RobotMaintenanceResponse> enterMaintenance(
            HttpServletRequest request,
            @PathVariable Long robotId,
            @RequestHeader(value = "Idempotency-Key", required = false) String idempotencyKey,
            @Valid @RequestBody RobotMaintenanceEnterRequest body) {
        JwtClaims claims = authSupport.required(request);
        return ApiResponse.ok(robotMaintenanceService.enter(claims, robotId, body, idempotencyKey));
    }

    /**
     * ROBOT-019 POST /robots/{robotId}/maintenance/exit — MAINTENANCE → IDLE.
     * {@code confirmText="EXIT_MAINTENANCE"} · {@code Idempotency-Key} 필수. 비-MAINTENANCE → {@code ROBOT_014}.
     */
    @PostMapping("/{robotId}/maintenance/exit")
    public ApiResponse<RobotMaintenanceResponse> exitMaintenance(
            HttpServletRequest request,
            @PathVariable Long robotId,
            @RequestHeader(value = "Idempotency-Key", required = false) String idempotencyKey,
            @Valid @RequestBody RobotMaintenanceExitRequest body) {
        JwtClaims claims = authSupport.required(request);
        return ApiResponse.ok(robotMaintenanceService.exit(claims, robotId, body, idempotencyKey));
    }

    /**
     * ROBOT-020 POST /robots/{robotId}/fault/mark — admin "고장" 마킹.
     * {@code confirmText="MARK_FAULT"} · {@code Idempotency-Key} 필수.
     * RUNNING/PAUSED → {@code ROBOT_002}, 이미 FAULT 에 다른 키 → {@code ROBOT_002}.
     */
    @PostMapping("/{robotId}/fault/mark")
    public ApiResponse<RobotFaultResponse> markFault(
            HttpServletRequest request,
            @PathVariable Long robotId,
            @RequestHeader(value = "Idempotency-Key", required = false) String idempotencyKey,
            @Valid @RequestBody RobotFaultMarkRequest body) {
        JwtClaims claims = authSupport.required(request);
        return ApiResponse.ok(robotFaultService.mark(claims, robotId, body, idempotencyKey));
    }

    /**
     * ROBOT-021 POST /robots/{robotId}/fault/clear — FAULT → IDLE 복귀.
     * {@code confirmText="CLEAR_FAULT"} · {@code Idempotency-Key} 필수. 비-FAULT → {@code ROBOT_015}.
     */
    @PostMapping("/{robotId}/fault/clear")
    public ApiResponse<RobotFaultResponse> clearFault(
            HttpServletRequest request,
            @PathVariable Long robotId,
            @RequestHeader(value = "Idempotency-Key", required = false) String idempotencyKey,
            @Valid @RequestBody RobotFaultClearRequest body) {
        JwtClaims claims = authSupport.required(request);
        return ApiResponse.ok(robotFaultService.clear(claims, robotId, body, idempotencyKey));
    }

    /**
     * ROBOT-022 POST /robots/{robotId}/recover — STOPPED/ERROR → IDLE 명시적 복구.
     * {@code confirmText="RECOVER_ROBOT"} · {@code Idempotency-Key} 필수.
     * RUNNING/PAUSED·MAINTENANCE·FAULT → {@code ROBOT_002}, IDLE → no-op. 실 로봇은 {@code cmd/recover} 발행.
     * 점검모드 토글을 상태 리셋으로 우회하던 운영을 대체하는 정식 액션.
     */
    @PostMapping("/{robotId}/recover")
    public ApiResponse<RobotRecoverResponse> recover(
            HttpServletRequest request,
            @PathVariable Long robotId,
            @RequestHeader(value = "Idempotency-Key", required = false) String idempotencyKey,
            @Valid @RequestBody RobotRecoverRequest body) {
        JwtClaims claims = authSupport.required(request);
        return ApiResponse.ok(robotRecoverService.recover(claims, robotId, body, idempotencyKey));
    }

    /**
     * GRIPPER-007 POST /robots/{robotId}/gripper-attach — 로봇에 그리퍼 부착.
     * MAINTENANCE 필수 · {@code confirmText="ATTACH_GRIPPER"} · {@code Idempotency-Key} 필수.
     */
    @PostMapping("/{robotId}/gripper-attach")
    public ApiResponse<GripperAssignmentResponse> attachGripper(
            HttpServletRequest request,
            @PathVariable Long robotId,
            @RequestHeader(value = "Idempotency-Key", required = false) String idempotencyKey,
            @Valid @RequestBody GripperAttachRequest body) {
        JwtClaims claims = authSupport.required(request);
        return ApiResponse.ok(gripperAttachmentService.attach(claims, robotId, body, idempotencyKey));
    }

    /**
     * GRIPPER-008 POST /robots/{robotId}/gripper-detach — 그리퍼 탈착.
     * MAINTENANCE 필수 · {@code confirmText="DETACH_GRIPPER"}.
     */
    @PostMapping("/{robotId}/gripper-detach")
    public ApiResponse<GripperAssignmentResponse> detachGripper(
            HttpServletRequest request,
            @PathVariable Long robotId,
            @RequestHeader(value = "Idempotency-Key", required = false) String idempotencyKey,
            @Valid @RequestBody GripperDetachRequest body) {
        JwtClaims claims = authSupport.required(request);
        return ApiResponse.ok(gripperAttachmentService.detach(claims, robotId, body, idempotencyKey));
    }

    private static Boolean parseConnectionStatus(String value) {
        if (value == null || value.isBlank()) return null;
        return switch (value.toUpperCase()) {
            case "CONNECTED" -> Boolean.TRUE;
            case "DISCONNECTED" -> Boolean.FALSE;
            default -> null;
        };
    }
}
