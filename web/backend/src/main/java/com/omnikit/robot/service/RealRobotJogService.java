package com.omnikit.robot.service;

import com.omnikit.common.id.UuidV7;
import com.omnikit.mqtt.MqttCmdPayloads;
import com.omnikit.mqtt.MqttEnvelope;
import com.omnikit.mqtt.MqttEvtService;
import com.omnikit.mqtt.MqttPublisher;
import com.omnikit.robot.entity.Robot;
import com.omnikit.robot.repository.RobotRepository;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.Optional;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicLong;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Service;

/**
 * 실 로봇 연속 jog (옵션 C, A안 — 인터림).
 *
 * <p>브릿지에는 speedj/velocity 연속 jog 계약이 없고 이산 절대목표 {@code cmd/move_joint}
 * (STEP_STARTED→STEP_COMPLETED/STEP_FAILED 스텝모드)만 있다. 본 서비스가 jog 상태를 보유하고,
 * jog 중 {@code cmd/move_joint} 를 <b>single-flight</b> 로 스트리밍한다 — 직전 STEP_COMPLETED/
 * STEP_FAILED 수신({@link #onMoveResult}) 후에만 다음 1건 발행. 증분은 <b>벽시계 기반</b>
 * (Δ = 속도 × 직전발행후 경과초)이라 실 로봇 스텝 소요와 무관하게 평균 속도가 일정하다.
 * single-flight 라 브릿지에 적체가 없다(프론트 12.5Hz 적체/409 문제 제거).
 *
 * <p>STOP / 관절한계 / deadman(STOP 유실 안전망) / STEP_FAILED 가 스트림을 종료한다. 상태는
 * in-memory(JVM 한정) — 재기동 시 인플라이트 1건만 완료되고 추가 발행 없음(폭주 불가).
 *
 * <p>SIM 경로는 {@link com.omnikit.simulator.SimRobotJointMotion}(WS 전용, MQTT 없음)이
 * 별도 처리한다. 정석 부드러움은 브릿지 {@code cmd/speedj}(topic_reference §4.8 B-계약)
 * 구현 시 그 경로로 전환한다.
 */
@Service
@RequiredArgsConstructor
@Slf4j
public class RealRobotJogService {

    /** speed 미지정/≤0 시 기본 각속도(deg/s) — SIM 과 거동 동일. */
    private static final double DEFAULT_JOG_SPEED_DEG_PER_SEC = 30.0;
    /** 연속 jog deadman — STOP 유실 시 안전 자동정지(ms). 정상 누름/뗌은 훨씬 짧음. */
    private static final long JOG_DEADMAN_MS = 8000L;
    /** 관절 한계 (SIM 과 동일 ±360). 도달 시 jog 자동 정지. */
    private static final double JOINT_LIMIT_DEG = 360.0;
    /** 발행당 Δ 상한(deg). 브릿지 지연 누적/오버슈트 한정 — 30°/s 시 ≈0.27s 분량. */
    private static final double MAX_STEP_DEG = 8.0;
    /** per-move 궤적 속도/가속(0~1). Δ 가 작아 각 이동이 빠르게 완료(반응성). */
    private static final Double MOVE_SPEED01 = 0.30;
    private static final Double MOVE_ACC01 = 0.30;

    private final MqttPublisher mqttPublisher;
    private final RobotRepository robotRepository;
    private final MqttEvtService mqttEvtService;

    private final ConcurrentHashMap<Long, JogState> activeJog = new ConcurrentHashMap<>();

    /**
     * 연속 jog 세션 상태. {@code current[]} 는 단일 스케줄러 스레드만 기록, {@code inFlight}/
     * {@code seq}/{@code lastPublishMs}/{@code deadmanAtMs} 는 tick·MQTT-수신 스레드 교차 →
     * Atomic. (record 컴포넌트는 final 이라 volatile 불가, Atomic 으로 대체.)
     */
    private record JogState(
            String mqttBase,            // "omnikit/<id>" — START 시 1회 해석
            String correlationId,       // 세션 id "jog-"+UuidV7 — evt echo 매칭
            int jointIndex,             // 0..5
            double dirSign,             // +1 / -1
            double speedDegPerSec,      // 적분 각속도
            double[] current,           // 작업 6축 deg, 발행마다 갱신
            AtomicBoolean inFlight,     // single-flight 게이트
            AtomicInteger seq,          // 증가 stepOrder
            AtomicLong lastPublishMs,   // 벽시계 Δ 기준점
            AtomicLong deadmanAtMs) {}  // 안전 자동정지 시각

