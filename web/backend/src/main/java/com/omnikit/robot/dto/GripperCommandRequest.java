package com.omnikit.robot.dto;

import jakarta.validation.constraints.NotNull;
import java.math.BigDecimal;

/**
 * ROBOT-005 요청. 그리퍼 하드웨어는 파라미터값만으로 동작 (OPEN/CLOSE 같은 라벨 명령 미사용).
 *
 * <p>{@code width} 는 mm 단위, {@code force} 는 N 단위, {@code speed} 는 mm/s 단위. 부착된 그리퍼의
 * {@code gripper_model} 활성 한계로 검증한다.
 */
public record GripperCommandRequest(
        @NotNull BigDecimal width,
        @NotNull BigDecimal force,
        @NotNull BigDecimal speed) {
}
