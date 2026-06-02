"""MqttLink — paho-mqtt client 얇은 래퍼.

책임: connect/disconnect/LWT/subscribe/publish + paho v1 callback 시그니처 고정.
콜백 라우팅(on_connect/disconnect/message)은 caller가 setter로 등록.

paho-mqtt 2.x 주의: `callback_api_version=VERSION1` 명시 안 하면 disconnect rc 위치가
다른 인자로 들어가 진짜 사유가 무시됨. 본 클래스에서 항상 VERSION1로 고정.
"""
from __future__ import annotations

from typing import Callable, Optional

import paho.mqtt.client as mqtt


class MqttLink:
    """paho client + LWT + connect lifecycle. 콜백은 caller 등록."""

    def __init__(
        self,
        host: str,
        port: int,
        client_id: str,
        keepalive: int = 30,
        username: str = "",
        password: str = "",
        clean_session: bool = True,
        transport: str = "tcp",
        ws_path: str = "/mqtt",
    ):
        """paho client 생성.

        transport: "tcp" (default, 검증 환경 로컬 mosquitto) 또는 "websockets"
                   (운영 broker — Nginx WSS 종단 뒤 mosquitto).
        ws_path:   transport=="websockets"일 때 WebSocket endpoint path
                   (Nginx location 매핑). transport="tcp"일 땐 무시.

        transport=="websockets"이면 tls_set()로 TLS 활성화 (시스템 trust store).
        Nginx가 443에서 TLS 종단 + /mqtt를 mosquitto로 forward하는 패턴 가정.
        """
        self._host = host
        self._port = port
        self._keepalive = keepalive
        self._client = mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION1,
            client_id=client_id,
            clean_session=clean_session,
            transport=transport,
        )
        if transport == "websockets":
            self._client.ws_set_options(path=ws_path)
            self._client.tls_set()
        if username:
            self._client.username_pw_set(username, password)

    # ── LWT ───────────────────────────────────────────────────────────

    def set_lwt(self, topic: str, payload: bytes, qos: int = 1, retain: bool = False) -> None:
        """Last Will & Testament. start() 이전에만 호출 가능."""
        self._client.will_set(topic, payload, qos=qos, retain=retain)

    # ── callbacks (paho에서 직접 호출되도록 raw 시그니처 노출) ────────

    @property
    def on_connect(self) -> Optional[Callable]:
        return self._client.on_connect

    @on_connect.setter
    def on_connect(self, cb: Callable) -> None:
        self._client.on_connect = cb

    @property
    def on_disconnect(self) -> Optional[Callable]:
        return self._client.on_disconnect

    @on_disconnect.setter
    def on_disconnect(self, cb: Callable) -> None:
        self._client.on_disconnect = cb

    @property
    def on_message(self) -> Optional[Callable]:
        return self._client.on_message

    @on_message.setter
    def on_message(self, cb: Callable) -> None:
        self._client.on_message = cb

    # ── lifecycle ─────────────────────────────────────────────────────

    def start(self) -> None:
        """connect_async + loop_start. 실패해도 paho가 reconnect 시도."""
        self._client.connect_async(self._host, self._port, keepalive=self._keepalive)
        self._client.loop_start()

    def stop(self) -> None:
        """loop_stop + disconnect. graceful publish는 stop 호출 전에 caller가 수행."""
        self._client.loop_stop()
        self._client.disconnect()

    # ── pub/sub ───────────────────────────────────────────────────────

    def subscribe(self, topic_filter: str, qos: int = 1):
        return self._client.subscribe(topic_filter, qos=qos)

    def publish(self, topic: str, payload: bytes, qos: int = 0, retain: bool = False):
        return self._client.publish(topic, payload, qos=qos, retain=retain)
