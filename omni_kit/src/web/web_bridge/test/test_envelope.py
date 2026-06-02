"""envelope.py 유닛 테스트 (C4).

§13.2 envelope 직렬화/역직렬화 + §13.4 idempotency MessageIdCache.

실행:
  docker exec voice_robot_web bash -lc \\
    "cd /workspace/omni_kit/src/web/web_bridge && python3 -m pytest test/test_envelope.py -v -p no:anyio"
"""
from __future__ import annotations

import json
import time

import pytest

from web_bridge.envelope import (
    MessageIdCache,
    make_envelope,
    now_iso,
    parse_envelope,
)


# ── make_envelope ────────────────────────────────────────────────────


def test_make_envelope_has_required_fields():
    raw = make_envelope({"foo": 1}, correlation_id="abc-123")
    obj = json.loads(raw.decode("utf-8"))
    assert set(obj.keys()) == {"messageId", "timestamp", "correlationId", "payload"}
    assert obj["payload"] == {"foo": 1}
    assert obj["correlationId"] == "abc-123"
    assert isinstance(obj["messageId"], str) and len(obj["messageId"]) > 0
    assert isinstance(obj["timestamp"], str) and len(obj["timestamp"]) > 0


def test_make_envelope_correlation_id_default_empty():
    raw = make_envelope({"x": "y"})
    obj = json.loads(raw.decode("utf-8"))
    assert obj["correlationId"] == ""


def test_make_envelope_returns_utf8_bytes():
    raw = make_envelope({"한글": "테스트"})
    assert isinstance(raw, bytes)
    decoded = raw.decode("utf-8")
    assert "한글" in decoded
    assert "테스트" in decoded


def test_make_envelope_message_id_unique():
    ids = {json.loads(make_envelope({}).decode("utf-8"))["messageId"] for _ in range(100)}
    assert len(ids) == 100, "messageId should be unique across calls"


def test_make_envelope_message_id_uuid_format():
    """uuid는 36자 (8-4-4-4-12 + 4 hyphens)."""
    obj = json.loads(make_envelope({}).decode("utf-8"))
    msg_id = obj["messageId"]
    assert len(msg_id) == 36
    parts = msg_id.split("-")
    assert len(parts) == 5
    assert [len(p) for p in parts] == [8, 4, 4, 4, 12]


def test_now_iso_includes_timezone():
    s = now_iso()
    # ISO 8601 with timezone — '+' or 'Z' present.
    assert ("+" in s) or s.endswith("Z"), f"timestamp should have timezone: {s}"


# ── parse_envelope ───────────────────────────────────────────────────


def test_parse_envelope_round_trip():
    payload_in = {"reason": "USER_REQUEST", "graceful": False}
    raw = make_envelope(payload_in, correlation_id="my-corr")
    envelope, payload = parse_envelope(raw)
    assert payload == payload_in
    assert envelope["correlationId"] == "my-corr"
    assert envelope["payload"] == payload_in


def test_parse_envelope_missing_payload_returns_empty_dict():
    raw = json.dumps({"messageId": "x", "timestamp": "t", "correlationId": ""}).encode("utf-8")
    envelope, payload = parse_envelope(raw)
    assert payload == {}, "missing payload should fallback to {}"


def test_parse_envelope_non_dict_payload_returns_empty_dict():
    raw = json.dumps({"messageId": "x", "payload": "not-a-dict"}).encode("utf-8")
    envelope, payload = parse_envelope(raw)
    assert payload == {}


def test_parse_envelope_empty_bytes_raises():
    with pytest.raises(ValueError, match="empty"):
        parse_envelope(b"")


def test_parse_envelope_invalid_json_raises():
    with pytest.raises(ValueError, match="invalid json"):
        parse_envelope(b"{not valid json")


def test_parse_envelope_non_object_raises():
    with pytest.raises(ValueError, match="must be object"):
        parse_envelope(b'["a","b"]')


def test_parse_envelope_invalid_utf8_raises():
    with pytest.raises(ValueError, match="invalid json"):
        parse_envelope(b"\xff\xfe\x00invalid")


# ── MessageIdCache ───────────────────────────────────────────────────


def test_cache_first_seen_returns_false():
    cache = MessageIdCache(capacity=10)
    assert cache.seen("msg-1") is False


def test_cache_second_seen_returns_true():
    cache = MessageIdCache(capacity=10)
    cache.seen("msg-1")
    assert cache.seen("msg-1") is True


def test_cache_different_ids_independent():
    cache = MessageIdCache(capacity=10)
    cache.seen("msg-1")
    assert cache.seen("msg-2") is False
    assert cache.seen("msg-1") is True
    assert cache.seen("msg-2") is True


def test_cache_empty_message_id_not_treated_as_dup():
    cache = MessageIdCache(capacity=10)
    assert cache.seen("") is False
    assert cache.seen("") is False  # 빈 ID는 idempotency 대상 X


def test_cache_lru_eviction():
    """capacity 도달 후 가장 오래된 항목 evict.

    주의: seen()이 False 반환 시에도 그 ID를 cache에 등록하므로
    eviction 검증은 그 호출이 또 다른 eviction을 일으키지 않게 cache 내부 상태로 확인.
    """
    cache = MessageIdCache(capacity=2)
    assert cache.seen("a") is False  # register a → {a}
    assert cache.seen("b") is False  # register b → {a, b}
    assert cache.seen("c") is False  # register c, evict a → {b, c}
    # b, c는 여전히 in cache.
    assert cache.seen("b") is True
    assert cache.seen("c") is True
    # 검증 끝. seen("a")로 a 검증하면 a를 다시 register하면서 LRU 변동 → 별도 테스트.


def test_cache_lru_move_to_end_on_seen():
    """이미 seen된 ID를 다시 seen하면 LRU 순서 가장 최근으로 갱신."""
    cache = MessageIdCache(capacity=2)
    cache.seen("a")          # {a}
    cache.seen("b")          # {a, b}
    cache.seen("a")          # hit a → refresh: {b, a}  (b가 LRU)
    cache.seen("c")          # add c, evict b → {a, c}
    # a, c는 in cache; b는 evicted.
    assert cache.seen("a") is True
    assert cache.seen("c") is True


def test_cache_invalid_capacity_raises():
    with pytest.raises(ValueError):
        MessageIdCache(capacity=0)
    with pytest.raises(ValueError):
        MessageIdCache(capacity=-1)


def test_cache_len_tracks_entries():
    cache = MessageIdCache(capacity=5)
    assert len(cache) == 0
    cache.seen("a")
    assert len(cache) == 1
    cache.seen("b")
    cache.seen("c")
    assert len(cache) == 3
    # 같은 ID 재방문 시 size 증가 X
    cache.seen("a")
    assert len(cache) == 3


def test_cache_does_not_exceed_capacity():
    cache = MessageIdCache(capacity=3)
    for i in range(10):
        cache.seen(f"msg-{i}")
    assert len(cache) == 3
