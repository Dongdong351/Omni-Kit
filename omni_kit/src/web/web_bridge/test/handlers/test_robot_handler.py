"""RobotHandler 유닛 테스트 (R8).

cmd/stop, cmd/freedrive, cmd/move + motion_change 콜백 검증.
node.create_client / ActionClient / EventPublisher / StateCache 모두 mock.
voice_robot_interfaces SRV/Action message 클래스는 실제 사용 (Request() 객체에 attr set).
"""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from web_bridge.handlers.robot import RobotHandler


class _FakeServiceClient:
    """create_client 반환 대체. service_is_ready + call_async만 구현."""

    def __init__(self, ready: bool = True):
        self._ready = ready
        self.last_req = None
        self.future = MagicMock()
        self.future.add_done_callback = self._capture_done_cb

    def _capture_done_cb(self, cb):
        # done callback을 즉시 발화하지 않고 fixture에서 수동으로 발화.
        self.done_cb = cb

    def service_is_ready(self) -> bool:
        return self._ready

    def call_async(self, req):
        self.last_req = req
        return self.future


def _make_handler(
    *, estop_ready=True, freedrive_ready=True, recover_ready=True,
    action_server=True, send_goal_handle=None,
):
    """공통 setup — RobotHandler + 의존 mock 묶음 반환."""
    node = MagicMock()
    events = MagicMock()
    state = MagicMock()
    state.on_motion_change = []

    estop_cli = _FakeServiceClient(ready=estop_ready)
    freedrive_cli = _FakeServiceClient(ready=freedrive_ready)
    recover_cli = _FakeServiceClient(ready=recover_ready)
    # RobotHandler __init__의 create_client 순서: estop → freedrive → recover.
    node.create_client.side_effect = [estop_cli, freedrive_cli, recover_cli]
    node.create_timer.return_value = MagicMock()

    action_cli = MagicMock()
    action_cli.wait_for_server.return_value = action_server
    send_fut = MagicMock()
    send_fut.add_done_callback = lambda cb: setattr(send_fut, "captured_cb", cb)
    action_cli.send_goal_async.return_value = send_fut

    with patch("web_bridge.handlers.robot.ActionClient", return_value=action_cli):
        handler = RobotHandler(
            node, events, state,
            estop_path="/ur5/ext/emergency_stop",
            freedrive_path="/ur5/ext/set_freedrive",
            recover_path="/ur5/ext/recover",
            move_action_path="/ur5/move_to_pose",
            freedrive_timeout_default=300.0,
            cbg=MagicMock(),
        )

    return {
        "handler": handler, "node": node, "events": events, "state": state,
        "estop_cli": estop_cli, "freedrive_cli": freedrive_cli,
        "recover_cli": recover_cli,
        "action_cli": action_cli, "send_fut": send_fut,
    }


# ── categories + init ────────────────────────────────────────────────


def test_categories_lists_six_cmds():
    h = _make_handler()["handler"]
    assert h.categories == ["stop", "freedrive", "move", "recover", "move_tcp", "move_joint"]


def test_init_registers_motion_change_callback():
    setup = _make_handler()
    # state.on_motion_change에 handler._on_motion_change 한 개 등록되어야.
    assert len(setup["state"].on_motion_change) == 1


# ── cmd/stop ─────────────────────────────────────────────────────────


def test_handle_stop_service_unavailable_emits_execution_failed():
    setup = _make_handler(estop_ready=False)
    setup["handler"].handle("stop", {"reason": "USER_REQUEST"}, "c1")
    setup["events"].publish_event.assert_called_once()
    payload, corr = setup["events"].publish_event.call_args[0]
    assert payload["eventType"] == "EXECUTION_FAILED"
    assert payload["errorCode"] == "BR-001"
    assert corr == "c1"


def test_handle_stop_calls_service_with_reason_and_graceful():
    setup = _make_handler()
    setup["handler"].handle("stop", {"reason": "DANGER", "graceful": True}, "c2")
    req = setup["estop_cli"].last_req
    assert req is not None
    assert req.source == "DANGER"
    assert req.graceful is True


def test_handle_stop_done_acknowledged_emits_success():
    setup = _make_handler()
    setup["handler"].handle("stop", {}, "c3")
    # done callback 수동 발화: 응답 acknowledged=True.
    resp = MagicMock()
    resp.acknowledged = True
    fut = MagicMock()
    fut.result.return_value = resp
    setup["estop_cli"].done_cb(fut)
    last = setup["events"].publish_event.call_args[0][0]
    assert last["eventType"] == "STOP_TRIGGERED"
    assert last["result"] == "SUCCESS"
    assert last["trigger"] == "user"


