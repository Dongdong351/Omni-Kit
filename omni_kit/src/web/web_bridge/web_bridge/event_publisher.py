"""EventPublisher — evt/* publish + envelope 생성 + retain 정책 격리.

WebBridgeNode는 payload만 만들어 넘기고, 토픽 경로/retain/qos는 EventPublisher가 결정.
mqtt_client는 paho.mqtt.client.Client 또는 MqttLink (R4 후) — `.publish(topic, payload, qos, retain)`
시그니처만 따르면 됨.
"""
from __future__ import annotations

from typing import Optional, Protocol

from .envelope import make_envelope


class _MqttPublisher(Protocol):
    def publish(self, topic: str, payload: bytes, qos: int = 0, retain: bool = False): ...


class EventPublisher:
    """evt/* + system/heartbeat publish 책임. envelope 감싸기 + retain 정책."""

    def __init__(self, mqtt_client: _MqttPublisher, topic_root: str, heartbeat_topic: str, robot_id: str):
        self._mqtt = mqtt_client
        self._topic_root = topic_root
        self._heartbeat_topic = heartbeat_topic
        self._robot_id = robot_id

    def publish_status(self, payload: dict) -> None:
        """omnikit/{robot_id}/evt/status — retain=True, qos=0.

        retain=True 이유: 새 web subscriber가 즉시 latest 상태 1개 받도록.
        """
        self._mqtt.publish(
            f"{self._topic_root}/evt/status",
            make_envelope(payload),
            qos=0, retain=True,
        )

    def publish_event(self, payload: dict, correlation_id: str = "") -> None:
        """omnikit/{robot_id}/evt/event — retain=False, qos=1. cmd 회신 / one-shot event."""
        self._mqtt.publish(
            f"{self._topic_root}/evt/event",
            make_envelope(payload, correlation_id=correlation_id),
            qos=1, retain=False,
        )

    def publish_freedrive(
        self,
        active: bool,
        reason: str,
        correlation_id: str = "",
        remaining: Optional[float] = None,
    ) -> None:
        """omnikit/{robot_id}/evt/freedrive — retain=True, qos=1."""
        payload: dict = {"active": bool(active), "reason": reason}
        if remaining is not None:
            payload["remainingSeconds"] = float(remaining)
        self._mqtt.publish(
            f"{self._topic_root}/evt/freedrive",
            make_envelope(payload, correlation_id=correlation_id),
            qos=1, retain=True,
        )

    def publish_safety(self, mode_name: str, mode_id: int, prev_name: str) -> None:
        """omnikit/{robot_id}/evt/safety — retain=True, qos=1. SafetyMode 전이 알림."""
        self._mqtt.publish(
            f"{self._topic_root}/evt/safety",
            make_envelope({
                "safetyMode": mode_name,
                "modeId": mode_id,
                "previousMode": prev_name,
            }),
            qos=1, retain=True,
        )

    def publish_conversation(
        self, role: str, content: str, turn_id: int, status: str = "final",
    ) -> None:
        """omnikit/{robot_id}/evt/conversation — retain=False, qos=1.

        LLM 대화 + 연산 진행 상태를 streaming forward.
        status: "thinking"(LLM 연산중) / "final"(확정 메시지) / "idle"(턴 종료).
        retain=False — 새 subscriber는 진행 중인 대화부터만 봄(과거 대화는
        backend가 자체 history 갖고 frontend에 제공).
        turn_id는 세션 식별자 — adapter 프로세스 1회 실행 동안 고정.
        """
        self._mqtt.publish(
            f"{self._topic_root}/evt/conversation",
            make_envelope({
                "role": role,
                "content": content,
                "turnId": int(turn_id),
                "status": status,
            }),
            qos=1, retain=False,
        )

    def publish_heartbeat(self, uptime_sec: float) -> None:
        """omnikit/system/heartbeat (1Hz, QoS 0). bridge 살아있음 + uptime 보고."""
        self._mqtt.publish(
            self._heartbeat_topic,
            make_envelope({
                "robotId": self._robot_id,
                "uptimeSec": round(uptime_sec, 1),
            }),
            qos=0, retain=False,
        )