    /**
     * START_JOG_JOINT — jointIndex(0~5) 를 direction(+1/-1) 으로 speedDegPerSec 연속 증감 시작.
     * 직전 evt/status 관절 스냅샷에서 출발(없으면 START 무시 — 추정 자세 출발 금지). 발행은
     * tick 이 단일 지점에서 수행(여기서 발행 안 함).
     */
    public void startJog(long robotId, int jointIndex, int direction, Double speedDegPerSec) {
        if (jointIndex < 0 || jointIndex > 5 || (direction != 1 && direction != -1)) {
            log.warn("real jog: invalid params robot={} jointIndex={} direction={} — ignored",
                    robotId, jointIndex, direction);
            return;
        }
        Robot robot = robotRepository.findById(robotId).orElse(null);
        if (robot == null || robot.getMqttTopic() == null) {
            log.debug("real jog: robot {} not found or SIM (mqttTopic null) — START ignored", robotId);
            return;
        }
        Optional<double[]> seed = mqttEvtService.getLastJoints(robotId);
        if (seed.isEmpty()) {
            log.warn("real jog: no joint snapshot yet robot={} — START ignored "
                    + "(retry after evt/status, 10Hz)", robotId);
            return;
        }
        double spd = (speedDegPerSec == null || speedDegPerSec <= 0)
                ? DEFAULT_JOG_SPEED_DEG_PER_SEC : speedDegPerSec;
        long now = System.currentTimeMillis();
        double[] cur = seed.get();
        activeJog.put(robotId, new JogState(
                robot.getMqttTopic(),
                "jog-" + UuidV7.generateString(),
                jointIndex,
                direction,
                spd,
                cur,
                new AtomicBoolean(false),
                new AtomicInteger(0),
                new AtomicLong(now),
                new AtomicLong(now + JOG_DEADMAN_MS)));
        log.info("real jog START — robot={} joint={} dir={} speed={}deg/s seedJoints={}",
                robotId, jointIndex, direction, spd, Arrays.toString(cur));
    }

    /** STOP_JOG_JOINT — 연속 jog 즉시 종료. 인플라이트 1건은 로봇이 마무리 후 hold(cmd 미발행). */
    public void stopJog(long robotId) {
        if (activeJog.remove(robotId) != null) {
            log.info("real jog STOP — robot={}", robotId);
        }
    }

    /**
     * 브릿지 STEP_COMPLETED/STEP_FAILED 통지 ({@link MqttEvtService#handleEvent} 경유).
     * correlationId+stepOrder 로 인플라이트 1건만 매칭 — 비-jog/구·중복 STEP_* 은 조기 반환.
     * 순수 인메모리(DB/IO 없음, 예외 X) — 호출측 트랜잭션 안에서 안전.
     */
    public void onMoveResult(long robotId, String correlationId, Integer stepOrder, boolean success) {
        JogState st = activeJog.get(robotId);
        if (st == null) {
            return; // STOP 이미 처리
        }
        if (!st.correlationId().equals(correlationId)) {
            return; // 타 세션/일반 move·recipe STEP_*
        }
        if (stepOrder != null && stepOrder != st.seq().get()) {
            return; // 인플라이트 아님(구/중복)
        }
        if (!success) {
            activeJog.remove(robotId);
            log.warn("real jog STEP_FAILED — robot={} stepOrder={} — stop", robotId, stepOrder);
            return;
        }
        st.deadmanAtMs().set(System.currentTimeMillis() + JOG_DEADMAN_MS); // 진행 시 갱신
        st.inFlight().set(false);                                          // 다음 tick 해제
    }

    /** single-flight 발행기 — 인플라이트 없을 때만 벽시계 Δ 만큼 다음 cmd/move_joint 1건 발행. */
    @Scheduled(fixedDelay = 100)
    public void tick() {
        long now = System.currentTimeMillis();
        for (var entry : activeJog.entrySet()) {
            long robotId = entry.getKey();
            JogState st = entry.getValue();

            if (now > st.deadmanAtMs().get()) {
                activeJog.remove(robotId);
                log.warn("real jog deadman — robot={} (STOP lost?) auto-stop", robotId);
                continue;
            }
            if (st.inFlight().get()) {
                continue; // move#seq STEP_* 대기
            }

            double elapsedSec = (now - st.lastPublishMs().get()) / 1000.0;
            double delta = st.dirSign() * st.speedDegPerSec() * elapsedSec;
            if (delta > MAX_STEP_DEG) {
                delta = MAX_STEP_DEG;
            } else if (delta < -MAX_STEP_DEG) {
                delta = -MAX_STEP_DEG;
            }
            double next = st.current()[st.jointIndex()] + delta;
            boolean hitLimit = false;
            if (next >= JOINT_LIMIT_DEG) {
                next = JOINT_LIMIT_DEG;
                hitLimit = true;
            } else if (next <= -JOINT_LIMIT_DEG) {
                next = -JOINT_LIMIT_DEG;
                hitLimit = true;
            }
            st.current()[st.jointIndex()] = next;

            int stepOrder = st.seq().incrementAndGet();
            st.inFlight().set(true);
            st.lastPublishMs().set(now);

            List<Double> joints = new ArrayList<>(6);
            for (double v : st.current()) {
                joints.add(v);
            }
            try {
                mqttPublisher.publish(String.valueOf(robotId), st.mqttBase() + "/cmd/move_joint",
                        MqttEnvelope.of(st.correlationId(),
                                new MqttCmdPayloads.MoveJointPayload(stepOrder, joints,
                                        MOVE_SPEED01, MOVE_ACC01, Boolean.FALSE)));
            } catch (Exception ex) {
                // inFlight 유지 → 이후 tick 차단 → deadman 이 회복
                log.warn("real jog publish failed robot={} stepOrder={}: {}",
                        robotId, stepOrder, ex.getMessage());
            }

            if (hitLimit) {
                activeJog.remove(robotId);
                log.info("real jog joint limit reached — robot={} joint={} — stop",
                        robotId, st.jointIndex());
            }
        }
    }
}
