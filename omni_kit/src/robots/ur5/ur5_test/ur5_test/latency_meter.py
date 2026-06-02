"""명령→모터 시작 지연, stop 명령 반응 시간 측정.

채널 추상화:
- send_fn(target): 명령 송신 (RTDE moveJ 함수 호출 또는 URScript publish)
- read_qd_fn() -> list[float]: 현재 actualQd 6 floats 반환
- stop_fn(): 즉시 정지 명령
- speed_fn(): 일정 속도 시작 (speedJ 등)

Threshold 기반:
- motion start: max(|qd|) > MOTION_START_QD_THRESHOLD
- motion stop:  max(|qd|) <= MOTION_STOP_QD_THRESHOLD
"""

import statistics
from dataclasses import dataclass
from time import monotonic, sleep
from typing import Callable, List

from .safety import MOTION_START_QD_THRESHOLD, MOTION_STOP_QD_THRESHOLD


@dataclass
class LatencyStats:
    label: str
    samples_ms: List[float]

    @property
    def n(self) -> int:
        return len(self.samples_ms)

    def summary(self) -> str:
        if not self.samples_ms:
            return f"[{self.label}] no samples"
        mean = statistics.mean(self.samples_ms)
        std = statistics.stdev(self.samples_ms) if self.n > 1 else 0.0
        return (
            f"[{self.label}] N={self.n} "
            f"mean={mean:.2f}ms std={std:.2f}ms "
            f"min={min(self.samples_ms):.2f}ms max={max(self.samples_ms):.2f}ms "
            f"median={statistics.median(self.samples_ms):.2f}ms"
        )


def _wait_for_motion_start(read_qd_fn: Callable[[], list[float]], timeout_s: float) -> float:
    """actualQd가 임계값 넘을 때까지 대기. 도달 시각(monotonic) 반환."""
    deadline = monotonic() + timeout_s
    while monotonic() < deadline:
        qd = read_qd_fn()
        if any(abs(v) > MOTION_START_QD_THRESHOLD for v in qd):
            return monotonic()
    raise TimeoutError("motion did not start within timeout")


def _wait_for_motion_stop(read_qd_fn: Callable[[], list[float]], timeout_s: float) -> float:
    """actualQd가 임계값 이하로 떨어질 때까지 대기. 도달 시각 반환."""
    deadline = monotonic() + timeout_s
    while monotonic() < deadline:
        qd = read_qd_fn()
        if max(abs(v) for v in qd) <= MOTION_STOP_QD_THRESHOLD:
            return monotonic()
    raise TimeoutError("motion did not stop within timeout")


def measure_command_to_motion(
    send_fn: Callable[[], None],
    read_qd_fn: Callable[[], list[float]],
    settle_fn: Callable[[], None],
    n: int = 20,
    label: str = "cmd→motion",
    motion_timeout_s: float = 5.0,
    log_fn: Callable[[str], None] = print,
) -> LatencyStats:
    """명령 송신부터 actualQd 변화까지의 시간을 N회 측정.

    settle_fn: 매 iteration 사이에 호출 — 다음 측정을 위해 안전 자세로 복귀.
    send_fn: A↔B 토글 등 측정 대상 명령 (asynchronous=True 권장).
    log_fn: 진행 메시지 출력용 (ros2 launch 환경에선 prompt.say 권장).
    """
    samples: list[float] = []
    for i in range(n):
        try:
            _wait_for_motion_stop(read_qd_fn, timeout_s=2.0)
        except TimeoutError:
            log_fn(f"  [{i + 1}/{n}] WARNING: not at rest before send")

        t_send = monotonic()
        send_fn()
        try:
            t_motion = _wait_for_motion_start(read_qd_fn, timeout_s=motion_timeout_s)
        except TimeoutError:
            log_fn(f"  [{i + 1}/{n}] timeout waiting for motion")
            continue
        latency_ms = (t_motion - t_send) * 1000.0
        samples.append(latency_ms)
        log_fn(f"  [{i + 1}/{n}] {latency_ms:.2f} ms")

        settle_fn()

    return LatencyStats(label=label, samples_ms=samples)


def measure_stop_reaction(
    speed_fn: Callable[[], None],
    stop_fn: Callable[[], None],
    read_qd_fn: Callable[[], list[float]],
    n: int = 20,
    label: str = "stop reaction",
    speed_settle_s: float = 0.5,
    stop_timeout_s: float = 3.0,
    log_fn: Callable[[str], None] = print,
) -> LatencyStats:
    """speed 명령으로 모션 시작 → 안정화 → stop 명령 → 정지까지 시간."""
    samples: list[float] = []
    for i in range(n):
        speed_fn()
        sleep(speed_settle_s)

        t_stop_send = monotonic()
        stop_fn()
        try:
            t_stopped = _wait_for_motion_stop(read_qd_fn, timeout_s=stop_timeout_s)
        except TimeoutError:
            log_fn(f"  [{i + 1}/{n}] timeout waiting for stop")
            continue
        latency_ms = (t_stopped - t_stop_send) * 1000.0
        samples.append(latency_ms)
        log_fn(f"  [{i + 1}/{n}] {latency_ms:.2f} ms")

        sleep(0.3)

    return LatencyStats(label=label, samples_ms=samples)
