#!/usr/bin/env python3
"""estop latency 측정 스크립트 (Phase 3 측정 도구).

용도:
  ROS PC 측 estop service 호출 → robot 정지까지 걸리는 시간을 측정.
  ROS2 layer + urscript_interface + robot 측 처리 + 물리 감속 합산 latency.

흐름:
  1. /joint_states 구독 — velocity norm을 timestamp와 함께 buffer에 축적.
  2. Enter 입력 시 /ur5/ext/emergency_stop 호출 (graceful 옵션 토글 가능).
  3. estop 호출 직전 timestamp(t_call) 기록.
  4. service 응답 수신 timestamp(t_resp) 기록.
  5. t_call 이후 vel_norm < threshold가 hold_ms 동안 유지된 첫 시점(t_stop) 검출.
  6. 출력:
     - pre_vel: estop 직전 robot vel norm
     - service_rtt_ms: client 호출 → 응답 수신 (ROS2 layer round-trip)
     - stop_time_ms: estop 호출 → 실제 정지 (ROS layer + robot + 물리)

사용:
  # 별도 터미널에서 motion 시작 (예: vel_scale=0.1 cruise까지 진행)
  ros2 action send_goal /ur5/move_to_pose voice_robot_interfaces/action/MoveToPose \\
    '{reference_frame: "base", position_mm: {x: 400, y: 0, z: 350}, ...}' --feedback &

  # 본 스크립트
  python3 measure_estop_latency.py [--graceful] [--samples N]

여러 번 측정 후 mean/max/std 출력. 결과 CSV로 저장 옵션.
"""
import argparse
import math
import statistics
import sys
import threading
import time
from collections import deque
from typing import Optional

import rclpy
from rclpy.executors import MultiThreadedExecutor
from rclpy.node import Node
from sensor_msgs.msg import JointState
from voice_robot_interfaces.srv import EmergencyStop


