"""WebBridgeNode — ROS2 ↔ MQTT bridge 조립자.

토픽 `omnikit/{robot_id}/{cmd|evt}/{category}` 양방향:
  - cmd/* (web → robot): MqttLink → validate_cmd → dispatch → 도메인 handler
  - evt/* (robot → web): StateCache + handler 결과 → EventPublisher

각 구성요소는 단일 책임으로 격리. node.py는 wiring + timer + safety 콜백.
"""
from __future__ import annotations

import time
from typing import Dict

import rclpy
from rclpy.callback_groups import ReentrantCallbackGroup
from rclpy.executors import MultiThreadedExecutor
from rclpy.node import Node

from voice_robot_interfaces.msg import ConversationMessage

from .envelope import MessageIdCache, make_envelope, validate_cmd
from .event_publisher import EventPublisher
from .handlers.base import BaseHandler
from .handlers.gripper import GripperHandler
from .handlers.job import JobHandler
from .handlers.robot import RobotHandler
from .mqtt_link import MqttLink
from .state_cache import StateCache


# ur_dashboard_msgs/SafetyMode enum (값 → 이름).
_SAFETY_MODE_NAMES: Dict[int, str] = {
    1: "NORMAL", 2: "REDUCED", 3: "PROTECTIVE_STOP", 4: "RECOVERY",
    5: "SAFEGUARD_STOP", 6: "SYSTEM_EMERGENCY_STOP", 7: "ROBOT_EMERGENCY_STOP",
    8: "VIOLATION", 9: "FAULT", 10: "VALIDATE_JOINT_ID", 11: "UNDEFINED",
    12: "AUTOMATIC_MODE_SAFEGUARD_STOP", 13: "SYSTEM_THREE_POSITION_ENABLING_STOP",
}


