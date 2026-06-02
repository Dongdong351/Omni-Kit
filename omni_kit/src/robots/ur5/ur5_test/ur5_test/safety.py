"""속도/가속도 상한 + auto-stop helper.

ur5_test는 학습/측정용이라 ur5_arm_driver의 1.047 rad/s보다 보수적인 상한을 사용.
"""

import threading
from typing import Callable, Optional


# Joint motion limits (보수적)
MAX_JOINT_SPEED_RAD_S = 0.5
MAX_JOINT_ACCEL_RAD_S2 = 0.7

# Cartesian motion limits
MAX_TCP_SPEED_M_S = 0.1
MAX_TCP_ACCEL_M_S2 = 0.5

# speed*/servo* timeout (자동 정지 트리거)
DEFAULT_AUTO_STOP_SEC = 2.0

# 측정용 임계값
MOTION_START_QD_THRESHOLD = 0.001   # rad/s — actualQd가 이보다 크면 모션 시작
MOTION_STOP_QD_THRESHOLD  = 0.001   # rad/s — 정지 판정


def clamp_joint_speed(v: float) -> float:
    return max(0.0, min(v, MAX_JOINT_SPEED_RAD_S))


def clamp_joint_accel(a: float) -> float:
    return max(0.0, min(a, MAX_JOINT_ACCEL_RAD_S2))


def clamp_tcp_speed(v: float) -> float:
    return max(0.0, min(v, MAX_TCP_SPEED_M_S))


def clamp_tcp_accel(a: float) -> float:
    return max(0.0, min(a, MAX_TCP_ACCEL_M_S2))


class AutoStop:
    """speedJ/speedL/servoJ/servoL 호출 후 N초 뒤 stop_fn 호출."""

    def __init__(self, sec: float, stop_fn: Callable[[], None]):
        self._sec = sec
        self._stop_fn = stop_fn
        self._timer: Optional[threading.Timer] = None
        self._fired = False

    def arm(self) -> None:
        self.cancel()
        self._fired = False
        self._timer = threading.Timer(self._sec, self._fire)
        self._timer.daemon = True
        self._timer.start()

    def cancel(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None

    def _fire(self) -> None:
        if self._fired:
            return
        self._fired = True
        try:
            self._stop_fn()
        except Exception as exc:   # noqa: BLE001
            print(f"  AutoStop.stop_fn raised: {exc}")


def warn_if_external_control(channel: str) -> None:
    """urscript_runner 채널은 movej/movel 보낼 때 protective stop 위험."""
    if channel == "urscript":
        print(
            "  ⚠️  WARNING: External Control 모드 + URScript movej/movel은 "
            "protective stop을 유발할 수 있습니다. "
            "servoj/speedj 계열만 안전합니다."
        )