def test_handle_stop_done_not_acknowledged_emits_failure():
    setup = _make_handler()
    setup["handler"].handle("stop", {}, "c4")
    resp = MagicMock()
    resp.acknowledged = False
    fut = MagicMock()
    fut.result.return_value = resp
    setup["estop_cli"].done_cb(fut)
    last = setup["events"].publish_event.call_args[0][0]
    assert last["result"] == "FAILURE"


# ── cmd/freedrive ────────────────────────────────────────────────────


def test_handle_freedrive_service_unavailable_emits_freedrive():
    setup = _make_handler(freedrive_ready=False)
    setup["handler"].handle("freedrive", {"enabled": True}, "c5")
    setup["events"].publish_freedrive.assert_called_once()
    args, _ = setup["events"].publish_freedrive.call_args
    # (active, reason, correlation_id) 위치 인자.
    assert args[0] is False  # _freedrive_active 초기값.
    assert args[1] == "service_unavailable"
    assert args[2] == "c5"


def test_handle_freedrive_enable_success_starts_timer_and_emits():
    setup = _make_handler()
    setup["handler"].handle("freedrive", {"enabled": True, "timeoutSeconds": 60}, "c6")
    # service done callback 발화 — success=True.
    resp = MagicMock()
    resp.success = True
    fut = MagicMock()
    fut.result.return_value = resp
    setup["freedrive_cli"].done_cb(fut)
    # timer 생성 + freedrive(active=True, "user_request", remaining=60.0).
    setup["node"].create_timer.assert_called_once()
    setup["events"].publish_freedrive.assert_called_with(
        True, "user_request", "c6", remaining=60.0,
    )


def test_handle_freedrive_disable_success_emits_inactive():
    setup = _make_handler()
    setup["handler"].handle("freedrive", {"enabled": False}, "c7")
    resp = MagicMock()
    resp.success = True
    fut = MagicMock()
    fut.result.return_value = resp
    setup["freedrive_cli"].done_cb(fut)
    setup["events"].publish_freedrive.assert_called_with(False, "user_request", "c7")


def test_handle_freedrive_service_failure_emits_service_failure():
    setup = _make_handler()
    setup["handler"].handle("freedrive", {"enabled": True}, "c8")
    resp = MagicMock()
    resp.success = False
    fut = MagicMock()
    fut.result.return_value = resp
    setup["freedrive_cli"].done_cb(fut)
    # publish_freedrive 호출 — reason="service_failure".
    last_call = setup["events"].publish_freedrive.call_args
    assert last_call[0][1] == "service_failure"


def test_freedrive_auto_expire_emits_timeout_when_active():
    setup = _make_handler()
    h = setup["handler"]
    # active 만들기: enable 후 done callback success.
    h.handle("freedrive", {"enabled": True, "timeoutSeconds": 60}, "c9")
    resp = MagicMock()
    resp.success = True
    fut = MagicMock()
    fut.result.return_value = resp
    setup["freedrive_cli"].done_cb(fut)
    setup["events"].publish_freedrive.reset_mock()

    # 새 service call에 대비 — done_cb는 이전 거 덮어쓰기.
    setup["freedrive_cli"].future = MagicMock()
    setup["freedrive_cli"].future.add_done_callback = setup["freedrive_cli"]._capture_done_cb

    # auto_expire 호출.
    h._freedrive_auto_expire()
    # service ready → call_async + done 발화.
    resp2 = MagicMock()
    resp2.success = True
    fut2 = MagicMock()
    fut2.result.return_value = resp2
    setup["freedrive_cli"].done_cb(fut2)
    setup["events"].publish_freedrive.assert_called_with(False, "timeout", "")


# ── cmd/move ─────────────────────────────────────────────────────────


def test_handle_move_action_server_unavailable_emits_step_failed():
    setup = _make_handler(action_server=False)
    setup["handler"].handle("move", {"stepOrder": 1, "actionType": "MOVE"}, "c10")
    last = setup["events"].publish_event.call_args[0][0]
    assert last["eventType"] == "STEP_FAILED"
    assert last["errorCode"] == "BR-002"
    assert last["stepOrder"] == 1


