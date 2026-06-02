"""SetGripper.srv ↔ OnRobot FG-series topic bridge.

흐름:
  voice_robot_interfaces/SetGripper.srv 호출
      ↓ (변환)
  onrobot_msgs/FGCommand topic publish
      ↓ (FG-series gripper 동작)
  onrobot_msgs/FGStatus topic 구독으로 grip_detected polling
      ↓
  SetGripper.Response (success / object_detected / message)

이렇게 하는 이유:
  ur5_ext_control의 ProgramRunner action step (gripper_open/gripper_close)이
  service 응답으로 grip_detected를 받아야 함. OnRobot driver는 topic 기반이라
  그 자체로는 service 응답 못 줌. 이 노드가 그 사이 가교.

지원 action:
  - "close"  → command=GRIP, target_diameter=req.width_mm, grip_type=external
               응답: success=True (busy=False 도달), object_detected=grip_detected
  - "open"   → command=GRIP, target_diameter=req.width_mm, grip_type=external
               응답: success=True (busy=False 도달), object_detected=False (의미 X)
  - "stop"   → command=STOP. 즉시 응답 (busy 무관)

force 단위 변환:
  SetGripper.force_n (Newton) → FGCommand.target_force (percentage 0-100)
  - 2FG7 spec: max=140N, min=20N (사용자 datasheet)
  - clamp + 비율 변환: pct = (clamp(force_n, MIN, MAX) - MIN) / (MAX - MIN) * (100 - PCT_MIN) + PCT_MIN
    - 또는 단순 비율: pct = clamp(force_n, MIN, MAX) / MAX * 100
    - 단순 비율 채택 (쉬운 매핑). force_n=20 → 14.3%, force_n=140 → 100%, force_n=70 → 50%

settle:
  command publish 후 status 한 cycle은 stale (이전 sample). FGStatus가 50Hz이므로
  ~20ms 안에 갱신. 50ms wait 후 polling 시작 + busy=False (또는 timeout) 까지.

미실행 robot kit:
  /fg_status 토픽이 절대 안 도착하면 timeout 반환 (gripper_no_status). robot kit
  연결 실패는 onrobot_driver 책임 — 본 노드는 단순 bridge.
"""

from __future__ import annotations

import threading
import time
from typing import Optional

import rclpy
from onrobot_msgs.msg import FGCommand, FGStatus
from rclpy.callback_groups import ReentrantCallbackGroup
from rclpy.executors import MultiThreadedExecutor
from rclpy.node import Node
from voice_robot_interfaces.srv import SetGripper


# 단위 변환 — 사용자 spec (2FG7 datasheet).
DEFAULT_MAX_FORCE_N = 140.0
DEFAULT_MIN_FORCE_N = 20.0


def force_n_to_percent(force_n: float, max_force_n: float, min_force_n: float) -> float:
    """Newton → percentage (0-100), clamp 포함.

    단순 비율 (force_n / max_force_n * 100). force_n < min_force_n이면 min에 클램프.
    Why 단순 비율 (min을 0%로 매핑 안 함): OnRobot driver가 percentage를 받으면
    내부적으로 다시 N 환산할 때 0%가 0N이 아니라 minimum effective force일 가능성.
    의미 보존 위해 1:1 비율.
    """
    f = max(min(float(force_n), max_force_n), min_force_n)
    return f / max_force_n * 100.0


