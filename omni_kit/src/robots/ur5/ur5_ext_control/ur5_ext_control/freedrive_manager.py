"""FreedriveManager — ur_controllers/FreedriveModeController toggle wrap.

ur_robot_driver의 freedrive 활성화는 두 단계가 필요하다:

  1. controller_manager로 motion controller(scaled_joint_trajectory_controller)를
     deactivate, freedrive_mode_controller를 activate.
  2. /freedrive_mode_controller/enable_freedrive_mode (std_msgs/Bool) 토픽에
     ≥2Hz 주기로 Bool(true)를 publish (controller의 inactive_timeout이 1초).

종료는 reverse 순서:

  1. enable publish 중지 + Bool(false) 1회 명시 publish.
  2. switch_controller로 freedrive deactivate, motion activate.
  3. motion controller가 active 상태로 복귀할 때까지 polling.

emergency stop 경로(`force_exit_no_block`)는 (a)단계만 수행, switch_controller는
호출하지 않는다. estop 응답 latency 악화 방지 + recover 흐름이 어차피 dashboard
play 후 controller_stopper가 motion을 다시 활성화하기 때문.

스레드 모델:
  - enable publish는 rclpy.WallTimer (Reentrant cbg). 노드 종료/destroy 시 자동 cleanup.
  - enter/exit은 service handler 컨텍스트(_cancel_cbg)에서 동기 호출. 내부적으로
    `_call_service_polled` 패턴으로 nested-spin 회피.
"""

from __future__ import annotations

import time
from typing import Callable, Optional, Tuple

from controller_manager_msgs.srv import SwitchController
from rclpy.callback_groups import ReentrantCallbackGroup
from rclpy.node import Node
from rclpy.publisher import Publisher
from rclpy.qos import (
    HistoryPolicy,
    QoSDurabilityPolicy,
    QoSProfile,
    QoSReliabilityPolicy,
)
from rclpy.timer import Timer
from std_msgs.msg import Bool


