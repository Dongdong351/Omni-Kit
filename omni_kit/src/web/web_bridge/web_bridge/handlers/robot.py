"""RobotHandler — cmd/stop, cmd/move, cmd/freedrive 처리.

ROS service (EmergencyStop, SetFreedrive) + action (MoveToPose) 호출 + 결과 → evt 회신.
motion_state 'error' 전이도 RobotHandler 책임 (external estop 감지).
"""
from __future__ import annotations

from typing import Dict, List

from rclpy.action import ActionClient
from rclpy.callback_groups import CallbackGroup
from rclpy.node import Node

from geometry_msgs.msg import Vector3
from std_srvs.srv import Trigger
from voice_robot_interfaces.action import MoveToPose
from voice_robot_interfaces.srv import EmergencyStop, SetFreedrive

from ..event_publisher import EventPublisher
from ..state_cache import StateCache
from .base import BaseHandler


class RobotHandler(BaseHandler):
    @property
    def categories(self) -> List[str]:
        # cmd/move_tcp + cmd/move_joint는 facade pattern — 1차 MVP는 기존 cmd/move와
        # 동일 path (Pilz plan+execute) 사용. 미래 streaming 도입 시 외부 토픽 contract
        # 그대로 두고 내부 매핑만 교체 가능.
        return ["stop", "freedrive", "move", "recover", "move_tcp", "move_joint"]

    def __init__(
        self,
        node: Node,
        events: EventPublisher,
        state: StateCache,
        *,
        estop_path: str,
        freedrive_path: str,
        recover_path: str,
        move_action_path: str,
        freedrive_timeout_default: float,
        cbg: CallbackGroup,
    ):
        super().__init__(node, events, state)
        self._estop_path = estop_path
        self._freedrive_path = freedrive_path
        self._recover_path = recover_path
        self._move_action_path = move_action_path
        self._freedrive_default_timeout = freedrive_timeout_default
        self._cbg = cbg

        self._estop_cli = node.create_client(EmergencyStop, estop_path, callback_group=cbg)
        self._freedrive_cli = node.create_client(SetFreedrive, freedrive_path, callback_group=cbg)
        self._recover_cli = node.create_client(Trigger, recover_path, callback_group=cbg)
        self._move_action_cli = ActionClient(node, MoveToPose, move_action_path, callback_group=cbg)

        self._freedrive_timer = None
        self._freedrive_active: bool = False
        self._pending_moves: Dict[str, object] = {}

        # motion_state 'error' 진입 시 external estop 감지 publish.
        state.on_motion_change.append(self._on_motion_change)

    # ── dispatch ──────────────────────────────────────────────────────

    def handle(self, category: str, payload: dict, correlation_id: str) -> None:
        if category == "stop":
            self._handle_stop(payload, correlation_id)
        elif category == "freedrive":
            self._handle_freedrive(payload, correlation_id)
        elif category in ("move", "move_tcp"):
            # move_tcp는 move의 alias — 같은 path. 외부 토픽만 분리해서 의도 명시.
            self._handle_move(payload, correlation_id)
        elif category == "move_joint":
            self._handle_move_joint(payload, correlation_id)
        elif category == "recover":
            self._handle_recover(payload, correlation_id)
        else:
            self._node.get_logger().warn(f"RobotHandler: unknown category {category}")

    # ── cmd/stop ──────────────────────────────────────────────────────

    def _handle_stop(self, payload: dict, correlation_id: str) -> None:
        """cmd/stop → SW halt service (URScript stopj 발행).

        주의: "emergency_stop" service 이름은 historical. 실제 동작은 SW halt(stopj)로
        감속 정지이며, 펜던트 빨간 버튼이 트리거하는 전기 차단형 E-Stop과 다름.
        진짜 E-Stop은 evt/safety의 SafetyMode `ROBOT_EMERGENCY_STOP`/`SYSTEM_EMERGENCY_STOP`로 노출.

        §13 cmd/stop payload: `{reason}`. graceful 필드는 §13 미명세 — default false (hard).
        """
        reason = str(payload.get("reason", "USER_REQUEST"))
        graceful = bool(payload.get("graceful", False))
        if not self._estop_cli.service_is_ready():
            self._node.get_logger().warn(
                f"cmd/stop: {self._estop_path} unavailable"
            )
            self._events.publish_event(
                {
                    "eventType": "EXECUTION_FAILED",
                    "result": "FAILURE",
                    "errorCode": "BR-001",
                    "reason": "estop_service_unavailable",
                },
                correlation_id,
            )
            return
        req = EmergencyStop.Request()
        req.graceful = graceful
        req.source = reason
        fut = self._estop_cli.call_async(req)

        def _on_done(f):
            try:
                resp = f.result()
                ack = bool(getattr(resp, "acknowledged", False)) if resp else False
            except Exception as exc:  # pylint: disable=broad-except
                self._node.get_logger().error(f"cmd/stop call failed: {exc}")
                ack = False
            self._events.publish_event(
                {
                    "eventType": "STOP_TRIGGERED",
                    "result": "SUCCESS" if ack else "FAILURE",
                    "trigger": "user",
                    "reason": reason,
                },
                correlation_id,
            )

        fut.add_done_callback(_on_done)
        self._node.get_logger().warn(
            f"cmd/stop → {self._estop_path} graceful={graceful} reason={reason!r}"
        )

    # ── cmd/freedrive ─────────────────────────────────────────────────

    def _handle_freedrive(self, payload: dict, correlation_id: str) -> None:
        """cmd/freedrive → set_freedrive service + bridge timer.

        §13 cmd/freedrive payload: `{enabled, timeoutSeconds}`. timeoutSeconds 누락 시
        config의 freedrive_default_timeout_sec 사용.
        """
        enable = bool(payload.get("enabled", payload.get("enable", False)))
        timeout_sec = float(payload.get("timeoutSeconds", self._freedrive_default_timeout))
        if not self._freedrive_cli.service_is_ready():
            self._node.get_logger().warn(
                f"cmd/freedrive: {self._freedrive_path} unavailable"
            )
            self._events.publish_freedrive(
                self._freedrive_active, "service_unavailable", correlation_id,
            )
            return
        req = SetFreedrive.Request()
        req.enable = enable
        fut = self._freedrive_cli.call_async(req)

        def _on_done(f):
            try:
                resp = f.result()
                success = bool(getattr(resp, "success", False)) if resp else False
            except Exception as exc:  # pylint: disable=broad-except
                self._node.get_logger().error(f"cmd/freedrive call failed: {exc}")
                success = False
            if not success:
                self._events.publish_freedrive(
                    self._freedrive_active, "service_failure", correlation_id,
                )
                return
            if enable:
                self._freedrive_active = True
                self._cancel_freedrive_timer()
                # rclpy timer는 한 번 fire 후 cancel — one-shot이 없어 fire 시 manual cancel.
                self._freedrive_timer = self._node.create_timer(
                    timeout_sec, self._freedrive_auto_expire, callback_group=self._cbg,
                )
                self._events.publish_freedrive(
                    True, "user_request", correlation_id, remaining=timeout_sec,
                )
            else:
                self._freedrive_active = False
                self._cancel_freedrive_timer()
                self._events.publish_freedrive(False, "user_request", correlation_id)

        fut.add_done_callback(_on_done)
        self._node.get_logger().info(
            f"cmd/freedrive → {self._freedrive_path} "
            f"enable={enable} timeout={timeout_sec}s"
        )

    def _cancel_freedrive_timer(self) -> None:
        if self._freedrive_timer is not None:
            try:
                self._freedrive_timer.cancel()
            except Exception:  # pylint: disable=broad-except
                pass
            self._freedrive_timer = None

    def _freedrive_auto_expire(self) -> None:
        """timeoutSeconds 만료 — set_freedrive(false) 자동 호출 + evt 알림."""
        self._cancel_freedrive_timer()
        if not self._freedrive_active:
            return
        self._node.get_logger().warn("freedrive auto-expire (timeout) — disabling")
        if not self._freedrive_cli.service_is_ready():
            self._freedrive_active = False
            self._events.publish_freedrive(False, "timeout_no_service", "")
            return
        req = SetFreedrive.Request()
        req.enable = False
        fut = self._freedrive_cli.call_async(req)

        def _done(_f):
            self._freedrive_active = False
            self._events.publish_freedrive(False, "timeout", "")

        fut.add_done_callback(_done)

    # ── cmd/move ──────────────────────────────────────────────────────

    def _handle_move(self, payload: dict, correlation_id: str) -> None:
        """cmd/move → move_to_pose action.

        §13 cmd/move payload: stepOrder, actionType, posX/Y/Z(mm), rotX/Y/Z(deg),
        jointAngles, motionType (MOVE_L/MOVE_J), speed, acceleration, blendRadius.
        매핑:
          actionType=HOME → reference_frame="home" (PTP only)
          actionType=MOVE/PICK/PLACE → reference_frame="base"
          motionType=MOVE_L → "LIN", MOVE_J → "PTP"
          jointAngles는 무시 (action은 pose 기반). blendRadius도 무시 (Pilz single-step).
        진행:
          - 즉시 STEP_STARTED publish (correlationId 매칭)
          - goal accept 실패 / server unavailable → STEP_FAILED
          - result success → STEP_COMPLETED, fail → STEP_FAILED
        """
        action_type = str(payload.get("actionType", "MOVE")).upper()
        motion_type_in = str(payload.get("motionType", "MOVE_J")).upper()
        step_order = payload.get("stepOrder")

        if action_type == "HOME":
            reference_frame = "home"
            motion_type = "PTP"
            home_name = str(payload.get("homeName", ""))
        else:
            reference_frame = "base"
            motion_type = "LIN" if motion_type_in == "MOVE_L" else "PTP"
            home_name = ""

        if not self._move_action_cli.wait_for_server(timeout_sec=0.5):
            self._node.get_logger().warn(
                f"cmd/move: {self._move_action_path} server unavailable"
            )
            self._events.publish_event(
                {
                    "eventType": "STEP_FAILED",
                    "result": "FAILURE",
                    "errorCode": "BR-002",
                    "reason": "move_action_server_unavailable",
                    "stepOrder": step_order,
                },
                correlation_id,
            )
            return

        goal = MoveToPose.Goal()
        goal.reference_frame = reference_frame
        goal.motion_type = motion_type
        goal.position_mm = Vector3(
            x=float(payload.get("posX", 0.0)),
            y=float(payload.get("posY", 0.0)),
            z=float(payload.get("posZ", 0.0)),
        )
        goal.orientation_rpy_deg = Vector3(
            x=float(payload.get("rotX", 0.0)),
            y=float(payload.get("rotY", 0.0)),
            z=float(payload.get("rotZ", 0.0)),
        )
        goal.home_name = home_name
        goal.vel_scale = float(payload.get("speed", 0.0))
        goal.acc_scale = float(payload.get("acceleration", 0.0))
        goal.dry_run = bool(payload.get("dryRun", False))

        # STEP_STARTED 즉시 publish.
        self._events.publish_event(
            {
                "eventType": "STEP_STARTED",
                "stepOrder": step_order,
                "actionType": action_type,
            },
            correlation_id,
        )

        send_fut = self._move_action_cli.send_goal_async(goal)

        def _on_goal_response(f):
            try:
                handle = f.result()
            except Exception as exc:  # pylint: disable=broad-except
                self._node.get_logger().error(f"cmd/move send_goal failed: {exc}")
                self._events.publish_event(
                    {
                        "eventType": "STEP_FAILED",
                        "result": "FAILURE",
                        "errorCode": "BR-003",
                        "reason": "send_goal_failed",
                        "stepOrder": step_order,
                    },
                    correlation_id,
                )
                return
            if handle is None or not getattr(handle, "accepted", False):
                self._node.get_logger().warn(
                    f"cmd/move goal rejected (correlation={correlation_id})"
                )
                self._events.publish_event(
                    {
                        "eventType": "STEP_FAILED",
                        "result": "FAILURE",
                        "errorCode": "BR-004",
                        "reason": "goal_rejected",
                        "stepOrder": step_order,
                    },
                    correlation_id,
                )
                return
            self._pending_moves[correlation_id] = handle
            result_fut = handle.get_result_async()
            result_fut.add_done_callback(
                lambda rf: self._on_move_result(rf, correlation_id, step_order)
            )

        send_fut.add_done_callback(_on_goal_response)
        self._node.get_logger().info(
            f"cmd/move → {self._move_action_path} type={action_type} "
            f"motion={motion_type} frame={reference_frame} step={step_order}"
        )

    # ── cmd/move_joint ────────────────────────────────────────────────

    def _handle_move_joint(self, payload: dict, correlation_id: str) -> None:
        """cmd/move_joint → move_to_pose action (joint mode).

        payload: `{jointAngles: [j1,j2,j3,j4,j5,j6] (deg) 또는 {j1..j6} dict,
                   speed, acceleration, dryRun, stepOrder}`

        ext_control MoveToPose.action의 `joint_angles_deg` 필드(len==6)로 전달.
        ext_control이 reference_frame/motion_type 무시하고 Pilz plan_to_joint 호출.
        IK 우회 — ISSUE-2(자세 고정), ISSUE-3(frame 정합) 모두 영향 없음.

        진행:
          - 즉시 STEP_STARTED publish (actionType="JOINT")
          - goal accept 실패 / server unavailable → STEP_FAILED
          - result success → STEP_COMPLETED, fail → STEP_FAILED
        """
        step_order = payload.get("stepOrder")
        ja = payload.get("jointAngles", [])
        # list 또는 dict 둘 다 지원 (evt/status currentJointAngles는 dict 형태)
        if isinstance(ja, dict):
            ja = [float(ja.get(f"j{i+1}", 0.0)) for i in range(6)]
        elif isinstance(ja, list):
            ja = [float(v) for v in ja]
        else:
            ja = []

        if len(ja) != 6:
            self._events.publish_event(
                {
                    "eventType": "STEP_FAILED",
                    "result": "FAILURE",
                    "errorCode": "RB-100",
                    "reason": f"jointAngles must have 6 values, got {len(ja)}",
                    "stepOrder": step_order,
                },
                correlation_id,
            )
            return

        if not self._move_action_cli.wait_for_server(timeout_sec=0.5):
            self._node.get_logger().warn(
                f"cmd/move_joint: {self._move_action_path} server unavailable"
            )
            self._events.publish_event(
                {
                    "eventType": "STEP_FAILED",
                    "result": "FAILURE",
                    "errorCode": "BR-002",
                    "reason": "move_action_server_unavailable",
                    "stepOrder": step_order,
                },
                correlation_id,
            )
            return

        goal = MoveToPose.Goal()
        # joint mode 명시 — joint_angles_deg가 len==6이면 ext_control이 다른 필드 무시
        goal.joint_angles_deg = ja
        goal.vel_scale = float(payload.get("speed", 0.0))
        goal.acc_scale = float(payload.get("acceleration", 0.0))
        goal.dry_run = bool(payload.get("dryRun", False))
        # 나머지 필드는 default — ext_control이 joint mode에선 무시

        # STEP_STARTED 즉시 publish.
        self._events.publish_event(
            {
                "eventType": "STEP_STARTED",
                "stepOrder": step_order,
                "actionType": "JOINT",
            },
            correlation_id,
        )

        send_fut = self._move_action_cli.send_goal_async(goal)

        def _on_goal_response(f):
            try:
                handle = f.result()
            except Exception as exc:  # pylint: disable=broad-except
                self._node.get_logger().error(f"cmd/move_joint send_goal failed: {exc}")
                self._events.publish_event(
                    {
                        "eventType": "STEP_FAILED",
                        "result": "FAILURE",
                        "errorCode": "BR-003",
                        "reason": "send_goal_failed",
                        "stepOrder": step_order,
                    },
                    correlation_id,
                )
                return
            if handle is None or not getattr(handle, "accepted", False):
                self._node.get_logger().warn(
                    f"cmd/move_joint goal rejected (correlation={correlation_id})"
                )
                self._events.publish_event(
                    {
                        "eventType": "STEP_FAILED",
                        "result": "FAILURE",
                        "errorCode": "BR-004",
                        "reason": "goal_rejected",
                        "stepOrder": step_order,
                    },
                    correlation_id,
                )
                return
            self._pending_moves[correlation_id] = handle
            result_fut = handle.get_result_async()
            result_fut.add_done_callback(
                lambda rf: self._on_move_result(rf, correlation_id, step_order)
            )

        send_fut.add_done_callback(_on_goal_response)
        self._node.get_logger().info(
            f"cmd/move_joint → {self._move_action_path} ja={ja} step={step_order}"
        )

    def _on_move_result(self, result_future, correlation_id: str, step_order) -> None:
        self._pending_moves.pop(correlation_id, None)
        try:
            wrapped = result_future.result()
            result = wrapped.result if wrapped is not None else None
            success = bool(getattr(result, "success", False)) if result else False
            message = str(getattr(result, "message", "")) if result else ""
        except Exception as exc:  # pylint: disable=broad-except
            self._node.get_logger().error(f"cmd/move result failed: {exc}")
            success = False
            message = str(exc)
        self._events.publish_event(
            {
                "eventType": "STEP_COMPLETED" if success else "STEP_FAILED",
                "result": "SUCCESS" if success else "FAILURE",
                "stepOrder": step_order,
                "message": message,
                "errorCode": None if success else "RB-100",
            },
            correlation_id,
        )

    # ── cmd/recover ──────────────────────────────────────────────────

    def _handle_recover(self, payload: dict, correlation_id: str) -> None:
        """cmd/recover → /ur5/ext/recover (std_srvs/Trigger).

        ROBOT-004 START 매핑. E-Stop / Protective-Stop / Safeguard-Stop 발생 후
        robot을 다시 작업 가능 상태로 복귀시킴. ext_control이 dashboard
        power_on + brake_release + play 3채널 송신 + safety_mode 정상화 대기.

        사전 조건 검증은 backend 책임 (E-Stop 실제 발생 여부, operation_status 등).
        adapter는 무조건 service 호출 + 결과 echo.
        """
        reason = str(payload.get("reason", "USER_REQUEST"))
        if not self._recover_cli.service_is_ready():
            self._node.get_logger().warn(
                f"cmd/recover: {self._recover_path} unavailable"
            )
            self._events.publish_event(
                {
                    "eventType": "RECOVER_FAILED",
                    "result": "FAILURE",
                    "errorCode": "BR-006",
                    "reason": reason,
                    "message": "recover_service_unavailable",
                },
                correlation_id,
            )
            return

        req = Trigger.Request()
        fut = self._recover_cli.call_async(req)

        def _on_done(f):
            try:
                resp = f.result()
                success = bool(getattr(resp, "success", False)) if resp else False
                message = str(getattr(resp, "message", "")) if resp else ""
            except Exception as exc:  # pylint: disable=broad-except
                self._node.get_logger().error(f"cmd/recover call failed: {exc}")
                success = False
                message = str(exc)

            if success:
                self._events.publish_event(
                    {
                        "eventType": "RECOVER_DONE",
                        "result": "SUCCESS",
                        "reason": reason,
                        "message": message,
                    },
                    correlation_id,
                )
            else:
                self._events.publish_event(
                    {
                        "eventType": "RECOVER_FAILED",
                        "result": "FAILURE",
                        "errorCode": "RB-300",
                        "reason": reason,
                        "message": message,
                    },
                    correlation_id,
                )

        fut.add_done_callback(_on_done)
        self._node.get_logger().info(
            f"cmd/recover → {self._recover_path} reason={reason!r}"
        )

    # ── state 전이 콜백 ──────────────────────────────────────────────

    def _on_motion_change(self, prev: str, new: str) -> None:
        """motion_state 'error' 진입 시 STOP_TRIGGERED (external) publish.

        cmd/stop 핸들러에서도 STOP_TRIGGERED를 publish하므로 web 측에서
        중복 처리는 messageId/correlationId dedup 또는 trigger 필드로 구분
        (`trigger:user` = web 발 SW halt, `trigger:external` = 펜던트/안전 등 외부 원인).
        진짜 E-Stop의 mode 자체는 evt/safety의 SafetyMode로 별도 노출.
        """
        self._node.get_logger().debug(f"motion_state: {prev} → {new}")
        if new == "error" and prev != "error":
            self._events.publish_event(
                {
                    "eventType": "STOP_TRIGGERED",
                    "trigger": "external",
                    "previousState": prev,
                },
                correlation_id="",
            )