def test_handle_move_ready_emits_step_started_and_sends_goal():
    setup = _make_handler()
    setup["handler"].handle(
        "move",
        {"stepOrder": 3, "actionType": "MOVE", "motionType": "MOVE_L",
         "posX": 100.0, "posY": 200.0, "posZ": 50.0,
         "rotX": 0.0, "rotY": 0.0, "rotZ": 90.0,
         "speed": 0.5, "acceleration": 0.5},
        "c11",
    )
    # STEP_STARTED publish + send_goal_async 호출 확인.
    started_call = setup["events"].publish_event.call_args_list[0][0][0]
    assert started_call["eventType"] == "STEP_STARTED"
    assert started_call["stepOrder"] == 3
    setup["action_cli"].send_goal_async.assert_called_once()
    goal = setup["action_cli"].send_goal_async.call_args[0][0]
    assert goal.reference_frame == "base"
    assert goal.motion_type == "LIN"
    assert goal.vel_scale == 0.5


def test_handle_move_home_maps_to_home_frame_ptp():
    setup = _make_handler()
    setup["handler"].handle(
        "move", {"actionType": "HOME", "homeName": "rest", "stepOrder": 1}, "c12",
    )
    goal = setup["action_cli"].send_goal_async.call_args[0][0]
    assert goal.reference_frame == "home"
    assert goal.motion_type == "PTP"
    assert goal.home_name == "rest"


def test_handle_move_goal_rejected_emits_step_failed():
    setup = _make_handler()
    h = setup["handler"]
    h.handle("move", {"stepOrder": 2, "actionType": "MOVE"}, "c13")
    # goal response callback: accepted=False.
    goal_resp_fut = MagicMock()
    handle = MagicMock()
    handle.accepted = False
    goal_resp_fut.result.return_value = handle
    setup["send_fut"].captured_cb(goal_resp_fut)
    last = setup["events"].publish_event.call_args[0][0]
    assert last["eventType"] == "STEP_FAILED"
    assert last["errorCode"] == "BR-004"



# ── cmd/move_tcp (alias of move) ─────────────────────────────────────


def test_handle_move_tcp_uses_same_path_as_move():
    """move_tcp는 move의 facade — handler 동작이 동일."""
    setup = _make_handler()
    setup["handler"].handle(
        "move_tcp",
        {"stepOrder": 5, "actionType": "MOVE", "motionType": "MOVE_J",
         "posX": 100.0, "posY": 200.0, "posZ": 50.0,
         "rotX": 0.0, "rotY": 0.0, "rotZ": 90.0,
         "speed": 0.5, "acceleration": 0.5},
        "c-tcp",
    )
    started_call = setup["events"].publish_event.call_args_list[0][0][0]
    assert started_call["eventType"] == "STEP_STARTED"
    setup["action_cli"].send_goal_async.assert_called_once()
    goal = setup["action_cli"].send_goal_async.call_args[0][0]
    assert goal.reference_frame == "base"  # 기존 move와 동일 path


# ── cmd/move_joint ───────────────────────────────────────────────────


def test_handle_move_joint_list_payload_sends_goal_with_joint_angles_deg():
    setup = _make_handler()
    setup["handler"].handle(
        "move_joint",
        {"jointAngles": [0.0, -90.0, 90.0, -90.0, -90.0, 0.0],
         "speed": 0.05, "acceleration": 0.05, "stepOrder": 7},
        "c-jl",
    )
    started_call = setup["events"].publish_event.call_args_list[0][0][0]
    assert started_call["eventType"] == "STEP_STARTED"
    assert started_call["actionType"] == "JOINT"
    setup["action_cli"].send_goal_async.assert_called_once()
    goal = setup["action_cli"].send_goal_async.call_args[0][0]
    assert list(goal.joint_angles_deg) == [0.0, -90.0, 90.0, -90.0, -90.0, 0.0]
    assert goal.vel_scale == 0.05


def test_handle_move_joint_dict_payload_normalized_to_list():
    """jointAngles가 dict (evt/status currentJointAngles 형태)도 받아야 함."""
    setup = _make_handler()
    setup["handler"].handle(
        "move_joint",
        {"jointAngles": {"j1": 10, "j2": -80, "j3": 80, "j4": -80, "j5": -80, "j6": 0},
         "speed": 0.1, "acceleration": 0.1},
        "c-jd",
    )
    goal = setup["action_cli"].send_goal_async.call_args[0][0]
    assert list(goal.joint_angles_deg) == [10.0, -80.0, 80.0, -80.0, -80.0, 0.0]