class FreedriveManager:
    """Freedrive enter/exit + 주기 publish 관리.

    인자:
      node: 부모 노드 (publisher/timer 생성용 + logger).
      switch_client: controller_manager/switch_controller 서비스 클라이언트.
      enable_topic: freedrive enable 토픽 (예: /freedrive_mode_controller/enable_freedrive_mode).
      freedrive_controller_name: 활성화할 controller 이름.
      motion_controller_name: 비활성화할 motion controller 이름 (예: scaled_joint_trajectory_controller).
      publish_rate_hz: enable=true 주기 publish 주기 (기본 5).
      switch_settle_sec: switch_controller 호출 후 settle 시간.
      motion_active_timeout_sec: exit 후 motion controller active 복귀 polling 최대 시간.
      controller_state_fetch: () -> Optional[str] — motion controller 현재 상태 ('active'/'inactive'/None).
      service_call: (client, request, timeout_sec) -> (ok, response) — node._call_service_polled 위임.
    """

    def __init__(
        self,
        node: Node,
        switch_client,
        enable_topic: str,
        freedrive_controller_name: str,
        motion_controller_name: str,
        publish_rate_hz: float,
        switch_settle_sec: float,
        motion_active_timeout_sec: float,
        controller_state_fetch: Callable[[], Optional[str]],
        service_call: Callable[..., Tuple[bool, object]],
    ) -> None:
        self._node = node
        self._switch_cli = switch_client
        self._enable_topic = enable_topic
        self._freedrive_ctrl = freedrive_controller_name
        self._motion_ctrl = motion_controller_name
        self._publish_rate = float(publish_rate_hz)
        self._settle = float(switch_settle_sec)
        self._motion_active_timeout = float(motion_active_timeout_sec)
        self._fetch_motion_state = controller_state_fetch
        self._service_call = service_call

        # enable publisher QoS는 controller subscription과 일치해야 함 — RELIABLE + VOLATILE.
        # ur_controllers/freedrive_mode_controller.cpp는 create_subscription에 정수 queue size만
        # 넘기는데, 이 경우 ROS2 default는 RELIABLE + VOLATILE (BEST_EFFORT 아님).
        # publisher가 BEST_EFFORT면 RELIABILITY incompatible로 메시지 전송 차단됨.
        self._enable_qos = QoSProfile(
            depth=10,
            reliability=QoSReliabilityPolicy.RELIABLE,
            durability=QoSDurabilityPolicy.VOLATILE,
            history=HistoryPolicy.KEEP_LAST,
        )
        self._enable_pub: Optional[Publisher] = None
        self._timer: Optional[Timer] = None
        self._timer_cbg = ReentrantCallbackGroup()
        self._active = False

    def is_active(self) -> bool:
        return self._active

    def enter(self) -> Tuple[bool, str]:
        if self._active:
            return True, "already_active"
        ok_sw, msg_sw = self._switch_controllers(
            activate=[self._freedrive_ctrl],
            deactivate=[self._motion_ctrl],
        )
        if not ok_sw:
            return False, f"switch_to_freedrive_failed: {msg_sw}"
        time.sleep(self._settle)

        self._enable_pub = self._node.create_publisher(
            Bool, self._enable_topic, self._enable_qos,
        )
        period = 1.0 / max(self._publish_rate, 0.1)
        self._timer = self._node.create_timer(
            period, self._publish_enable, callback_group=self._timer_cbg,
        )
        self._active = True
        self._node.get_logger().info(
            f"freedrive ENTER: switch ok ({msg_sw}), publishing {self._enable_topic} @ {self._publish_rate} Hz"
        )
        return True, f"OK switch={msg_sw} rate={self._publish_rate}Hz"

    def exit(self) -> Tuple[bool, str]:
        if not self._active:
            return True, "already_inactive"
        self._stop_publish_enable()
        self._publish_disable_once()

        time.sleep(self._settle)
        ok_sw, msg_sw = self._switch_controllers(
            activate=[self._motion_ctrl],
            deactivate=[self._freedrive_ctrl],
        )
        self._active = False

        ok_active, msg_active = self._wait_motion_active()
        if not ok_sw:
            return False, f"switch_to_motion_failed: {msg_sw} (motion_state={msg_active})"
        if not ok_active:
            return False, f"motion_controller_not_active: {msg_active}"
        self._node.get_logger().info(
            f"freedrive EXIT: switch ok ({msg_sw}), motion {msg_active}"
        )
        return True, f"OK switch={msg_sw} motion={msg_active}"

    def force_exit_no_block(self) -> None:
        """estop 경로 — switch_controller 호출 안 함. timer cancel + Bool(false) 한 번만."""
        if not self._active:
            return
        self._stop_publish_enable()
        self._publish_disable_once()
        self._active = False
        self._node.get_logger().warn(
            "freedrive force_exit (estop path): publish stopped + Bool(false). "
            "controller switch는 recover 흐름에 위임."
        )

    # ── internals ─────────────────────────────────────────────────────

    def _publish_enable(self) -> None:
        if self._enable_pub is None:
            return
        self._enable_pub.publish(Bool(data=True))

    def _publish_disable_once(self) -> None:
        if self._enable_pub is None:
            return
        try:
            self._enable_pub.publish(Bool(data=False))
        except Exception as exc:  # noqa: BLE001
            self._node.get_logger().warn(f"freedrive disable publish 실패: {exc}")

    def _stop_publish_enable(self) -> None:
        if self._timer is not None:
            try:
                self._timer.cancel()
            finally:
                try:
                    self._node.destroy_timer(self._timer)
                except Exception:  # noqa: BLE001
                    pass
                self._timer = None
        # enable publisher 자체는 유지 (Bool(false) 1회 publish 후 destroy).
        # destroy 타이밍은 _publish_disable_once 다음에 수행.
        if self._enable_pub is not None:
            try:
                # destroy_publisher는 일부 버전에서 hang 가능성 있어 best-effort.
                self._node.destroy_publisher(self._enable_pub)
            except Exception:  # noqa: BLE001
                pass
            self._enable_pub = None

    def _switch_controllers(self, activate, deactivate) -> Tuple[bool, str]:
        if not self._switch_cli.service_is_ready():
            return False, "switch_controller_unavailable"
        req = SwitchController.Request()
        req.activate_controllers = list(activate)
        req.deactivate_controllers = list(deactivate)
        req.strictness = SwitchController.Request.BEST_EFFORT
        req.activate_asap = True
        ok, resp = self._service_call(self._switch_cli, req, 2.0)
        if not ok or resp is None:
            return False, "switch_controller_timeout"
        return bool(resp.ok), f"ok={resp.ok}"

    def _wait_motion_active(self) -> Tuple[bool, str]:
        deadline = time.monotonic() + self._motion_active_timeout
        last = "unknown"
        while time.monotonic() < deadline:
            state = self._fetch_motion_state()
            last = state if state is not None else "unknown"
            if state == "active":
                return True, "active"
            time.sleep(0.1)
        return False, last
