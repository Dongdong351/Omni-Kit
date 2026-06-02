package com.omnikit.simulator;

import com.omnikit.websocket.WsBroadcaster;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.ConcurrentHashMap;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

/**
 * SIMULATED 로봇 키네매틱 모션 (B — 조인트값 기반 3D 구동).
 *
 * <p>실 로봇은 evt/status 로 joint 를 흘리지만(MqttEvtService 경유) SIM 로봇은 MQTT telemetry 가
 * 없다. 본 컴포넌트가 JOG_JOINT/MOVE_HOME 의 목표 6축(deg)을 받아 10Hz 로 현재→목표를 보간하며
 * {@link WsBroadcaster#broadcastRobotStatus(long, List, List)} 로 jointPositions 를 push,
 * 프론트 3D(URDF) 가 부드럽게 움직이게 한다.
 *
 * <p>상태는 in-memory (시뮬은 휘발성 — 백엔드 재기동 시 HOME 에서 재시작). JOG_TCP 는 역기구학(IK)
 * 이 필요해 본 1차 구현 범위 밖 (JOG_JOINT/MOVE_HOME 만 3D 구동).
 */
@Component
@RequiredArgsConstructor
@Slf4j
public class SimRobotJointMotion {

    /** 프론트 DEFAULT_JOINT_POSITIONS([0,-1.35,1.45,-1.55,-1.55,0] rad) 를 deg 로 환산 — MOVE_HOME 목표. */
    public static final double[] HOME_DEG = {0.0, -77.34, 83.08, -88.81, -88.81, 0.0};

    /** 한 tick(100ms) 당 축별 최대 이동 각도. 18deg/tick ≈ 180deg/s — 실로봇 관절 최대속도 수준(반응성). */
    private static final double STEP_DEG_PER_TICK = 18.0;

    private final WsBroadcaster wsBroadcaster;

    /**
     * 마지막 명령 후 linger 동안은 목표 도달했어도 매 tick 계속 broadcast 유지.
     * 홀드 jog(80ms 명령) vs tick(100ms) 미스매치 + 도달 즉시 중단으로 인한
     * 불규칙 스트림(멈칫) 제거 — jog 중 steady 10Hz 보장. idle linger 초과 시에만 정지.
     */
    private static final long LINGER_MS = 2000L;

    private static final double TICKS_PER_SEC = 10.0;          // @Scheduled(fixedDelay=100)
    /** 연속 jog deadman — STOP 유실 시 안전 자동정지(초). 정상 누름/뗌은 훨씬 짧음. */
    private static final long JOG_DEADMAN_MS = 8000L;
    /** 관절 한계 (프론트 ±2π clamp 와 동일). 도달 시 jog 자동 정지. */
    private static final double JOINT_LIMIT_DEG = 360.0;
    private static final double DEFAULT_JOG_SPEED_DEG_PER_SEC = 30.0;

    private final ConcurrentHashMap<Long, double[]> current = new ConcurrentHashMap<>();
    private final ConcurrentHashMap<Long, double[]> target = new ConcurrentHashMap<>();
    private final ConcurrentHashMap<Long, Long> lastCmdMs = new ConcurrentHashMap<>();
    private final ConcurrentHashMap<Long, JogState> activeJog = new ConcurrentHashMap<>();

    /** 연속 jog 상태 — 한 축을 tick마다 stepPerTickDeg(부호=방향) 만큼. deadmanAtMs 초과 시 안전정지. */
    private record JogState(int jointIndex, double stepPerTickDeg, long deadmanAtMs) {}

    /** JOG_JOINT/MOVE_HOME — 절대 목표 6축(deg). */
    public void setTarget(long robotId, double[] joints6Deg) {
        if (joints6Deg == null || joints6Deg.length < 6) return;
        current.computeIfAbsent(robotId, k -> HOME_DEG.clone());
        target.put(robotId, joints6Deg.clone());
        lastCmdMs.put(robotId, System.currentTimeMillis());
    }

    /** START_JOG_JOINT — jointIndex(0~5) 를 direction(+1/-1) 방향으로 speedDegPerSec 로 연속 증감. */
    public void startJog(long robotId, int jointIndex, int direction, Double speedDegPerSec) {
        if (jointIndex < 0 || jointIndex > 5 || (direction != 1 && direction != -1)) return;
        double spd = (speedDegPerSec == null || speedDegPerSec <= 0)
                ? DEFAULT_JOG_SPEED_DEG_PER_SEC : speedDegPerSec;
        current.computeIfAbsent(robotId, k -> HOME_DEG.clone());
        target.remove(robotId); // jog 우선 — 절대목표 보간 중단
        lastCmdMs.remove(robotId);
        activeJog.put(robotId, new JogState(jointIndex,
                direction * spd / TICKS_PER_SEC,
                System.currentTimeMillis() + JOG_DEADMAN_MS));
    }

    /** STOP_JOG_JOINT — 연속 jog 즉시 정지(현재 자세 유지). 최종 자세 1회 broadcast. */
    public void stopJog(long robotId) {
        activeJog.remove(robotId);
        double[] cur = current.get(robotId);
        if (cur != null) {
            broadcast(robotId, cur);
        }
    }

    @Scheduled(fixedDelay = 100)
    public void tick() {
        long now = System.currentTimeMillis();

        // 1) 연속 jog (START/STOP) — 우선 처리.
        for (var entry : activeJog.entrySet()) {
            long robotId = entry.getKey();
            JogState jog = entry.getValue();
            double[] cur = current.computeIfAbsent(robotId, k -> HOME_DEG.clone());
            double next = cur[jog.jointIndex()] + jog.stepPerTickDeg();
            boolean stop = false;
            if (next >= JOINT_LIMIT_DEG) { next = JOINT_LIMIT_DEG; stop = true; }
            else if (next <= -JOINT_LIMIT_DEG) { next = -JOINT_LIMIT_DEG; stop = true; }
            cur[jog.jointIndex()] = next;
            broadcast(robotId, cur);
            if (stop || now > jog.deadmanAtMs()) {
                activeJog.remove(robotId); // 관절한계 도달 or deadman(STOP 유실 안전망)
            }
        }

        // 2) 절대목표 보간 (JOG_JOINT/MOVE_HOME) — jog 중인 로봇은 제외.
        for (var entry : target.entrySet()) {
            long robotId = entry.getKey();
            if (activeJog.containsKey(robotId)) continue;
            double[] tgt = entry.getValue();
            double[] cur = current.computeIfAbsent(robotId, k -> HOME_DEG.clone());
            boolean reached = true;
            for (int i = 0; i < 6; i++) {
                double diff = tgt[i] - cur[i];
                if (Math.abs(diff) <= STEP_DEG_PER_TICK) {
                    cur[i] = tgt[i];
                } else {
                    cur[i] += Math.signum(diff) * STEP_DEG_PER_TICK;
                    reached = false;
                }
            }
            broadcast(robotId, cur);
            Long last = lastCmdMs.get(robotId);
            if (reached && (last == null || now - last > LINGER_MS)) {
                target.remove(robotId);
                lastCmdMs.remove(robotId);
            }
        }
    }

    private void broadcast(long robotId, double[] cur) {
        try {
            List<Double> list = new ArrayList<>(6);
            for (double v : cur) {
                list.add(v);
            }
            wsBroadcaster.broadcastRobotStatus(robotId, list, null);
        } catch (Exception e) {
            log.warn("sim joint broadcast failed robot={}: {}", robotId, e.getMessage());
        }
    }
}
