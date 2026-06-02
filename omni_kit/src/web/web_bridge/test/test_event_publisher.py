"""EventPublisher 유닛 테스트 (R8).

evt/* publish 메서드들이 올바른 topic/qos/retain + envelope 형식으로 publish하는지 검증.
mqtt_client는 MagicMock — publish 호출 인자만 capture.
"""
from __future__ import annotations

import json
from unittest.mock import MagicMock

import pytest

from web_bridge.event_publisher import EventPublisher


ROBOT_ID = "2019350996"
TOPIC_ROOT = f"omnikit/{ROBOT_ID}"
HEARTBEAT_TOPIC = "omnikit/system/heartbeat"


@pytest.fixture
def fake_mqtt():
    return MagicMock()


@pytest.fixture
def publisher(fake_mqtt):
    return EventPublisher(fake_mqtt, TOPIC_ROOT, HEARTBEAT_TOPIC, ROBOT_ID)


def _last_publish(fake_mqtt):
    """publish 마지막 호출 인자 추출 → (topic, envelope_dict, qos, retain)."""
    args, kwargs = fake_mqtt.publish.call_args
    topic = args[0] if args else kwargs["topic"]
    payload_bytes = args[1] if len(args) > 1 else kwargs["payload"]
    envelope = json.loads(payload_bytes.decode("utf-8"))
    qos = kwargs.get("qos")
    retain = kwargs.get("retain")
    return topic, envelope, qos, retain


# ── publish_status ────────────────────────────────────────────────────


def test_publish_status_topic_qos_retain(publisher, fake_mqtt):
    publisher.publish_status({"robotStatus": "CONNECTED"})
    topic, env, qos, retain = _last_publish(fake_mqtt)
    assert topic == f"{TOPIC_ROOT}/evt/status"
    assert qos == 0
    assert retain is True
    assert env["payload"] == {"robotStatus": "CONNECTED"}
    assert env["correlationId"] == ""


# ── publish_event ─────────────────────────────────────────────────────


def test_publish_event_qos1_retain_false(publisher, fake_mqtt):
    publisher.publish_event({"eventType": "RECONNECTED"})
    topic, env, qos, retain = _last_publish(fake_mqtt)
    assert topic == f"{TOPIC_ROOT}/evt/event"
    assert qos == 1
    assert retain is False
    assert env["payload"]["eventType"] == "RECONNECTED"


def test_publish_event_carries_correlation_id(publisher, fake_mqtt):
    publisher.publish_event({"eventType": "STEP_STARTED"}, correlation_id="abc-1")
    _, env, _, _ = _last_publish(fake_mqtt)
    assert env["correlationId"] == "abc-1"


# ── publish_freedrive ────────────────────────────────────────────────


def test_publish_freedrive_active_with_remaining(publisher, fake_mqtt):
    publisher.publish_freedrive(True, "user_request", correlation_id="c1", remaining=300.0)
    topic, env, qos, retain = _last_publish(fake_mqtt)
    assert topic == f"{TOPIC_ROOT}/evt/freedrive"
    assert qos == 1
    assert retain is True  # retain — 새 subscriber에 latest state 즉시 제공.
    assert env["payload"] == {"active": True, "reason": "user_request", "remainingSeconds": 300.0}
    assert env["correlationId"] == "c1"


def test_publish_freedrive_inactive_no_remaining(publisher, fake_mqtt):
    publisher.publish_freedrive(False, "timeout")
    _, env, _, _ = _last_publish(fake_mqtt)
    assert env["payload"] == {"active": False, "reason": "timeout"}
    assert "remainingSeconds" not in env["payload"]


# ── publish_safety ───────────────────────────────────────────────────


def test_publish_safety_includes_previous(publisher, fake_mqtt):
    publisher.publish_safety("PROTECTIVE_STOP", 3, "NORMAL")
    topic, env, qos, retain = _last_publish(fake_mqtt)
    assert topic == f"{TOPIC_ROOT}/evt/safety"
    assert qos == 1
    assert retain is True
    assert env["payload"] == {
        "safetyMode": "PROTECTIVE_STOP", "modeId": 3, "previousMode": "NORMAL"
    }


# ── publish_heartbeat ────────────────────────────────────────────────


def test_publish_heartbeat_topic_and_payload(publisher, fake_mqtt):
    publisher.publish_heartbeat(42.7)
    topic, env, qos, retain = _last_publish(fake_mqtt)
    assert topic == HEARTBEAT_TOPIC
    assert qos == 0
    assert retain is False
    assert env["payload"] == {"robotId": ROBOT_ID, "uptimeSec": 42.7}


def test_publish_heartbeat_rounds_uptime(publisher, fake_mqtt):
    publisher.publish_heartbeat(3.14159)
    _, env, _, _ = _last_publish(fake_mqtt)
    assert env["payload"]["uptimeSec"] == 3.1


# ── publish_conversation ─────────────────────────────────────────────


def test_publish_conversation_topic_qos_retain(publisher, fake_mqtt):
    publisher.publish_conversation("user", "안녕", 1747000000)
    topic, env, qos, retain = _last_publish(fake_mqtt)
    assert topic == f"{TOPIC_ROOT}/evt/conversation"
    assert qos == 1
    assert retain is False  # streaming — 새 subscriber는 진행 중 대화부터.
    assert env["payload"] == {
        "role": "user",
        "content": "안녕",
        "turnId": 1747000000,
        "status": "final",  # status 미지정 시 기본 "final".
    }


def test_publish_conversation_thinking_status(publisher, fake_mqtt):
    publisher.publish_conversation(
        "assistant", "", 1747000000, status="thinking",
    )
    _, env, _, _ = _last_publish(fake_mqtt)
    assert env["payload"]["role"] == "assistant"
    assert env["payload"]["status"] == "thinking"
    assert env["payload"]["content"] == ""