class WebBridgeNode(Node):
    def __init__(self) -> None:
        super().__init__("web_bridge_node")

        # ── Parameters ────────────────────────────────────────────────
        self.declare_parameter("broker_host", "localhost")
        self.declare_parameter("broker_port", 1883)
        self.declare_parameter("mqtt_username", "")
        self.declare_parameter("mqtt_password", "")
        self.declare_parameter("mqtt_keepalive_sec", 30)
        # transport: "tcp" (검증 환경 로컬 mosquitto) | "websockets" (운영 Nginx WSS 종단)
        self.declare_parameter("mqtt_transport", "tcp")
        self.declare_parameter("mqtt_ws_path", "/mqtt")
        self.declare_parameter("robot_id", "2019350996")
        self.declare_parameter("status_publish_rate_hz", 10.0)
        self.declare_parameter("freedrive_default_timeout_sec", 300.0)
        self.declare_parameter("joint_states_topic", "/joint_states")
        self.declare_parameter("tcp_pose_topic", "/tcp_pose_broadcaster/pose")
        self.declare_parameter("motion_state_topic", "/ur5/motion_state")
        self.declare_parameter("safety_mode_topic", "/io_and_status_controller/safety_mode")
        self.declare_parameter("emergency_stop_service", "/ur5/ext/emergency_stop")
        self.declare_parameter("set_freedrive_service", "/ur5/ext/set_freedrive")
        self.declare_parameter("set_gripper_service", "/ur5/set_gripper")
        self.declare_parameter("recover_service", "/ur5/ext/recover")
        self.declare_parameter("save_program_service", "/ur5/ext/save_program")
        self.declare_parameter("run_program_service", "/ur5/ext/run_program")
        self.declare_parameter("move_to_pose_action", "/ur5/move_to_pose")
        self.declare_parameter("conversation_topic", "/llm/conversation")
        self.declare_parameter("message_id_cache_size", 1024)

        p = self.get_parameter
        self._broker_host: str = p("broker_host").value
        self._broker_port: int = int(p("broker_port").value)
        self._mqtt_username: str = p("mqtt_username").value
        self._mqtt_password: str = p("mqtt_password").value
        self._mqtt_keepalive: int = int(p("mqtt_keepalive_sec").value)
        self._mqtt_transport: str = p("mqtt_transport").value
        self._mqtt_ws_path: str = p("mqtt_ws_path").value
        self._robot_id: str = p("robot_id").value
        self._status_rate: float = float(p("status_publish_rate_hz").value)
        self._joint_states_topic: str = p("joint_states_topic").value
        self._tcp_pose_topic: str = p("tcp_pose_topic").value
        self._motion_state_topic: str = p("motion_state_topic").value
        self._safety_mode_topic: str = p("safety_mode_topic").value
        self._emergency_stop_service: str = p("emergency_stop_service").value
        self._set_freedrive_service: str = p("set_freedrive_service").value
        self._set_gripper_service: str = p("set_gripper_service").value
        self._recover_service: str = p("recover_service").value
        self._save_program_service: str = p("save_program_service").value
        self._run_program_service: str = p("run_program_service").value
        self._freedrive_default_timeout: float = float(p("freedrive_default_timeout_sec").value)
        self._move_to_pose_action_path: str = p("move_to_pose_action").value
        self._conversation_topic: str = p("conversation_topic").value

        # ── Topic prefix (§13.1) ─────────────────────────────────────
        self._topic_root = f"omnikit/{self._robot_id}"
        self._heartbeat_topic = "omnikit/system/heartbeat"

        # ── Idempotency cache (M5에서 활용) ──────────────────────────
        self._msg_id_cache = MessageIdCache(int(p("message_id_cache_size").value))

        # ── Callback group (모든 ROS sub/service 호출이 같이 사용) ────
        self._cbg = ReentrantCallbackGroup()

        # ── State cache (evt/status 합성용 + 전이 콜백) ─────────────
        self._state = StateCache(
            self,
            joint_topic=self._joint_states_topic,
            tcp_topic=self._tcp_pose_topic,
            motion_topic=self._motion_state_topic,
            safety_topic=self._safety_mode_topic,
            cbg=self._cbg,
        )

        # ── /llm/conversation sub — evt/conversation forward용 ──────
        # llm_agent_node가 STT user 발화 + LLM assistant 응답을 publish.
        # state_cache 도메인(robot pose/joints/safety)과 분리 — 직접 sub.
        self.create_subscription(
            ConversationMessage,
            self._conversation_topic,
            self._on_conversation,
            10,
            callback_group=self._cbg,
        )

        # ── evt/status publish timer (§13: 50–100ms 권장) ────────────
        if self._status_rate > 0.0:
            self.create_timer(
                1.0 / self._status_rate,
                self._publish_status,
                callback_group=self._cbg,
            )

        # ── system/heartbeat (1Hz, M4) ───────────────────────────────
        self._start_time = time.monotonic()
        self.create_timer(
            1.0, self._publish_heartbeat, callback_group=self._cbg,
        )

        # ── MQTT link ─────────────────────────────────────────────────
        client_id = f"omnikit-bridge-{self._robot_id}"
        self._mqtt = MqttLink(
            host=self._broker_host,
            port=self._broker_port,
            client_id=client_id,
            keepalive=self._mqtt_keepalive,
            username=self._mqtt_username,
            password=self._mqtt_password,
            transport=self._mqtt_transport,
            ws_path=self._mqtt_ws_path,
        )

        # evt 퍼블리셔 — MqttLink wrapping. envelope 감싸기 + retain 정책 격리.
        self._events = EventPublisher(
            self._mqtt, self._topic_root, self._heartbeat_topic, self._robot_id,
        )

        # 도메인 handler — ROS clients 보유 + cmd 처리. motion_change 콜백은 handler가 자체 등록.
        self._handlers: list[BaseHandler] = [
            RobotHandler(
                self, self._events, self._state,
                estop_path=self._emergency_stop_service,
                freedrive_path=self._set_freedrive_service,
                recover_path=self._recover_service,
                move_action_path=self._move_to_pose_action_path,
                freedrive_timeout_default=self._freedrive_default_timeout,
                cbg=self._cbg,
            ),
            GripperHandler(
                self, self._events, self._state,
                set_gripper_path=self._set_gripper_service,
                cbg=self._cbg,
            ),
            JobHandler(
                self, self._events, self._state,
                save_program_path=self._save_program_service,
                run_program_path=self._run_program_service,
                cbg=self._cbg,
            ),
        ]
        self._dispatch: Dict[str, BaseHandler] = {
            cat: h for h in self._handlers for cat in h.categories
        }

        # safety_mode 전이 콜백 — evt/safety publish는 node 책임 (handler 도메인 외).
        self._state.on_safety_change.append(self._on_safety_change)

        # LWT — DISCONNECTED evt/event 자동 publish 등록 (비정상 종료용).
        lwt_payload = make_envelope(
            {"eventType": "DISCONNECTED", "reason": "bridge_lwt"},
            correlation_id="",
        )
        self._mqtt.set_lwt(
            f"{self._topic_root}/evt/event", lwt_payload, qos=1, retain=False,
        )

        self._mqtt.on_connect = self._on_mqtt_connect
        self._mqtt.on_disconnect = self._on_mqtt_disconnect
        self._mqtt.on_message = self._on_mqtt_message

        # network thread 시작. 실패해도 reconnect는 paho가 처리.
        self.get_logger().info(
            f"connecting mqtt://{self._broker_host}:{self._broker_port} "
            f"client_id={client_id} robot_id={self._robot_id}"
        )
        try:
            self._mqtt.start()
        except Exception as exc:  # pylint: disable=broad-except
            self.get_logger().error(f"mqtt connect failed: {exc}")

    # ── MQTT callbacks ────────────────────────────────────────────────

    def _on_mqtt_connect(self, _client, _userdata, _flags, rc, *_args):
        """on_connect 콜백 — paho v1/v2 양쪽 시그니처 호환 (*_args)."""
        if rc != 0:
            self.get_logger().error(f"mqtt connect rc={rc}")
            return
        self.get_logger().info(
            f"mqtt connected: {self._broker_host}:{self._broker_port}"
        )
        # cmd/+ subscribe (M2/M3에서 라우팅 채움).
        cmd_filter = f"{self._topic_root}/cmd/+"
        self._mqtt.subscribe(cmd_filter, qos=1)
        self.get_logger().info(f"subscribed: {cmd_filter}")
        # 즉시 RECONNECTED 이벤트 publish (web frontend가 online 인식).
        self._events.publish_event({"eventType": "RECONNECTED"})

    def _on_mqtt_disconnect(self, _client, _userdata, rc, *_args):
        # rc=0: 정상 disconnect, !=0: 비정상 (broker 죽음 등) → paho가 reconnect 시도.
        level = "info" if rc == 0 else "warn"
        getattr(self.get_logger(), level)(f"mqtt disconnected rc={rc}")

    def _on_mqtt_message(self, _client, _userdata, msg):
        """cmd/* 라우팅 — `validate_cmd`로 envelope 검증 + dedup 후 category 분기.

        envelope 검증/dedup 순수 로직은 envelope.validate_cmd로 추출 (단위 테스트용).
        여기는 dispatch + log + ROS handler 호출만 책임.
        """
        result = validate_cmd(msg.payload, msg.topic, self._msg_id_cache)

        if result.status == "parse_failed":
            self.get_logger().warn(
                f"mqtt rx {msg.topic}: envelope parse failed: {result.error}"
            )
            return
        if result.status == "missing_message_id":
            envelope_keys = list(result.envelope.keys()) if result.envelope else []
            self.get_logger().warn(
                f"mqtt rx {msg.topic}: messageId missing — rejected. "
                f"envelope_keys={envelope_keys}"
            )
            return
        if result.status == "duplicate":
            self.get_logger().info(
                f"mqtt rx {msg.topic}: {result.error} — dropped (idempotent dedup)"
            )
            return

        # status == "accepted"
        if result.envelope is not None and not result.envelope.get("timestamp"):
            self.get_logger().debug(
                f"mqtt rx {msg.topic}: timestamp missing in envelope (non-blocking)"
            )

        payload = result.payload or {}
        self.get_logger().info(
            f"mqtt rx {msg.topic} cat={result.category} "
            f"correlationId={result.correlation_id!r} payload_keys={list(payload.keys())}"
        )
        handler = self._dispatch.get(result.category)
        if handler is not None:
            handler.handle(result.category, payload, result.correlation_id)
        else:
            self.get_logger().warn(f"unknown cmd category: {result.category}")

    # ── timer callbacks ───────────────────────────────────────────────

    def _publish_heartbeat(self) -> None:
        self._events.publish_heartbeat(time.monotonic() - self._start_time)

    # ── state 전이 콜백 (StateCache에 등록) ──────────────────────────

    def _on_conversation(self, msg: ConversationMessage) -> None:
        """llm_agent의 /llm/conversation → omnikit/{robot_id}/evt/conversation
        forward. role/content/turn_id/status 그대로 publish (timestamp는
        envelope이 자체 ISO 시각 박음 — msg.timestamp는 ROS time stamp라 별도
        변환 없이 node time 기준 사용). status 빈 값은 "final"로 폴백."""
        self._events.publish_conversation(
            role=str(msg.role),
            content=str(msg.content),
            turn_id=int(msg.turn_id),
            status=str(msg.status) or "final",
        )

    def _on_safety_change(self, prev_id: int, new_id: int) -> None:
        prev_name = (
            _SAFETY_MODE_NAMES.get(prev_id, "UNKNOWN") if prev_id else "UNINITIALIZED"
        )
        new_name = _SAFETY_MODE_NAMES.get(new_id, "UNKNOWN")
        self.get_logger().info(
            f"safety_mode: {prev_name}({prev_id}) → {new_name}({new_id})"
        )
        # evt/safety — §13 schema는 limit-violation 형식이지만 robot 측 SafetyMode 전이는
        # 별도 매핑. web팀 합의 후 schema 보강 (C5/추후).
        self._events.publish_safety(new_name, new_id, prev_name)

    # ── evt/status publish (§13.3) ────────────────────────────────────

    def _publish_status(self) -> None:
        """50–100ms 주기 status 합성 → omnikit/{robot_id}/evt/status publish.

        §13 evt/status payload 필드:
          robotStatus, gripperStatus, gripperAngle, currentPos{X,Y,Z},
          currentRot{X,Y,Z}, currentJointAngles{j1..j6}, freeDriveActive.
        gripper 필드는 v2 wire(C1) 후 추가. safety는 evt/safety로 별도(M3).
        """
        # robotStatus는 motion_state로 대신 매핑하지 않고, bridge가 broker에 붙어있고
        # ext_control 측 데이터를 받고 있으면 CONNECTED로 본다. 미수신 상태에선
        # 'INITIALIZING' 등으로 분기 가능 (web팀과 합의 시 보강).
        motion_state = self._state.motion_state
        payload: dict = {
            "robotStatus": "CONNECTED" if self._state.has_robot_data else "INITIALIZING",
            "freeDriveActive": (motion_state == "freedrive"),
            "motionState": motion_state,  # §13 외 디버그용 보조 필드.
        }
        pose = self._state.latest_pose_mm_deg
        if pose is not None:
            x, y, z, rx, ry, rz = pose
            payload.update({
                "currentPosX": round(x, 3),
                "currentPosY": round(y, 3),
                "currentPosZ": round(z, 3),
                "currentRotX": round(rx, 3),
                "currentRotY": round(ry, 3),
                "currentRotZ": round(rz, 3),
            })
        joints_deg = self._state.latest_joints_deg
        if joints_deg:
            payload["currentJointAngles"] = joints_deg
        # retain=True — 새 web subscriber가 즉시 latest 상태 1개를 받도록.
        self._events.publish_status(payload)

    # ── Lifecycle ─────────────────────────────────────────────────────

    def shutdown(self) -> None:
        try:
            # 정상 종료 시에도 web에 OFFLINE 알림 (LWT는 비정상 종료용).
            self._events.publish_event(
                {"eventType": "DISCONNECTED", "reason": "bridge_shutdown"},
            )
            self._mqtt.stop()
        except Exception:  # pylint: disable=broad-except
            pass


def main() -> None:
    rclpy.init()
    node = WebBridgeNode()
    # 4 threads — ROS sub callback + service client wait + action client + 여유.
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
