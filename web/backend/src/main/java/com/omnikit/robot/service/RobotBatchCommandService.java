package com.omnikit.robot.service;

import com.omnikit.common.exception.DomainException;
import com.omnikit.common.idempotency.IdempotencyScope;
import com.omnikit.common.idempotency.IdempotencyService;
import com.omnikit.common.jwt.JwtClaims;
import com.omnikit.robot.dto.RobotBatchCommandRequest;
import com.omnikit.robot.dto.RobotBatchCommandResponse;
import com.omnikit.robot.dto.RobotCommandRequest;
import java.util.ArrayList;
import java.util.List;
import java.util.UUID;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;

/**
 * ROBOT-012 일괄 명령. 로봇별로 {@link RobotCommandService} 를 호출하고, 각 로봇의 성공/실패를
 * 응답에 누적한다. 한 로봇이 실패해도 다른 로봇 처리는 계속된다.
 *
 * <p>1차 MVP 허용 명령: MOVE_HOME / START. 정지(STOP/EMERGENCY_STOP)는 전용 EP
 * {@code /robots/batch/stop}(RobotStopService) 사용. 그 외(jog/manual)는 단일 EP.
 * 위반 시 전체 요청을 {@code SYS_003} 으로 거부 (사전 검증).
 *
 * <p>{@code batchRequestId} 는 응답 추적용 UUID. 같은 {@code Idempotency-Key} 재시도 시 캐시된 응답을 재사용.
 */
@Service
@RequiredArgsConstructor
@Slf4j
public class RobotBatchCommandService {

    // STOP/EMERGENCY_STOP 제거 — 배치 정지는 전용 EP /robots/batch/stop (RobotStopService).
    private static final List<RobotCommandType> ALLOWED_BATCH = List.of(
            RobotCommandType.MOVE_HOME,
            RobotCommandType.START);

    private final RobotCommandService robotCommandService;
    private final IdempotencyService idempotencyService;

    public RobotBatchCommandResponse execute(JwtClaims requester, RobotBatchCommandRequest req, String idempotencyKey) {
        if (!ALLOWED_BATCH.contains(req.commandType())) {
            throw new DomainException(
                    com.omnikit.common.exception.ErrorCode.SYS_003,
                    "commandType " + req.commandType() + " is not allowed in batch");
        }
        return idempotencyService.execute(
                IdempotencyScope.ROBOT_COMMAND,
                requester.userId(),
                idempotencyKey,
                RobotBatchCommandResponse.class,
                () -> dispatch(requester, req));
    }

    private RobotBatchCommandResponse dispatch(JwtClaims requester, RobotBatchCommandRequest req) {
        String batchRequestId = UUID.randomUUID().toString();
        List<RobotBatchCommandResponse.Result> results = new ArrayList<>();

        for (Long robotId : req.robotIds()) {
            try {
                // idempotencyKey 미보유 — 배치 내 각 로봇은 batchRequestId+robotId 조합을 correlationId로 사용
                String subKey = batchRequestId + "-" + robotId;
                var subResponse = robotCommandService.runTransactional(
                        requester, robotId, new RobotCommandRequest(req.commandType(), req.parameters()), subKey);
                results.add(new RobotBatchCommandResponse.Result(
                        robotId,
                        null,
                        true,
                        "QUEUED",
                        "명령이 접수되었습니다."));
                log.debug("ROBOT-012 batch ok robotId={} status={}", robotId, subResponse.operationStatus());
            } catch (DomainException e) {
                results.add(new RobotBatchCommandResponse.Result(
                        robotId,
                        null,
                        false,
                        "REJECTED",
                        e.getErrorCode().code() + ": " + e.getMessage()));
            } catch (Exception e) {
                log.warn("ROBOT-012 batch unexpected error robotId={}: {}", robotId, e.getMessage());
                results.add(new RobotBatchCommandResponse.Result(
                        robotId,
                        null,
                        false,
                        "REJECTED",
                        "Internal error"));
            }
        }

        return new RobotBatchCommandResponse(batchRequestId, results);
    }
}