def test_handle_move_joint_wrong_length_emits_step_failed():
    setup = _make_handler()
    setup["handler"].handle(
        "move_joint",
        {"jointAngles": [0.0, -90.0, 90.0]},  # 3개만
        "c-jbad",
    )
    setup["action_cli"].send_goal_async.assert_not_called()
    last = setup["events"].publish_event.call_args[0][0]
    assert last["eventType"] == "STEP_FAILED"
    assert last["errorCode"] == "RB-100"
    assert "6 values" in last["reason"]


def test_handle_move_joint_action_server_unavailable_emits_br002():
    setup = _make_handler(action_server=False)
    setup["handler"].handle(
        "move_joint",
        {"jointAngles": [0, -90, 90, -90, -90, 0]},
        "c-jna",
    )
    last = setup["events"].publish_event.call_args[0][0]
    assert last["eventType"] == "STEP_FAILED"
    assert last["errorCode"] == "BR-002"


# ── cmd/recover ──────────────────────────────────────────────────────


def test_handle_recover_service_unavailable_emits_br006():
    setup = _make_handler(recover_ready=False)
    setup["handler"].handle("recover", {"reason": "MAINTENANCE_EXIT"}, "c-rec-1")
    setup["events"].publish_event.assert_called_once()
    payload, corr = setup["events"].publish_event.call_args[0]
    assert payload["eventType"] == "RECOVER_FAILED"
    assert payload["errorCode"] == "BR-006"
    assert payload["reason"] == "MAINTENANCE_EXIT"
    assert corr == "c-rec-1"


def test_handle_recover_success_emits_recover_done():
    setup = _make_handler()
    setup["handler"].handle("recover", {"reason": "USER_REQUEST"}, "c-rec-2")
    resp = MagicMock()
    resp.success = True
    resp.message = "recovered. safety_mode=NORMAL"
    fut = MagicMock()
    fut.result.return_value = resp
    setup["recover_cli"].done_cb(fut)
    last = setup["events"].publish_event.call_args[0][0]
    assert last["eventType"] == "RECOVER_DONE"
    assert last["result"] == "SUCCESS"
    assert last["message"] == "recovered. safety_mode=NORMAL"


def test_handle_recover_response_failure_emits_rb300():
    setup = _make_handler()
    setup["handler"].handle("recover", {}, "c-rec-3")
    resp = MagicMock()
    resp.success = False
    resp.message = "safety_mode still PROTECTIVE_STOP after recover"
    fut = MagicMock()
    fut.result.return_value = resp
    setup["recover_cli"].done_cb(fut)
    last = setup["events"].publish_event.call_args[0][0]
    assert last["eventType"] == "RECOVER_FAILED"
    assert last["errorCode"] == "RB-300"


def test_handle_recover_exception_emits_rb300():
    setup = _make_handler()
    setup["handler"].handle("recover", {}, "c-rec-4")
    fut = MagicMock()
    fut.result.side_effect = RuntimeError("dashboard link broken")
    setup["recover_cli"].done_cb(fut)
    last = setup["events"].publish_event.call_args[0][0]
    assert last["eventType"] == "RECOVER_FAILED"
    assert last["errorCode"] == "RB-300"


# ── _on_motion_change (state 콜백) ───────────────────────────────────


def test_on_motion_change_error_transition_emits_external_stop():
    setup = _make_handler()
    setup["handler"]._on_motion_change("idle", "error")
    last = setup["events"].publish_event.call_args[0][0]
    assert last["eventType"] == "STOP_TRIGGERED"
    assert last["trigger"] == "external"
    assert last["previousState"] == "idle"


def test_on_motion_change_non_error_does_not_publish():
    setup = _make_handler()
    setup["handler"]._on_motion_change("idle", "executing")
    setup["events"].publish_event.assert_not_called()


def test_on_motion_change_error_to_error_does_not_republish():
    setup = _make_handler()
    setup["handler"]._on_motion_change("error", "error")
    setup["events"].publish_event.assert_not_called()


# ── dispatch ─────────────────────────────────────────────────────────


def test_handle_unknown_category_warns():
    setup = _make_handler()
    setup["handler"].handle("unknown", {}, "c14")
    setup["node"].get_logger.return_value.warn.assert_called()