class GripperServiceNode(Node):
    def __init__(self) -> None:
        super().__init__("onrobot_gripper_service_node")

        # ── Parameters ────────────────────────────────────────────
        self.declare_parameter("service_name", "/ur5/set_gripper")
        self.declare_parameter("fg_command_topic", "/fg_command")
        self.declare_parameter("fg_status_topic", "/fg_status")
        self.declare_parameter("max_force_n", DEFAULT_MAX_FORCE_N)
        self.declare_parameter("min_force_n", DEFAULT_MIN_FORCE_N)
        # close action 시 grip_detected polling 최대 시간.
        self.declare_parameter("grip_timeout_sec", 5.0)
        # command publish 후 stale status 방지 settle.
        self.declare_parameter("command_settle_sec", 0.1)
        # busy=False 안정화 polling 간격.
        self.declare_parameter("status_poll_interval_sec", 0.05)
        # grip_type. 0=external (default, 대부분 pickplace). 1=internal.
        self.declare_parameter("grip_type", 0)
        # target_diameter ≈ raw_diameter일 때 driver가 noop으로 처리 (motion 없음).
        # 이 deadband 안에 들면 early SUCCESS 처리. 2.0mm = 2FG7 정밀도 ±0.5mm + 마진.
        self.declare_parameter("target_reached_epsilon_mm", 2.0)

        p = self.get_parameter
        self._service_name = p("service_name").value
        self._fg_command_topic = p("fg_command_topic").value
        self._fg_status_topic = p("fg_status_topic").value
        self._max_force_n = float(p("max_force_n").value)
        self._min_force_n = float(p("min_force_n").value)
        self._grip_timeout = float(p("grip_timeout_sec").value)
        self._settle = float(p("command_settle_sec").value)
        self._poll_interval = float(p("status_poll_interval_sec").value)
        self._grip_type = int(p("grip_type").value)
        self._target_reached_epsilon_mm = float(p("target_reached_epsilon_mm").value)

        # ── State ─────────────────────────────────────────────────
        self._latest_status: Optional[FGStatus] = None
        self._status_lock = threading.Lock()

        # ── Pub / Sub / Service ────────────────────────────────────
        self._cbg = ReentrantCallbackGroup()
        self._cmd_pub = self.create_publisher(FGCommand, self._fg_command_topic, 10)
        self._status_sub = self.create_subscription(
            FGStatus, self._fg_status_topic, self._on_status, 10,
            callback_group=self._cbg,
        )
        self._srv = self.create_service(
            SetGripper, self._service_name, self._on_set_gripper,
            callback_group=self._cbg,
        )

        self.get_logger().info(
            f"onrobot_gripper_service_node started. "
            f"service={self._service_name} "
            f"fg_cmd={self._fg_command_topic} fg_status={self._fg_status_topic} "
            f"force_range_n=[{self._min_force_n}, {self._max_force_n}] "
            f"grip_type={self._grip_type}"
        )

    # ── Status caching ────────────────────────────────────────────

    def _on_status(self, msg: FGStatus) -> None:
        with self._status_lock:
            self._latest_status = msg

    def _get_status(self) -> Optional[FGStatus]:
        with self._status_lock:
            return self._latest_status

    # ── Service handler ───────────────────────────────────────────

    def _on_set_gripper(self, req, resp):
        action = (req.action or "").strip().lower()
        if action == "stop":
            return self._handle_stop(req, resp)
        if action in ("close", "open"):
            return self._handle_grip(req, resp, action)
        resp.success = False
        resp.object_detected = False
        resp.message = f"unsupported action: {req.action!r} (use close/open/stop)"
        return resp

    def _handle_stop(self, req, resp):
        cmd = FGCommand()
        cmd.command = FGCommand.STOP
        cmd.target_diameter = 0.0
        cmd.target_force = 0.0
        cmd.grip_type = self._grip_type
        self._cmd_pub.publish(cmd)
        resp.success = True
        resp.object_detected = False
        resp.message = "stop_published"
        return resp

    def _handle_grip(self, req, resp, action: str):
        # 단위 변환 + clamp.
        force_n_in = float(req.force_n) if req.force_n else self._min_force_n
        target_force_pct = force_n_to_percent(
            force_n_in, self._max_force_n, self._min_force_n,
        )
        target_diameter_mm = float(req.width_mm) if req.width_mm else 0.0

        cmd = FGCommand()
        cmd.command = FGCommand.GRIP
        cmd.target_diameter = target_diameter_mm
        cmd.target_force = target_force_pct
        cmd.grip_type = self._grip_type
        self._cmd_pub.publish(cmd)
        self.get_logger().info(
            f"set_gripper({action}) → target_diameter={target_diameter_mm}mm "
            f"target_force={target_force_pct:.1f}% (input force_n={force_n_in}) "
            f"grip_type={self._grip_type}"
        )

        # settle — command 도달 + status 다음 cycle 갱신 대기.
        time.sleep(self._settle)

        # Early SUCCESS: target ≈ current raw_diameter면 driver가 noop으로 처리.
        # 이 경우 busy=True가 한 번도 켜지지 않으므로 사이클 polling은 timeout.
        # 결과(diameter)가 목적이라 motion 없는 것도 정상 SUCCESS.
        #
        # 2026-05-15 실로봇 검증: target=55, current=54.8(delta 0.2mm) → driver noop
        # 확정. EPSILON 2.0mm로 driver deadband 흡수 (2FG7 raw_diameter ±0.5mm 정밀도
        # + 안전 마진).
        initial = self._get_status()
        if initial is not None:
            delta = abs(float(initial.raw_diameter) - target_diameter_mm)
            if delta < self._target_reached_epsilon_mm:
                resp.success = True
                resp.object_detected = bool(initial.grip_detected)
                resp.message = (
                    f"already_at_target: action={action} "
                    f"target_diameter={target_diameter_mm}mm "
                    f"raw_diameter={float(initial.raw_diameter):.2f}mm "
                    f"delta={delta:.2f}mm < epsilon={self._target_reached_epsilon_mm}mm"
                )
                return resp

        # busy=True → busy=False 사이클 완성까지 polling.
        ok_cycle, seen_busy = self._wait_motion_cycle(self._grip_timeout)

        # Fallback: busy 사이클 못 봤지만 target 도달했으면 SUCCESS (status frame miss
        # 케이스 — onrobot driver의 fg_status publish가 짧은 motion을 놓친 가능성).
        latest = self._get_status()
        if latest is not None:
            final_delta = abs(float(latest.raw_diameter) - target_diameter_mm)
            if not (seen_busy and ok_cycle) and final_delta < self._target_reached_epsilon_mm:
                resp.success = True
                resp.object_detected = bool(latest.grip_detected)
                resp.message = (
                    f"reached_without_busy_cycle: action={action} "
                    f"target_diameter={target_diameter_mm}mm "
                    f"raw_diameter={float(latest.raw_diameter):.2f}mm "
                    f"delta={final_delta:.2f}mm (busy cycle missed but target reached)"
                )
                return resp

        if not seen_busy:
            resp.success = False
            resp.object_detected = False
            resp.message = (
                f"no_motion_detected: busy never True within {self._grip_timeout}s "
                f"(action={action} target_diameter={target_diameter_mm}mm)"
            )
            return resp
        if not ok_cycle:
            resp.success = False
            resp.object_detected = False
            resp.message = (
                f"timeout waiting for busy=False after motion started ({self._grip_timeout}s)"
            )
            return resp

        grip_detected = bool(latest.grip_detected) if latest is not None else False

        # close: object_detected = grip_detected.
        # open: object_detected는 의미 X (open한 후 잡힌 게 없는 게 정상). 그러나
        #       grip_detected가 True면 뭔가 끼었거나 close 직후 open을 호출한 케이스 — 그대로 노출.
        resp.success = True
        resp.object_detected = grip_detected
        resp.message = (
            f"action={action} target_diameter={target_diameter_mm}mm "
            f"target_force={target_force_pct:.1f}% "
            f"actual_width={latest.actual_width_with_offset:.1f}mm"
            if latest is not None else
            f"action={action} (status unavailable)"
        )
        return resp

    def _wait_motion_cycle(self, timeout_sec: float) -> tuple[bool, bool]:
        """busy=True → busy=False 사이클 완성까지 polling.

        반환: (cycle_complete, seen_busy)
          - seen_busy=False  : busy=True 한 번도 못 봄 (motion 안 시작)
          - seen_busy=True, cycle_complete=False  : busy=True 봤지만 busy=False 도달 전 timeout
          - seen_busy=True, cycle_complete=True   : 사이클 완성 (정상)

        status 미수신은 seen_busy=False로 보고.
        """
        deadline = time.monotonic() + timeout_sec
        seen_busy = False
        while time.monotonic() < deadline:
            latest = self._get_status()
            if latest is not None:
                if latest.busy:
                    seen_busy = True
                elif seen_busy:
                    return True, True
            time.sleep(self._poll_interval)
        return False, seen_busy


def main() -> None:
    rclpy.init()
    node = GripperServiceNode()
    # service handler가 status sub와 동시 호출되어야 polling 가능 → MultiThread.
    executor = MultiThreadedExecutor(num_threads=4)
    executor.add_node(node)
    try:
        executor.spin()
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == "__main__":
    main()
