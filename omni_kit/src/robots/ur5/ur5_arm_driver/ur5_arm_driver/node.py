"""ur5_arm_driver_node — ROS2 node hosting motion srvs for the UR5.

Per D-13 this node is the *only* place where mm/deg <-> m/rad conversion
happens on the ur5_arm side. UR5Arm itself stays SI-only.

MoveToWaypoint.srv is hosted here. Name-based lookup is not implemented
(the waypoint_store package was never built out); the handler responds
with an explicit "not implemented" failure so the srv exists and can be
discovered.

A MultiThreadedExecutor + ReentrantCallbackGroup on /ur5/emergency_stop
is required so that estop can preempt a blocking move.
"""

import rclpy
from rclpy.callback_groups import (
    MutuallyExclusiveCallbackGroup,
    ReentrantCallbackGroup,
)
from rclpy.executors import MultiThreadedExecutor
from rclpy.node import Node

from voice_robot_interfaces.srv import (
    EmergencyStop,
    JogPose,
    MoveToWaypoint,
    SetFreedrive,
)

from .ur5_arm import UR5Arm
from .units import deg_to_rad, mm_to_m


class UR5ArmDriverNode(Node):
    def __init__(self) -> None:
        super().__init__("ur5_arm_driver_node")

        self.declare_parameter("robot_ip", "127.0.0.1")
        self.declare_parameter("auto_connect", True)
        robot_ip = self.get_parameter("robot_ip").value
        auto_connect = bool(self.get_parameter("auto_connect").value)

        self._arm = UR5Arm(robot_ip)
        if auto_connect:
            if self._arm.connect():
                self.get_logger().info(f"UR5Arm connected at {robot_ip}")
            else:
                self.get_logger().error(
                    f"UR5Arm connection failed at {robot_ip}; "
                    "srv calls will return errors until reconnect succeeds"
                )

        # Estop must run while a move srv is still in flight, so it gets a
        # Reentrant group. Other motion srvs are mutually exclusive among
        # themselves to keep moves serialized.
        motion_cbg = MutuallyExclusiveCallbackGroup()
        estop_cbg = ReentrantCallbackGroup()

        self._srv_move = self.create_service(
            MoveToWaypoint,
            "/ur5/move_to_waypoint",
            self._on_move_to_waypoint,
            callback_group=motion_cbg,
        )
        self._srv_jog = self.create_service(
            JogPose,
            "/ur5/jog_pose",
            self._on_jog_pose,
            callback_group=motion_cbg,
        )
        self._srv_freedrive = self.create_service(
            SetFreedrive,
            "/ur5/set_freedrive",
            self._on_set_freedrive,
            callback_group=motion_cbg,
        )
        self._srv_estop = self.create_service(
            EmergencyStop,
            "/ur5/emergency_stop",
            self._on_emergency_stop,
            callback_group=estop_cbg,
        )

    # ---- srv handlers ----

    def _on_move_to_waypoint(
        self, request: MoveToWaypoint.Request, response: MoveToWaypoint.Response
    ) -> MoveToWaypoint.Response:
        response.success = False
        response.message = (
            "MoveToWaypoint not implemented (waypoint_store not available)"
        )
        return response

    def _on_jog_pose(
        self, request: JogPose.Request, response: JogPose.Response
    ) -> JogPose.Response:
        # mm -> m, deg -> rad: this is the conversion site (D-13).
        dxyz_m = (
            mm_to_m(request.dxyz_mm.x),
            mm_to_m(request.dxyz_mm.y),
            mm_to_m(request.dxyz_mm.z),
        )
        drxryrz_rad = (
            deg_to_rad(request.drxryrz_deg.x),
            deg_to_rad(request.drxryrz_deg.y),
            deg_to_rad(request.drxryrz_deg.z),
        )
        ok, msg = self._arm.jog(
            request.frame or "base",
            dxyz_m,
            drxryrz_rad,
            vel_scale=request.vel_scale if request.vel_scale > 0.0 else 0.3,
        )
        response.success = ok
        response.message = msg
        return response

    def _on_set_freedrive(
        self, request: SetFreedrive.Request, response: SetFreedrive.Response
    ) -> SetFreedrive.Response:
        response.success = self._arm.set_freedrive(bool(request.enable))
        return response

    def _on_emergency_stop(
        self, request: EmergencyStop.Request, response: EmergencyStop.Response
    ) -> EmergencyStop.Response:
        ok = self._arm.emergency_stop(graceful=bool(request.graceful))
        response.acknowledged = ok
        if not ok:
            self.get_logger().error(
                f"emergency_stop NOT acknowledged (source={request.source!r})"
            )
        else:
            self.get_logger().warn(
                f"emergency_stop acknowledged "
                f"(graceful={request.graceful}, source={request.source!r})"
            )
        return response

    # ---- helpers ----

    def shutdown(self) -> None:
        try:
            self._arm.disconnect()
        except Exception:
            pass


def main() -> None:
    rclpy.init()
    node = UR5ArmDriverNode()
    executor = MultiThreadedExecutor(num_threads=4)
    executor.add_node(node)
    try:
        executor.spin()
    except KeyboardInterrupt:
        pass
    finally:
        node.shutdown()
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == "__main__":
    main()
