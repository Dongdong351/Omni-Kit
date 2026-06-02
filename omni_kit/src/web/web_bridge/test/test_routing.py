"""envelope.validate_cmd 라우팅 단위 테스트 (C4).

`_on_mqtt_message`에서 분리된 순수 함수 검증.
ROS/paho 의존성 없음 — 순수 logic만.

실행:
  docker exec voice_robot bash -lc \\
    "cd /workspace/omni_kit/src/web/web_bridge && python3 -m pytest test/test_routing.py -v -p no:anyio"
"""
from __future__ import annotations

import json

import pytest

from web_bridge.envelope import (
    CmdValidation,
    MessageIdCache,
    make_envelope,
    validate_cmd,
)


# ── accepted 케이스 ───────────────────────────────────────────────────


@pytest.mark.parametrize(
    "category",
    ["stop", "freedrive", "move", "gripper", "io"],
)
def test_validate_accepted_known_categories(category):
    """알려진 5개 cmd category 모두 accepted + category 정확히 추출."""
    cache = MessageIdCache(10)
    raw = make_envelope({"k": "v"}, correlation_id="my-corr-1")
    result = validate_cmd(raw, f"omnikit/2019350996/cmd/{category}", cache)
    assert result.status == "accepted"
    assert result.error == ""
    assert result.category == category
    assert result.payload == {"k": "v"}
    assert result.correlation_id == "my-corr-1"
    assert result.envelope is not None
    assert result.envelope.get("messageId")


def test_validate_accepted_empty_payload():
    """cmd/recover 같은 빈 payload도 accepted (parse_envelope이 {}로 fallback)."""
    cache = MessageIdCache(10)
    raw = make_envelope({}, correlation_id="empty-1")
    result = validate_cmd(raw, "omnikit/2019350996/cmd/stop", cache)
    assert result.status == "accepted"
    assert result.payload == {}


def test_validate_accepted_empty_correlation_id():
    """correlationId 없어도 accepted — 단순 default 빈 문자열."""
    cache = MessageIdCache(10)
    raw = make_envelope({"x": 1})  # correlation_id 기본값 ""
    result = validate_cmd(raw, "omnikit/2019350996/cmd/stop", cache)
    assert result.status == "accepted"
    assert result.correlation_id == ""


def test_validate_accepted_registers_message_id():
    """accepted 시 cache에 messageId 등록 — 다음 같은 ID는 duplicate."""
    cache = MessageIdCache(10)
    raw = make_envelope({"x": 1})
    assert len(cache) == 0
    validate_cmd(raw, "omnikit/2019350996/cmd/stop", cache)
    assert len(cache) == 1


# ── parse_failed 케이스 ───────────────────────────────────────────────


def test_validate_parse_failed_empty_bytes():
    result = validate_cmd(b"", "omnikit/2019350996/cmd/stop", MessageIdCache(10))
    assert result.status == "parse_failed"
    assert "empty" in result.error
    assert result.payload is None
    assert result.envelope is None


def test_validate_parse_failed_invalid_json():
    result = validate_cmd(b"not-valid-json", "omnikit/2019350996/cmd/stop", MessageIdCache(10))
    assert result.status == "parse_failed"
    assert "invalid json" in result.error.lower()


def test_validate_parse_failed_non_object():
    raw = json.dumps(["a", "b"]).encode("utf-8")
    result = validate_cmd(raw, "omnikit/2019350996/cmd/stop", MessageIdCache(10))
    assert result.status == "parse_failed"
    assert "object" in result.error.lower()


def test_validate_parse_failed_invalid_utf8():
    result = validate_cmd(b"\xff\xfe\x00abc", "omnikit/2019350996/cmd/stop", MessageIdCache(10))
    assert result.status == "parse_failed"


def test_validate_parse_failed_does_not_register_id():
    """parse_failed 시 cache는 건드리지 않음."""
    cache = MessageIdCache(10)
    validate_cmd(b"not-json", "omnikit/2019350996/cmd/stop", cache)
    assert len(cache) == 0


# ── missing_message_id 케이스 ─────────────────────────────────────────


def test_validate_missing_message_id():
    """envelope에 messageId 필드 자체 없음 → rejected."""
    raw = json.dumps({
        "timestamp": "2026-05-11T10:00:00+09:00",
        "correlationId": "c1",
        "payload": {"x": 1},
    }).encode("utf-8")
    cache = MessageIdCache(10)
    result = validate_cmd(raw, "omnikit/2019350996/cmd/stop", cache)
    assert result.status == "missing_message_id"
    assert result.correlation_id == "c1"  # correlationId는 envelope에서 추출됨
    assert result.category == "stop"
    assert result.payload is None
    assert result.envelope is not None  # envelope 자체는 parse됨


