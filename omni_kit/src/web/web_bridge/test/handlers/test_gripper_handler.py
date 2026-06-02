"""GripperHandler 유닛 테스트 (C1).

SetGripper.srv 실호출 경로 + 미가용/실패 경로 mock 검증.
robot_handler 테스트 패턴(_FakeServiceClient) 재사용.
"""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from web_bridge.handlers.gripper import GripperHandler


class _FakeServiceClient:
    """create_client 반환 대체. service_is_ready + call_async + done_cb 캡처."""

    def __init__(self, ready: bool = True):
        self._ready = ready
        self.last_req = None
        self.future = MagicMock()
        self.future.add_done_callback = self._capture_done_cb
        self.done_cb = None

    def _capture_done_cb(self, cb):
        self.done_cb = cb

    def service_is_ready(self) -> bool:
        return self._ready

    def call_async(self, req):
        self.last_req = req
        return self.future


def _make_handler(*, gripper_ready=True):
    node = MagicMock()
    events = MagicMock()
    state = MagicMock()
    cli = _FakeServiceClient(ready=gripper_ready)
    node.create_client.return_value = cli

    handler = GripperHandler(
        node, events, state,
        set_gripper_path="/ur5/set_gripper",
        cbg=MagicMock(),
    )
    return {"handler": handler, "node": node, "events": events, "cli": cli}


# ── categories ────────────────────────────────────────────────────────


def test_categories_lists_gripper_only():
    h = _make_handler()["handler"]
    assert h.categories == ["gripper"]


# ── service unavailable (gripper 미연결 환경) ─────────────────────────


def test_handle_service_unavailable_emits_gripper_failed_br005():
    setup = _make_handler(gripper_ready=False)
    setup["handler"].handle("gripper", {"width": 30.0, "force": 40.0}, "c1")
    setup["events"].publish_event.assert_called_once()
    payload, corr = setup["events"].publish_event.call_args[0]
    assert payload["eventType"] == "GRIPPER_FAILED"
    assert payload["errorCode"] == "BR-005"
    assert payload["reason"] == "gripper_service_unavailable"
    assert corr == "c1"
    # 미가용이면 call_async 호출조차 안 함.
    assert setup["cli"].last_req is None


# ── 정상 호출 — request 매핑 검증 ────────────────────────────────────


def test_handle_calls_service_with_close_action_and_width_force():
    setup = _make_handler()
    setup["handler"].handle("gripper", {"width": 30.0, "force": 40.0}, "c2")
    req = setup["cli"].last_req
    assert req is not None
    assert req.action == "close"  # 고정
    assert req.width_mm == 30.0
    assert req.force_n == 40.0


def test_handle_default_width_force_when_missing():
    setup = _make_handler()
    setup["handler"].handle("gripper", {}, "c3")
    req = setup["cli"].last_req
    assert req is not None
    assert req.width_mm == 0.0
    assert req.force_n == 0.0


# ── done callback — SUCCESS path ─────────────────────────────────────


def test_done_success_emits_gripper_done_with_object_detected():
    setup = _make_handler()
    setup["handler"].handle("gripper", {"width": 30.0, "force": 40.0}, "c4")

    resp = MagicMock()
    resp.success = True
    resp.object_detected = True
    resp.message = "grip OK width=30mm"
    fut = MagicMock()
    fut.result.return_value = resp
    setup["cli"].done_cb(fut)

    last = setup["events"].publish_event.call_args[0][0]
    assert last["eventType"] == "GRIPPER_DONE"
    assert last["result"] == "SUCCESS"
    assert last["objectDetected"] is True
    assert last["message"] == "grip OK width=30mm"


def test_done_success_without_object_detected():
    setup = _make_handler()
    setup["handler"].handle("gripper", {"width": 70.0, "force": 40.0}, "c5")

    resp = MagicMock()
    resp.success = True
    resp.object_detected = False
    resp.message = "open OK"
    fut = MagicMock()
    fut.result.return_value = resp
    setup["cli"].done_cb(fut)

    last = setup["events"].publish_event.call_args[0][0]
    assert last["eventType"] == "GRIPPER_DONE"
    assert last["objectDetected"] is False


# ── done callback — FAILURE path ─────────────────────────────────────


def test_done_failure_emits_gripper_failed_rb200():
    setup = _make_handler()
    setup["handler"].handle("gripper", {"width": 30.0, "force": 40.0}, "c6")

    resp = MagicMock()
    resp.success = False
    resp.object_detected = False
    resp.message = "timeout waiting for busy=False (5.0s)"
    fut = MagicMock()
    fut.result.return_value = resp
    setup["cli"].done_cb(fut)

    last = setup["events"].publish_event.call_args[0][0]
    assert last["eventType"] == "GRIPPER_FAILED"
    assert last["errorCode"] == "RB-200"
    assert last["message"] == "timeout waiting for busy=False (5.0s)"


def test_done_exception_emits_gripper_failed_br005():
    setup = _make_handler()
    setup["handler"].handle("gripper", {"width": 30.0, "force": 40.0}, "c7")

    fut = MagicMock()
    fut.result.side_effect = RuntimeError("service link broken")
    setup["cli"].done_cb(fut)

    last = setup["events"].publish_event.call_args[0][0]
    assert last["eventType"] == "GRIPPER_FAILED"
    assert last["errorCode"] == "BR-005"
    assert last["reason"] == "gripper_call_exception"
