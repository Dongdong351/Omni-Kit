"""joint_state_sentinel — wait for the pendant ▶ Play signal.

phase1_mvp.launch.py uses this as an event source: the launch starts the
sentinel alongside UR Driver, then registers OnProcessExit(target=sentinel)
to fire voice_stack only after the user actually pressed PolyScope ▶ Play
and the External Control program is running on the pendant.

Signal: `/io_and_status_controller/robot_program_running` (`std_msgs/Bool`)
        published by ur_controllers' gpio_controller. `data=True` exactly
        when the External Control program is running on the pendant — so
        it tracks "▶ Play / ■ Stop" rather than "controller_manager has
        activated controllers" (which fires regardless of pendant state).
        QoS is TRANSIENT_LOCAL (latched) on the publisher side; we match
        that so the latest value is delivered immediately on subscription.

Behavior:
  - data=False (or initial latched False)  → log + keep waiting
  - data=True (pendant ▶ Play pressed)     → INFO log, exit cleanly (exit 0)
  - warn_timeout_s elapsed with no True    → WARN log once, keep waiting
  - never fails on timeout — user paces when ▶ Play is pressed

We exit by completing a Future and using spin_until_future_complete; this is
the canonical rclpy pattern for "spin until some condition" and avoids the
shutdown-from-callback footgun (rclpy.spin does not always return cleanly
when shutdown is called from inside a timer callback).
"""

from __future__ import annotations

import sys

import rclpy
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
from rclpy.task import Future
from std_msgs.msg import Bool


PROGRAM_RUNNING_TOPIC = "/io_and_status_controller/robot_program_running"


class JointStateSentinel(Node):
    def __init__(self) -> None:
        super().__init__("joint_state_sentinel")

        self.declare_parameter("warn_timeout_s", 20.0)
        warn_timeout = float(self.get_parameter("warn_timeout_s").value)

        self._got_true = False
        self._warned = False
        self.done: Future = Future()

        # gpio_controller publishes with TRANSIENT_LOCAL (latched) durability
        # so subscribers see the most recent value immediately on match. We
        # mirror that here — otherwise the QoS mismatch would silently drop
        # the latched message.
        latched_qos = QoSProfile(
            durability=DurabilityPolicy.TRANSIENT_LOCAL,
            reliability=ReliabilityPolicy.RELIABLE,
            depth=1,
        )
        self._sub = self.create_subscription(
            Bool, PROGRAM_RUNNING_TOPIC, self._on_program_running, latched_qos,
        )

        # Warn once after warn_timeout_s, then keep waiting silently.
        # Cancelled the moment the program transitions to running.
        self._warn_timer = self.create_timer(warn_timeout, self._on_warn_timeout)

        self.get_logger().info(
            f"waiting for {PROGRAM_RUNNING_TOPIC} == True — "
            f"press PolyScope ▶ Play on the pendant "
            f"(warn after {warn_timeout:.0f}s, no timeout failure)"
        )

    def _on_program_running(self, msg: Bool) -> None:
        if self._got_true:
            return

        if not msg.data:
            # Latched-False is the expected initial state until the user
            # presses ▶ Play. Log once at debug level; verbose info would
            # spam if the user toggles ▶/■ before voice_stack comes up.
            self.get_logger().info(
                "robot_program_running=False — pendant ▶ not pressed yet, "
                "continuing to wait"
            )
            return

        # data=True — pendant ▶ Play is active, External Control program running.
        self._got_true = True
        self._warn_timer.cancel()
        self.get_logger().info(
            f"{PROGRAM_RUNNING_TOPIC}=True — pendant ▶ Play detected. "
            "Exiting sentinel (voice_stack will follow)."
        )

        # Signal main loop — spin_until_future_complete returns next tick.
        if not self.done.done():
            self.done.set_result(True)

    def _on_warn_timeout(self) -> None:
        if self._got_true or self._warned:
            return
        self._warned = True
        self._warn_timer.cancel()
        self.get_logger().warn(
            f"pendant ▶ still pending — {PROGRAM_RUNNING_TOPIC}=True not seen yet. "
            "Continuing to wait (no timeout failure)."
        )


def main(args=None) -> None:
    rclpy.init(args=args)
    node = JointStateSentinel()
    try:
        rclpy.spin_until_future_complete(node, node.done)
    except KeyboardInterrupt:
        pass
    finally:
        try:
            node.destroy_node()
        except Exception:
            pass
        if rclpy.ok():
            rclpy.shutdown()
    sys.exit(0)


if __name__ == "__main__":
    main()
