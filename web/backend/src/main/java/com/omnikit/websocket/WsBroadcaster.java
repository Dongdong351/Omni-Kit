package com.omnikit.websocket;

import com.omnikit.recipe.entity.RobotRecipe;
import com.omnikit.recipe.repository.RobotRecipeRepository;
import com.omnikit.robot.entity.RobotStatus;
import com.omnikit.robot.repository.RobotStatusRepository;
import com.omnikit.websocket.dto.AlertEvent;
import com.omnikit.websocket.dto.ExecutionProgressEvent;
import com.omnikit.websocket.dto.LlmConversationEvent;
import com.omnikit.websocket.dto.RobotStatusEvent;
import com.omnikit.websocket.handler.AlertWsHandler;
import com.omnikit.websocket.handler.ExecutionProgressWsHandler;
import com.omnikit.websocket.handler.LlmConversationWsHandler;
import com.omnikit.websocket.handler.RobotStatusWsHandler;
import java.time.OffsetDateTime;
import java.util.List;
import java.util.Set;
import java.util.UUID;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;

/**
 * 도메인 서비스가 호출하는 WS 발행 파사드. 핸들러 직접 참조 대신 본 facade 만 의존하면 된다.
 *
 * <p>WS-001/002/003 의 데이터 합성은 호출 측이 미리 한 뒤 넘기거나, robotId/executionId 만 넘기고 본 클래스가
 * DB lookup 으로 채운다 (편의 메서드 제공).
 */
@Service
@RequiredArgsConstructor
@Slf4j
public class WsBroadcaster {

    private final RobotStatusWsHandler robotStatusWs;
    private final ExecutionProgressWsHandler executionProgressWs;
    private final AlertWsHandler alertWs;
    private final LlmConversationWsHandler llmConversationWs;
    private final RobotStatusRepository robotStatusRepository;
    private final RobotRecipeRepository robotRecipeRepository;

    /** 도메인 서비스에서 robot_status 갱신 후 호출. DB 에서 최신 행을 로드해 broadcast. */
    public void broadcastRobotStatus(long robotId) {
        broadcastRobotStatus(robotId, null, null);
    }

    /**
     * evt/status 경로 전용 — status 플래그는 DB(robot_status)에서,
     * {@code jointPositions}/{@code tcpPose} 는 MQTT payload 에서 직접 패스스루
     * (10Hz DB 쓰기 회피). 둘 다 null 이면 기존 broadcastRobotStatus(robotId) 와 동일.
     */
    public void broadcastRobotStatus(long robotId, List<Double> jointPositions, List<Double> tcpPose) {
        RobotStatus status = robotStatusRepository.findById(robotId).orElse(null);
        if (status == null) return;
        RobotStatusEvent event = new RobotStatusEvent(
                robotId,
                status.isConnectionStatus() ? "CONNECTED" : "DISCONNECTED",
                status.getOperationStatus().name(),
                /* currentExecutionId */ null,  // 1차 MVP: 별도 컬럼 없음
                status.getRobotGripperAssignmentId(),
                status.isFreeDriveActive(),
                status.getFreeDriveStartedAt(),
                status.getFreeDriveStartedBy(),
                status.getFreeDriveExpiresAt(),
                status.getUpdatedAt(),
                jointPositions,
                tcpPose);
        robotStatusWs.publish(robotId, event);
    }

    /** JOB-006 등에서 실행 시작/상태 변경 직후 호출. */
    public void broadcastExecutionProgress(long executionId, String status, String message,
                                           Integer currentStepOrder, Integer totalSteps) {
        RobotRecipe rr = robotRecipeRepository.findById(executionId).orElse(null);
        if (rr == null) return;
        Double percent = (totalSteps != null && totalSteps > 0 && currentStepOrder != null)
                ? (currentStepOrder.doubleValue() / totalSteps.doubleValue()) * 100.0
                : null;
        ExecutionProgressEvent event = new ExecutionProgressEvent(
                executionId,
                rr.getRobotId(),
                rr.getRecipeId(),
                status,
                currentStepOrder,
                totalSteps,
                percent,
                message,
                OffsetDateTime.now());
        executionProgressWs.publish(executionId, rr.getUserId(), event);
    }

    /** ALERT-* INSERT 또는 SYSTEM 알림 생성 후 호출. {@code receiverUserIds} 가 null/empty 면 전체 broadcast. */
    public void broadcastAlert(Set<UUID> receiverUserIds, AlertEvent event) {
        alertWs.publish(receiverUserIds, event);
    }

    /**
     * evt/conversation 패스스루 — DB 미저장(live-only). {@code ts} 가 null 이면 수신 시각으로 폴백.
     * 같은 turnId 로 묶는 책임은 프론트(localStorage).
     */
    public void broadcastConversation(long robotId, String role, String content,
                                      Integer turnId, OffsetDateTime ts) {
        LlmConversationEvent event = new LlmConversationEvent(
                robotId, role, content, turnId,
                ts != null ? ts : OffsetDateTime.now());
        llmConversationWs.publish(robotId, event);
    }
}