def test_validate_empty_message_id():
    """messageId가 빈 문자열도 missing 취급."""
    raw = json.dumps({
        "messageId": "",
        "correlationId": "c1",
        "payload": {},
    }).encode("utf-8")
    result = validate_cmd(raw, "omnikit/2019350996/cmd/stop", MessageIdCache(10))
    assert result.status == "missing_message_id"


def test_validate_missing_message_id_does_not_register():
    """missing 시 cache는 건드리지 않음 (등록할 ID도 없음)."""
    cache = MessageIdCache(10)
    raw = json.dumps({"correlationId": "c1", "payload": {}}).encode("utf-8")
    validate_cmd(raw, "omnikit/2019350996/cmd/stop", cache)
    assert len(cache) == 0


# ── duplicate 케이스 ──────────────────────────────────────────────────


def test_validate_duplicate_same_raw_twice():
    """같은 raw bytes (= 같은 messageId) 두 번 처리 → 두 번째 duplicate."""
    cache = MessageIdCache(10)
    raw = make_envelope({"reason": "USER_REQUEST"}, correlation_id="c1")
    first = validate_cmd(raw, "omnikit/2019350996/cmd/stop", cache)
    second = validate_cmd(raw, "omnikit/2019350996/cmd/stop", cache)
    assert first.status == "accepted"
    assert second.status == "duplicate"
    # 두 번째도 envelope/correlation_id/category는 복원돼야 호출자가 log 가능.
    assert second.correlation_id == "c1"
    assert second.category == "stop"
    assert second.envelope is not None


def test_validate_duplicate_different_correlation_id():
    """같은 messageId지만 correlationId는 첫 번째 envelope 기준 — duplicate.

    실제 시나리오: 같은 명령 재전송 시 messageId 같지만 다른 correlationId.
    우리는 messageId 기준 dedup. 두 번째는 무시.
    """
    cache = MessageIdCache(10)
    raw_1 = json.dumps({
        "messageId": "fixed-id",
        "correlationId": "c1",
        "payload": {},
    }).encode("utf-8")
    raw_2 = json.dumps({
        "messageId": "fixed-id",
        "correlationId": "c2-different",
        "payload": {"extra": "data"},
    }).encode("utf-8")
    assert validate_cmd(raw_1, "omnikit/2019350996/cmd/stop", cache).status == "accepted"
    second = validate_cmd(raw_2, "omnikit/2019350996/cmd/stop", cache)
    assert second.status == "duplicate"
    # 두 번째 envelope의 correlationId는 그대로 복원 (호출자가 알 수 있게).
    assert second.correlation_id == "c2-different"


def test_validate_duplicate_does_not_double_register():
    """duplicate 시 cache size 증가 안 함."""
    cache = MessageIdCache(10)
    raw = make_envelope({})
    validate_cmd(raw, "omnikit/2019350996/cmd/stop", cache)
    assert len(cache) == 1
    validate_cmd(raw, "omnikit/2019350996/cmd/stop", cache)
    assert len(cache) == 1  # 같은 ID 재방문 — size 동일


# ── topic → category 분해 ────────────────────────────────────────────


@pytest.mark.parametrize(
    "topic,expected_category",
    [
        ("omnikit/2019350996/cmd/stop", "stop"),
        ("omnikit/2019350996/cmd/move", "move"),
        ("omnikit/2019350996/cmd/freedrive", "freedrive"),
        ("omnikit/another_robot/cmd/gripper", "gripper"),
        # 우리 sub은 cmd/+이라 evt 토픽은 실제로 안 오지만 함수 자체는 처리.
        ("omnikit/2019350996/evt/status", "status"),
        # slash 없는 비정상 topic도 그 자체를 category로 반환 (호출자가 unknown 처리).
        ("standalone", "standalone"),
        # 빈 토픽 — 마지막 segment 빈 문자열.
        ("omnikit/2019350996/cmd/", ""),
    ],
)
def test_validate_category_extraction(topic, expected_category):
    cache = MessageIdCache(10)
    raw = make_envelope({})
    result = validate_cmd(raw, topic, cache)
    assert result.status == "accepted"
    assert result.category == expected_category


# ── CmdValidation NamedTuple 자체 ─────────────────────────────────────


def test_cmd_validation_is_namedtuple():
    """CmdValidation은 immutable NamedTuple — 호출자가 수정 못 함."""
    result = validate_cmd(make_envelope({}), "omnikit/x/cmd/stop", MessageIdCache(10))
    assert isinstance(result, CmdValidation)
    with pytest.raises(AttributeError):
        result.status = "tampered"  # type: ignore
