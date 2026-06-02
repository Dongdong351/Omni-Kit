package com.omnikit.robot.service;

import com.omnikit.robot.entity.OperationStatus;

/**
 * ROBOT-004 허용 명령 타입 (spec §4 ROBOT-004 예시).
 *
 * <p>각 명령은 {@code robot_status.operation_status} 의 1차 MVP SIMULATED 전이 타깃을 갖는다. 실제 MQTT
 * 어댑터(HELD)가 활성화되면 본 매핑 대신 어댑터 응답을 기다린다.
 *
 * <p>STOP/EMERGENCY_STOP 은 제거됨 — 정지는 전용 경로 {@code RobotStopService}
 * ({@code POST /robots/{id}/stop}, {@code /robots/batch/stop}) 가 {@code cmd/stop} 으로 단독 처리한다.
 * 일시정지 계열은 PAUSE 로 통일.
 *
 * <p>JOG_TCP/JOG_JOINT — 실시간 제어 페이지 jog. 각각 {@code cmd/move_tcp}/{@code cmd/move_joint}
 * 로 전체 pose 를 매 tick 전송(SSOT topic_reference §4.1/§4.2). simulatedTarget=RUNNING.
 *
 * <p>START_JOG_JOINT/STOP_JOG_JOINT — 연속 jog(옵션 C). SIMULATED·REAL 모두 지원
 * (SimRobotJointMotion / RealRobotJogService). 실 로봇은 cmd/speedj 미구현이라
 * single-flight cmd/move_joint 스트림으로 에뮬레이트한다.
 */
public enum RobotCommandType {

    START(OperationStatus.RUNNING),
    PAUSE(OperationStatus.PAUSED),
    RESUME(OperationStatus.RUNNING),
    MOVE_HOME(OperationStatus.RUNNING),
    JOG_TCP(OperationStatus.RUNNING),
    JOG_JOINT(OperationStatus.RUNNING),
    // 연속 jog 프로토콜 (옵션 C) — 버튼 누름 1회 START, 뗌 1회 STOP. 단발 절대목표 적체 해소.
    // SIMULATED: SimRobotJointMotion. REAL: RealRobotJogService — single-flight cmd/move_joint
    // 스트림 에뮬레이션 (브릿지 cmd/speedj 미구현; topic_reference §4.8 B-계약 참조).
    // simulatedTarget: START=RUNNING, STOP=IDLE.
    START_JOG_JOINT(OperationStatus.RUNNING),
    STOP_JOG_JOINT(OperationStatus.IDLE);

    private final OperationStatus simulatedTarget;

    RobotCommandType(OperationStatus simulatedTarget) {
        this.simulatedTarget = simulatedTarget;
    }

    public OperationStatus simulatedTarget() {
        return simulatedTarget;
    }
}
