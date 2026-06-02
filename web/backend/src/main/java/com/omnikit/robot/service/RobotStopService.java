package com.omnikit.robot.service;

import com.omnikit.common.exception.DomainException;
import com.omnikit.common.exception.ErrorCode;
import com.omnikit.common.idempotency.IdempotencyScope;
import com.omnikit.common.idempotency.IdempotencyService;
import com.omnikit.common.jwt.JwtClaims;
import com.omnikit.common.userlog.UserLogService;
import com.omnikit.common.userlog.UserLogService.Severity;
import com.omnikit.mqtt.MqttCmdPayloads;
import com.omnikit.mqtt.MqttEnvelope;
import com.omnikit.mqtt.MqttPublisher;
import com.omnikit.websocket.WsBroadcaster;
import com.omnikit.robot.dto.RobotStopRequest;
import com.omnikit.robot.dto.RobotStopResponse;
import com.omnikit.robot.entity.OperationStatus;
import com.omnikit.robot.entity.Robot;
import com.omnikit.robot.entity.RobotStatus;
import com.omnikit.robot.repository.RobotRepository;
import com.omnikit.robot.repository.RobotStatusRepository;
import jakarta.persistence.EntityManager;
import jakarta.persistence.PersistenceContext;
import java.time.OffsetDateTime;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

/**
 * ROBOT-006 POST /robots/{robotId}/stop 처리.
 *
 * <p>안전 우선 정책 (정책 P-CMN-03 / P-ROB-06 — 동시 명령 lock 우회):
 * <ul>
 *   <li>advisory lock 대기 없이 즉시 처리. 진행 중 모션·그리퍼 명령은 어댑터에서 중단된다.</li>
 *   <li>Free Drive 활성 중에도 허용 — 호출 시 4컬럼 모두 정리(자동 해제) 후 STOPPED 전이.</li>
 *   <li>모델 spec·기능 매트릭스 검증도 모두 생략 — stop 은 사전 검증 우회.</li>
 *   <li>idempotent (스코프 {@code ROBOT_STOP}). 같은 키 재시도는 같은 응답.</li>
 *   <li>감사 로그 필수 ({@code log_type='ROBOT'}, {@code title='STOP_ROBOT'}, severity=WARN). 정책 P-CMN-06.</li>
 * </ul>
 *
 * <p>operator 권한 정합 메모: spec 은 "본인이 진행 중인 작업이 실행되는 로봇만" 정지 가능을 요구하지만
 * JOB 도메인이 아직 부재한 1차 MVP 에서는 ROBOT-001 과 동일한 그룹 스코프로 동작한다. JOB-006/008 도입 시
 * {@code robot.userId == requester} (P-ROB-03) 추가 검증을 본 서비스에 반영해야 한다.
 */
@Service
@RequiredArgsConstructor
@Slf4j
public class RobotStopService {

    private static final String CONFIRM_TEXT = "STOP_ROBOT";

    private final RobotRepository robotRepository;
    private final RobotStatusRepository robotStatusRepository;
    private final IdempotencyService idempotencyService;
    private final UserLogService userLogService;
    private final WsBroadcaster wsBroadcaster;
    private final MqttPublisher mqttPublisher;

    @PersistenceContext
    private EntityManager entityManager;

    @Transactional
    public RobotStopResponse execute(JwtClaims requester, Long robotId, RobotStopRequest req, String idempotencyKey) {
        if (req == null || !CONFIRM_TEXT.equals(req.confirmText())) {
            throw new DomainException(ErrorCode.SEC_001, "confirmText must be " + CONFIRM_TEXT);
        }
        return idempotencyService.execute(
                IdempotencyScope.ROBOT_STOP,
                requester.userId(),
                idempotencyKey,
                RobotStopResponse.class,
                () -> runTransactional(requester, robotId, req, idempotencyKey));
    }

    @Transactional(propagation = Propagation.REQUIRES_NEW)
    public RobotStopResponse runTransactional(JwtClaims requester, Long robotId, RobotStopRequest req, String idempotencyKey) {
        Robot robot = loadInScope(requester, robotId);
        RobotStatus status = robotStatusRepository.findById(robotId).orElse(null);

        boolean fdActive = status != null && status.isFreeDriveActive();
        OffsetDateTime now = OffsetDateTime.now();

        if (!robot.isSimulated()) {
            String cmdTopic = robot.getMqttTopic() + "/cmd/stop";
            String reason = req.reason() != null ? req.reason() : "USER_REQUEST";
            mqttPublisher.publish(robot.getRobotId().toString(), cmdTopic,
                    MqttEnvelope.of(idempotencyKey, new MqttCmdPayloads.StopPayload(reason, false)));
        }

        int updated = entityManager.createNativeQuery(
                "UPDATE robot_status SET "
                        + "operation_status = :status, "
                        + "user_id = :userId, "
                        + "free_drive_active = false, "
                        + "free_drive_started_at = NULL, "
                        + "free_drive_started_by = NULL, "
                        + "free_drive_expires_at = NULL, "
                        + "updated_at = :now "
                        + "WHERE robot_id = :robotId")
                .setParameter("status", OperationStatus.STOPPED.name())
                .setParameter("userId", requester.userId())
                .setParameter("now", now)
                .setParameter("robotId", robotId)
                .executeUpdate();

        if (updated == 0) {
            log.warn("ROBOT-006 robot_status row missing for robotId={}; stop accepted without DB transition", robotId);
        }

        Map<String, Object> audit = new LinkedHashMap<>();
        audit.put("robotId", robotId);
        audit.put("executionMode", robot.isSimulated() ? "SIMULATED" : "MQTT");
        audit.put("freeDriveAutoReleased", fdActive);
        audit.put("reason", req.reason());

        userLogService.safeLog(
                robot.getGroupId() != null ? robot.getGroupId() : firstGroupOrNull(requester),
                requester.userId(),
                "ROBOT",
                "STOP_ROBOT",
                audit,
                Severity.WARN);

        wsBroadcaster.broadcastRobotStatus(robotId);

        return new RobotStopResponse(robotId, robot.isSimulated() ? "SIMULATED" : "MQTT",
                OperationStatus.STOPPED.name(), fdActive, now);
    }

    private Robot loadInScope(JwtClaims requester, Long robotId) {
        Robot robot = robotRepository.findById(robotId)
                .orElseThrow(() -> new DomainException(ErrorCode.ROBOT_001));
        if (robot.isDeleted()) {
            throw new DomainException(ErrorCode.ROBOT_001);
        }
        if (!"admin".equals(requester.authority())) {
            List<Long> groups = nonNull(requester.groups());
            if (robot.getGroupId() == null || !groups.contains(robot.getGroupId())) {
                throw new DomainException(ErrorCode.ROBOT_001);
            }
        }
        return robot;
    }

    private static Long firstGroupOrNull(JwtClaims claims) {
        List<Long> groups = claims.groups();
        return groups == null || groups.isEmpty() ? null : groups.get(0);
    }

    private static <T> List<T> nonNull(List<T> list) {
        return list == null ? List.of() : list;
    }
}
