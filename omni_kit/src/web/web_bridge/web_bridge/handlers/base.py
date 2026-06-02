"""BaseHandler — 도메인별 cmd handler 공통 ABC."""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import List

from rclpy.node import Node

from ..event_publisher import EventPublisher
from ..state_cache import StateCache


class BaseHandler(ABC):
    """도메인별 cmd handler 공통 ABC.

    하위 클래스는 `categories`로 처리 가능한 cmd category 목록을 노출하고,
    `handle()`로 envelope에서 추출된 payload + correlation_id를 받아 처리한다.
    evt publish는 항상 EventPublisher 경유. ROS state 읽기는 StateCache 경유.
    """

    def __init__(self, node: Node, events: EventPublisher, state: StateCache):
        self._node = node
        self._events = events
        self._state = state

    @property
    @abstractmethod
    def categories(self) -> List[str]:
        """이 handler가 처리하는 cmd category 목록 (예: ['stop', 'move', 'freedrive'])."""

    @abstractmethod
    def handle(self, category: str, payload: dict, correlation_id: str) -> None:
        """category별 분기 + evt 회신. payload는 envelope.payload (None이면 빈 dict)."""
