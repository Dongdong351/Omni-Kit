#!/usr/bin/env python3
"""freedrive enable_freedrive_mode publish 주기 jitter 측정.

용도:
  FreedriveManager가 5Hz로 publish하는 토픽의 실제 inter-arrival time 측정.
  ur_controllers/FreedriveModeController의 inactive_timeout(기본 1초) 대비 안전
  마진 검증. publish 빈도가 충분히 일정하면 freedrive 모드가 끊기지 않음.

흐름:
  1. /freedrive_mode_controller/enable_freedrive_mode 구독 (BEST_EFFORT QoS).
  2. 메시지 도착 시점(time.monotonic) 기록 → inter-arrival time 계산.
  3. N개 샘플 모이면 mean / max / min / stddev 출력.

전제:
  본 스크립트 실행 전에 /ur5/ext/set_freedrive enable=true 호출되어
  publish가 진행 중이어야 한다.

사용:
  # Terminal A
  ros2 service call /ur5/ext/set_freedrive voice_robot_interfaces/srv/SetFreedrive "{enable: true}"

  # Terminal B
  python3 measure_freedrive_publish_jitter.py --samples 50

  # 측정 후
  ros2 service call /ur5/ext/set_freedrive voice_robot_interfaces/srv/SetFreedrive "{enable: false}"
"""
import argparse
import statistics
import sys
import time

import rclpy
from rclpy.node import Node
from rclpy.qos import (
    HistoryPolicy,
    QoSDurabilityPolicy,
    QoSProfile,
    QoSReliabilityPolicy,
)
from std_msgs.msg import Bool


class JitterProbe(Node):
    def __init__(self, topic: str, samples: int) -> None:
        super().__init__("freedrive_jitter_probe")
        # publisher가 RELIABLE + VOLATILE이라 RELIABLE sub로 일치시킴.
        qos = QoSProfile(
            depth=10,
            reliability=QoSReliabilityPolicy.RELIABLE,
            durability=QoSDurabilityPolicy.VOLATILE,
            history=HistoryPolicy.KEEP_LAST,
        )
        self._sub = self.create_subscription(Bool, topic, self._on_msg, qos)
        self._target = samples
        self._intervals_ms: list[float] = []
        self._last_t: float | None = None
        self.done = False

    def _on_msg(self, _msg: Bool) -> None:
        now = time.monotonic()
        if self._last_t is not None:
            self._intervals_ms.append((now - self._last_t) * 1000.0)
        self._last_t = now
        if len(self._intervals_ms) >= self._target:
            self.done = True

    def report(self) -> None:
        ivals = self._intervals_ms
        if not ivals:
            self.get_logger().error("샘플 0개 — publish가 진행 중인지 확인.")
            return
        mean = statistics.mean(ivals)
        stddev = statistics.stdev(ivals) if len(ivals) > 1 else 0.0
        print(
            f"freedrive publish interval: n={len(ivals)} "
            f"mean={mean:.2f}ms stddev={stddev:.2f}ms "
            f"min={min(ivals):.2f}ms max={max(ivals):.2f}ms"
        )
        rate_hz = 1000.0 / mean if mean > 0 else 0.0
        margin = 1000.0 - max(ivals)  # inactive_timeout(1s) 대비 가장 빈번한 gap
        print(
            f"effective_rate≈{rate_hz:.2f}Hz | "
            f"inactive_timeout_margin(min)={margin:.0f}ms (>0이면 timeout 안 걸림)"
        )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--topic", default="/freedrive_mode_controller/enable_freedrive_mode"
    )
    parser.add_argument("--samples", type=int, default=50)
    parser.add_argument("--timeout", type=float, default=30.0)
    args = parser.parse_args()

    rclpy.init()
    node = JitterProbe(args.topic, args.samples)
    deadline = time.monotonic() + args.timeout
    try:
        while rclpy.ok() and not node.done and time.monotonic() < deadline:
            rclpy.spin_once(node, timeout_sec=0.1)
        node.report()
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == "__main__":
    main()
