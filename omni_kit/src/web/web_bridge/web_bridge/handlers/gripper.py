"""GripperHandler — cmd/gripper 처리.

흐름:
  cmd/gripper {width, force}
      ↓
  SetGripper.srv (action="close" 고정, width_mm, force_n)
      ↓
  onrobot_gripper_service (FGCommand.GRIP publish + FGStatus polling)
      ↓
  SetGripper.Response (success, object_detected, message)
      ↓
  evt/event GRIPPER_DONE / GRIPPER_FAILED

설계 결정 (docs/web_mqtt_bridge.md §4.4 참조):
- web payload는 width/force만. commandType/speed/action 모두 제외.
- adapter는 SetGripper.srv `action`을 "close"로 고정 — OnRobot 2FG7 입장에서
  close/open이 동일 FGCommand.GRIP이며 target_diameter 절대값으로 동작하므로
  라벨이 의미 없음. "close"는 object_detected 해석에 유리.
- objectDetected는 OnRobot의 grip_detected 그대로 echo. 2FG7 brake가 자체적으로
  물체 닿으면 정지+고정하는 거동을 활용.
- gripper 단독 stop은 1차 MVP 미포함 — cmd/stop이 robot 전체 정지로 처리.
"""
from __future__ import annotations

from typing import List

from rclpy.callback_groups import CallbackGroup
from rclpy.node import Node

from voice_robot_interfaces.srv import SetGripper

from ..event_publisher import EventPublisher
from ..state_cache import StateCache
from .base import BaseHandler


class GripperHandler(BaseHandler):
    @property
    def categories(self) -> List[str]:
        return ["gripper"]

    def __init__(
        self,
        node: Node,
        events: EventPublisher,
        state: StateCache,
        *,
        set_gripper_path: str,
        cbg: CallbackGroup,
    ):
        super().__init__(node, events, state)
        self._set_gripper_path = set_gripper_path
        self._gripper_cli = node.create_client(
            SetGripper, set_gripper_path, callback_group=cbg,
        )

    def handle(self, category: str, payload: dict, correlation_id: str) -> None:
        width = float(payload.get("width", 0.0))
        force = float(payload.get("force", 0.0))

        if not self._gripper_cli.service_is_ready():
            self._node.get_logger().warn(
                f"cmd/gripper: {self._set_gripper_path} unavailable"
            )
            self._events.publish_event(
                {
                    "eventType": "GRIPPER_FAILED",
                    "result": "FAILURE",
                    "errorCode": "BR-005",
                    "reason": "gripper_service_unavailable",
                },
                correlation_id,
            )
            return

        # action="close" 고정 — OnRobot 입장 동일 GRIP. width/force만 의미 있음.
        req = SetGripper.Request()
        req.action = "close"
        req.width_mm = width
        req.force_n = force
        fut = self._gripper_cli.call_async(req)

        def _on_done(f):
            try:
                resp = f.result()
            except Exception as exc:  # pylint: disable=broad-except
                self._node.get_logger().error(f"cmd/gripper call failed: {exc}")
                self._events.publish_event(
                    {
                        "eventType": "GRIPPER_FAILED",
                        "result": "FAILURE",
                        "errorCode": "BR-005",
                        "reason": "gripper_call_exception",
                        "message": str(exc),
                    },
                    correlation_id,
                )
                return

            success = bool(getattr(resp, "success", False)) if resp else False
            object_detected = bool(getattr(resp, "object_detected", False)) if resp else False
            message = str(getattr(resp, "message", "")) if resp else ""

            if success:
                self._events.publish_event(
                    {
                        "eventType": "GRIPPER_DONE",
                        "result": "SUCCESS",
                        "objectDetected": object_detected,
                        "message": message,
                    },
                    correlation_id,
                )
            else:
                self._events.publish_event(
                    {
                        "eventType": "GRIPPER_FAILED",
                        "result": "FAILURE",
                        "errorCode": "RB-200",
                        "objectDetected": object_detected,
                        "message": message,
                    },
                    correlation_id,
                )

        fut.add_done_callback(_on_done)
        self._node.get_logger().info(
            f"cmd/gripper → {self._set_gripper_path} "
            f"width={width}mm force={force}N (action=close)"
        )
