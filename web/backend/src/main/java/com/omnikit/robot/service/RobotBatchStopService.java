package com.omnikit.robot.service;

import com.omnikit.common.exception.DomainException;
import com.omnikit.common.exception.ErrorCode;
import com.omnikit.common.idempotency.IdempotencyScope;
import com.omnikit.common.idempotency.IdempotencyService;
import com.omnikit.common.jwt.JwtClaims;
import com.omnikit.robot.dto.RobotBatchStopRequest;
import com.omnikit.robot.dto.RobotBatchStopResponse;
import com.omnikit.robot.dto.RobotStopRequest;
import java.util.ArrayList;
import java.util.List;
import java.util.UUID;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;

/**
 * ROBOT-013 일괄 정지. {@code admin/manager} 만. operator → {@code AUTH_009}.
 * {@code confirmText="STOP_SELECTED_ROBOTS"} 필수.
 *
 * <p>각 로봇에 대해 {@link RobotStopService#runTransactional} 호출. 한 건 실패는 다른 건에 영향 없음.
 */
@Service
@RequiredArgsConstructor
@Slf4j
public class RobotBatchStopService {

    private static final String CONFIRM_TEXT = "STOP_SELECTED_ROBOTS";

    private final RobotStopService robotStopService;
    private final IdempotencyService idempotencyService;

    public RobotBatchStopResponse execute(JwtClaims requester, RobotBatchStopRequest req, String idempotencyKey) {
        String role = requester.authority();
        if (!"admin".equals(role) && !"manager".equals(role)) {
            throw new DomainException(ErrorCode.AUTH_009, "operator cannot batch-stop");
        }
        if (req == null || !CONFIRM_TEXT.equals(req.confirmText())) {
            throw new DomainException(ErrorCode.SEC_001, "confirmText must be " + CONFIRM_TEXT);
        }

        return idempotencyService.execute(
                IdempotencyScope.ROBOT_STOP,
                requester.userId(),
                idempotencyKey,
                RobotBatchStopResponse.class,
                () -> dispatch(requester, req));
    }

    private RobotBatchStopResponse dispatch(JwtClaims requester, RobotBatchStopRequest req) {
        String batchId = UUID.randomUUID().toString();
        List<RobotBatchStopResponse.Result> results = new ArrayList<>();
        RobotStopRequest single = new RobotStopRequest(req.reason(), "STOP_ROBOT");

        for (Long robotId : req.robotIds()) {
            try {
                String subKey = batchId + "-" + robotId;
                robotStopService.runTransactional(requester, robotId, single, subKey);
                results.add(new RobotBatchStopResponse.Result(robotId, true, "STOPPED"));
            } catch (DomainException e) {
                results.add(new RobotBatchStopResponse.Result(robotId, false,
                        e.getErrorCode().code() + ": " + e.getMessage()));
            } catch (Exception e) {
                log.warn("ROBOT-013 batch unexpected error robotId={}: {}", robotId, e.getMessage());
                results.add(new RobotBatchStopResponse.Result(robotId, false, "Internal error"));
            }
        }
        return new RobotBatchStopResponse(results);
    }
}
