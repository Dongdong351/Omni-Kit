"""§13 MQTT envelope serialization helpers.

§13.2 envelope:
  {messageId, timestamp, correlationId, payload}

규약:
- messageId: bridge가 evt 발행 시 uuid7로 발급. cmd 수신 시 web backend가 발급한 값을 그대로 받음.
- timestamp: ISO 8601 with timezone (시스템 timezone, 일반적으로 KST).
- correlationId: cmd 받을 때 web backend의 executionId/idempotencyKey. evt 회신 시 같은 값을 echo.
- payload: 토픽별 본문 (dict).

uuid7 발급:
- python-uuid_extensions 패키지가 설치되어 있으면 그걸 사용.
- 없으면 RFC 9562 v7 spec을 직접 구현 (timestamp ms || rand_a || rand_b).
"""
from __future__ import annotations

import json
import os
import time
import uuid
from collections import OrderedDict
from datetime import datetime, timezone
from typing import Any, NamedTuple, Optional, Tuple

try:
    from uuid_extensions import uuid7  # type: ignore

    def _uuid7_str() -> str:
        return str(uuid7())
except Exception:
    def _uuid7_str() -> str:
        # RFC 9562 v7
        ms = int(time.time() * 1000)
        rand_a = int.from_bytes(os.urandom(2), "big") & 0x0FFF
        rand_b = int.from_bytes(os.urandom(8), "big") & ((1 << 62) - 1)
        rand_b |= 0b10 << 62  # variant
        u = (
            ((ms & 0xFFFFFFFFFFFF) << 80)
            | (0x7 << 76)
            | (rand_a << 64)
            | rand_b
        )
        return str(uuid.UUID(int=u))


def now_iso() -> str:
    """ISO 8601 with timezone (시스템 timezone)."""
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="milliseconds")


def make_envelope(payload: dict, correlation_id: Optional[str] = None) -> bytes:
    """payload + correlation_id → §13 envelope JSON bytes (UTF-8)."""
    msg = {
        "messageId": _uuid7_str(),
        "timestamp": now_iso(),
        "correlationId": correlation_id or "",
        "payload": payload,
    }
    return json.dumps(msg, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def parse_envelope(data: bytes) -> Tuple[dict, dict]:
    """raw bytes → (envelope_dict, payload_dict).

    envelope에 messageId/timestamp/correlationId 누락 시에도 dict는 반환하지만
    호출자가 직접 누락 검증 가능. payload 누락 시 {} 로 강제 (cmd/recover 같은 빈 payload 허용).
    """
    if not data:
        raise ValueError("empty payload")
    try:
        obj = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"invalid json: {exc}") from None
    if not isinstance(obj, dict):
        raise ValueError("envelope must be object")
    payload = obj.get("payload")
    if not isinstance(payload, dict):
        payload = {}
    return obj, payload


class MessageIdCache:
    """§13.4 idempotency: 동일 messageId의 cmd를 두 번째부터 dropped.

    LRU. capacity 도달 시 가장 오래된 항목 evict.
    """

    def __init__(self, capacity: int = 1024) -> None:
        if capacity < 1:
            raise ValueError("capacity must be >= 1")
        self._cap = int(capacity)
        self._od: "OrderedDict[str, None]" = OrderedDict()

    def seen(self, message_id: str) -> bool:
        """이미 봤으면 True (호출자가 dropped 처리), 아니면 False (등록 후 처리)."""
        if not message_id:
            # messageId 누락된 envelope은 idempotency 대상 X — 호출자가 따로 거부.
            return False
        if message_id in self._od:
            self._od.move_to_end(message_id)
            return True
        self._od[message_id] = None
        if len(self._od) > self._cap:
            self._od.popitem(last=False)
        return False

    def __len__(self) -> int:
        return len(self._od)


# ── cmd 검증 + dispatch helper (routing 단위 테스트용 순수 함수) ────────


class CmdValidation(NamedTuple):
    """cmd MQTT 메시지 검증 결과.

    status:
      - "accepted"             — envelope/dedup 통과. dispatch 가능.
      - "parse_failed"         — JSON 파싱 실패. error 필드에 사유.
      - "missing_message_id"   — envelope에 messageId 없음.
      - "duplicate"            — 동일 messageId 이미 처리됨 (idempotency dropped).

    accepted 외 status는 호출자가 log + 응답 안 함.
    """

    status: str
    error: str
    envelope: Optional[dict]
    payload: Optional[dict]
    correlation_id: str
    category: str


def validate_cmd(data: bytes, topic: str, cache: MessageIdCache) -> CmdValidation:
    """cmd 메시지 envelope 검증 + idempotency dedup + topic→category 분해.

    Args:
        data: MQTT 메시지 raw payload (bytes, UTF-8 JSON).
        topic: 전체 토픽 (예: ``omnikit/2019350996/cmd/stop``).
        cache: idempotency LRU. 부수 효과 — accepted 시 messageId 등록.

    Returns:
        CmdValidation. accepted 시 envelope/payload/correlation_id/category 채워짐.
        category는 토픽 마지막 segment (``stop``/``move``/``freedrive``/``gripper``/``io``).
        unknown category는 호출자가 분기 (예: 알 수 없는 cmd → warn).
    """
    try:
        envelope, payload = parse_envelope(data)
    except ValueError as exc:
        return CmdValidation(
            status="parse_failed",
            error=str(exc),
            envelope=None,
            payload=None,
            correlation_id="",
            category="",
        )

    message_id = str(envelope.get("messageId") or "")
    correlation_id = str(envelope.get("correlationId") or "")
    category = topic.rsplit("/", 1)[-1] if "/" in topic else topic

    if not message_id:
        return CmdValidation(
            status="missing_message_id",
            error="messageId missing",
            envelope=envelope,
            payload=None,
            correlation_id=correlation_id,
            category=category,
        )

    if cache.seen(message_id):
        return CmdValidation(
            status="duplicate",
            error=f"messageId {message_id!r} already seen",
            envelope=envelope,
            payload=None,
            correlation_id=correlation_id,
            category=category,
        )

    return CmdValidation(
        status="accepted",
        error="",
        envelope=envelope,
        payload=payload,
        correlation_id=correlation_id,
        category=category,
    )