class EstopMeasurer(Node):
    def __init__(self) -> None:
        super().__init__("estop_measurer")
        self._lock = threading.Lock()
        self._js_history: deque = deque(maxlen=2000)  # (t_monotonic, vel_norm)
        self.create_subscription(JointState, "/joint_states", self._on_js, 50)
        self._cli = self.create_client(EmergencyStop, "/ur5/ext/emergency_stop")

    def _on_js(self, msg: JointState) -> None:
        if not msg.velocity:
            return
        n = math.sqrt(sum(v * v for v in msg.velocity))
        with self._lock:
            self._js_history.append((time.monotonic(), n))

    def latest_vel(self) -> float:
        with self._lock:
            return self._js_history[-1][1] if self._js_history else 0.0

    def fire_and_measure(
        self,
        graceful: bool,
        threshold: float = 0.01,
        hold_s: float = 0.05,
        timeout_s: float = 3.0,
    ) -> Optional[dict]:
        if not self._cli.wait_for_service(timeout_sec=2.0):
            print("ERROR: /ur5/ext/emergency_stop service unavailable")
            return None

        pre_vel = self.latest_vel()
        if pre_vel < threshold:
            print(
                f"WARN: pre_vel={pre_vel:.4f} rad/s — robot이 거의 정지 상태. "
                f"motion 진행 중에 측정해야 의미 있음."
            )

        req = EmergencyStop.Request()
        req.graceful = graceful
        req.source = "measure_script"

        t_call = time.monotonic()
        fut = self._cli.call_async(req)

        # 응답까지 대기 (최대 1초)
        wait_deadline = time.monotonic() + 1.0
        while not fut.done() and time.monotonic() < wait_deadline:
            time.sleep(0.005)
        t_resp = time.monotonic()
        resp_ok = fut.done()

        # vel_norm < threshold가 hold_s 동안 유지된 첫 시점 검출
        deadline = time.monotonic() + timeout_s
        t_stop: Optional[float] = None
        while time.monotonic() < deadline:
            with self._lock:
                snap = list(self._js_history)
            ok_start: Optional[float] = None
            for t, v in snap:
                if t < t_call:
                    continue
                if v < threshold:
                    if ok_start is None:
                        ok_start = t
                    elif t - ok_start >= hold_s:
                        t_stop = ok_start
                        break
                else:
                    ok_start = None
            if t_stop is not None:
                break
            time.sleep(0.01)

        return {
            "pre_vel_rad_s": pre_vel,
            "service_rtt_ms": (t_resp - t_call) * 1000,
            "stop_time_ms": (t_stop - t_call) * 1000 if t_stop else None,
            "resp_received": resp_ok,
        }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--graceful", action="store_true",
                        help="graceful=true (decel=2.0). 기본 false (decel=8.0).")
    parser.add_argument("--samples", type=int, default=0,
                        help="자동 반복 N회. 0이면 Enter로 수동 trigger (default).")
    parser.add_argument("--auto-delay", type=float, default=2.0,
                        help="--samples 모드에서 각 측정 사이 wait 초.")
    parser.add_argument("--csv", type=str, default="",
                        help="결과를 CSV로 저장할 경로. 비워두면 stdout만.")
    parser.add_argument("--threshold", type=float, default=0.01,
                        help="정지 판정 vel_norm threshold (rad/s). 기본 0.01.")
    parser.add_argument("--hold-ms", type=float, default=50.0,
                        help="threshold 유지 hold ms. 기본 50.")
    args = parser.parse_args()

    rclpy.init()
    node = EstopMeasurer()
    executor = MultiThreadedExecutor()
    executor.add_node(node)
    spin_thread = threading.Thread(target=executor.spin, daemon=True)
    spin_thread.start()

    print(
        f"== estop latency measurer ==\n"
        f"graceful={args.graceful} threshold={args.threshold} hold_ms={args.hold_ms}\n"
        f"motion 시작 후 {'Enter로 trigger' if args.samples == 0 else f'{args.samples}회 자동 측정'}.\n"
        f"Ctrl+C 종료.\n"
        f"# i, pre_vel(rad/s), service_rtt_ms, stop_time_ms, resp_ok"
    )

    results = []
    csv_lines = ["i,pre_vel_rad_s,service_rtt_ms,stop_time_ms,resp_ok"]

    try:
        i = 0
        while True:
            if args.samples == 0:
                input("[Enter] fire estop... ")
            else:
                if i >= args.samples:
                    break
                time.sleep(args.auto_delay)
            i += 1
            res = node.fire_and_measure(
                graceful=args.graceful,
                threshold=args.threshold,
                hold_s=args.hold_ms / 1000.0,
            )
            if res is None:
                continue
            stop_str = (
                f"{res['stop_time_ms']:.2f}" if res["stop_time_ms"] is not None else "TIMEOUT"
            )
            line = (
                f"{i},{res['pre_vel_rad_s']:.4f},"
                f"{res['service_rtt_ms']:.2f},{stop_str},{res['resp_received']}"
            )
            print(line)
            csv_lines.append(line)
            if res["stop_time_ms"] is not None:
                results.append(res)
    except KeyboardInterrupt:
        print()

    # 통계 출력
    if results:
        srtts = [r["service_rtt_ms"] for r in results]
        stops = [r["stop_time_ms"] for r in results]
        print(
            f"\n== summary (n={len(results)}) ==\n"
            f"service_rtt_ms: mean={statistics.mean(srtts):.2f} "
            f"max={max(srtts):.2f} std={statistics.pstdev(srtts):.2f}\n"
            f"stop_time_ms : mean={statistics.mean(stops):.2f} "
            f"max={max(stops):.2f} std={statistics.pstdev(stops):.2f}"
        )

    if args.csv:
        with open(args.csv, "w") as f:
            f.write("\n".join(csv_lines) + "\n")
        print(f"saved CSV: {args.csv}")

    executor.shutdown()
    rclpy.shutdown()


if __name__ == "__main__":
    main()
