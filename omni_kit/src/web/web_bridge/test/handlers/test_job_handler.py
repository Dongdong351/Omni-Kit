"""JobHandler 유닛 테스트 (JOB 실행 처리).

cmd/run_program 흐름:
  JOB_STARTED 즉시 → SaveProgram → RunProgram → JOB_COMPLETED/FAILED

mock 패턴:
  - node.create_client.side_effect = [save_cli, run_cli]
  - 각 service done callback 캡처 후 수동 발화로 SUCCESS/FAILURE 검증
"""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from web_bridge.handlers.job import JobHandler


class _FakeServiceClient:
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


def _make_handler(*, save_ready=True, run_ready=True):
    node = MagicMock()
    events = MagicMock()
    state = MagicMock()
    save_cli = _FakeServiceClient(ready=save_ready)
    run_cli = _FakeServiceClient(ready=run_ready)
    node.create_client.side_effect = [save_cli, run_cli]

    handler = JobHandler(
        node, events, state,
        save_program_path="/ur5/ext/save_program",
        run_program_path="/ur5/ext/run_program",
        cbg=MagicMock(),
    )
    return {
        "handler": handler, "node": node, "events": events,
        "save_cli": save_cli, "run_cli": run_cli,
    }


def _basic_payload():
    return {
        "jobId": 401,
        "jobName": "포장 시나리오 A",
        "source": {"posX": 300.0, "posY": -200.0, "posZ": 50.0,
                   "rotX": 180.0, "rotY": 0.0, "rotZ": 90.0},
        "target": {"posX": -300.0, "posY": -200.0, "posZ": 50.0,
                   "rotX": 180.0, "rotY": 0.0, "rotZ": -90.0},
        "homeName": "home",
        "approachOffsetZ": 100.0,
        "speed": 0.3,
        "acceleration": 0.3,
        "gripWidth": 37.5,
        "releaseWidth": 55.0,
        "gripForce": 40.0,
        "repeatCount": 2,
    }


# ── categories + JOB_STARTED ─────────────────────────────────────────


def test_categories_lists_run_program_only():
    h = _make_handler()["handler"]
    assert h.categories == ["run_program"]


def test_handle_publishes_job_started_immediately():
    setup = _make_handler()
    setup["handler"].handle("run_program", _basic_payload(), "c-job-1")
    # 첫 publish: JOB_STARTED.
    first_call = setup["events"].publish_event.call_args_list[0][0][0]
    assert first_call["eventType"] == "JOB_STARTED"
    assert first_call["jobId"] == 401
    assert first_call["repeatCount"] == 2


# ── SaveProgram 인자 매핑 ────────────────────────────────────────────


def test_save_program_request_maps_payload_correctly():
    setup = _make_handler()
    setup["handler"].handle("run_program", _basic_payload(), "c-job-2")
    req = setup["save_cli"].last_req
    assert req is not None
    assert req.approach_offset_z_mm == 100.0
    assert req.home_waypoint == "home"
    assert req.default_vel_scale == 0.3
    assert req.default_acc_scale == 0.3
    assert req.grip_width_mm == 37.5
    assert req.release_width_mm == 55.0
    assert req.grip_force_n == 40.0
    assert req.overwrite is True
    # placeholder waypoint name 고정.
    assert req.source_waypoint == "B"
    assert req.target_waypoint == "D"


def test_save_program_unavailable_emits_job_failed_br007():
    setup = _make_handler(save_ready=False)
    setup["handler"].handle("run_program", _basic_payload(), "c-job-3")
    # JOB_STARTED 1번 + JOB_FAILED 1번 = 총 2번.
    assert setup["events"].publish_event.call_count == 2
    last = setup["events"].publish_event.call_args_list[-1][0][0]
    assert last["eventType"] == "JOB_FAILED"
    assert last["errorCode"] == "BR-007"


# ── SaveProgram done → RunProgram ────────────────────────────────────


def test_save_program_failure_emits_job_failed_rb400():
    setup = _make_handler()
    setup["handler"].handle("run_program", _basic_payload(), "c-job-4")
    # SaveProgram done: success=false
    resp = MagicMock()
    resp.success = False
    resp.message = "name already taken"
    fut = MagicMock()
    fut.result.return_value = resp
    setup["save_cli"].done_cb(fut)
    last = setup["events"].publish_event.call_args_list[-1][0][0]
    assert last["eventType"] == "JOB_FAILED"
    assert last["errorCode"] == "RB-400"
    assert "name already taken" in last["message"]


def test_save_program_success_triggers_run_program_with_pose_override():
    setup = _make_handler()
    setup["handler"].handle("run_program", _basic_payload(), "c-job-5")

    save_resp = MagicMock()
    save_resp.success = True
    save_resp.message = "saved"
    save_fut = MagicMock()
    save_fut.result.return_value = save_resp
    setup["save_cli"].done_cb(save_fut)

    # RunProgram이 호출되었는지.
    run_req = setup["run_cli"].last_req
    assert run_req is not None
    assert run_req.repeat_count == 2
    # pose override frame_id가 채워졌는지 (override 활성 조건).
    # 2026-05-18 fix: "base_link"(라벨 거짓) → "base"(spec §4.7 일치). ext_control
    # transform_to_base_frame이 base→base_link 변환 적용.
    assert run_req.source_pose_override.header.frame_id == "base"
    assert run_req.target_pose_override.header.frame_id == "base"
    # mm → m 변환 확인 (source posX=300mm → 0.3m).
    assert abs(run_req.source_pose_override.pose.position.x - 0.3) < 1e-6
    assert abs(run_req.target_pose_override.pose.position.x - (-0.3)) < 1e-6


def test_save_program_success_without_source_target_uses_yaml_fallback():
    """source/target 누락 시 frame_id 빈 문자열 → ext_control이 yaml waypoint 그대로 사용 (override 비활성)."""
    setup = _make_handler()
    payload = {k: v for k, v in _basic_payload().items() if k not in ("source", "target")}
    setup["handler"].handle("run_program", payload, "c-job-fallback")

    save_resp = MagicMock()
    save_resp.success = True
    save_resp.message = "saved"
    save_fut = MagicMock()
    save_fut.result.return_value = save_resp
    setup["save_cli"].done_cb(save_fut)

    run_req = setup["run_cli"].last_req
    assert run_req is not None
    assert run_req.source_pose_override.header.frame_id == ""
    assert run_req.target_pose_override.header.frame_id == ""


# ── RunProgram done → JOB_COMPLETED / JOB_FAILED ─────────────────────


def test_run_program_success_emits_job_completed():
    setup = _make_handler()
    setup["handler"].handle("run_program", _basic_payload(), "c-job-6")
    # save success
    save_resp = MagicMock(); save_resp.success = True; save_resp.message = ""
    save_fut = MagicMock(); save_fut.result.return_value = save_resp
    setup["save_cli"].done_cb(save_fut)
    # run success
    run_resp = MagicMock()
    run_resp.success = True
    run_resp.message = "all steps done"
    run_resp.steps_executed = 14
    run_fut = MagicMock(); run_fut.result.return_value = run_resp
    setup["run_cli"].done_cb(run_fut)
    last = setup["events"].publish_event.call_args_list[-1][0][0]
    assert last["eventType"] == "JOB_COMPLETED"
    assert last["result"] == "SUCCESS"
    assert last["stepsExecuted"] == 14


def test_run_program_failure_emits_job_failed_rb400():
    setup = _make_handler()
    setup["handler"].handle("run_program", _basic_payload(), "c-job-7")
    save_resp = MagicMock(); save_resp.success = True; save_resp.message = ""
    save_fut = MagicMock(); save_fut.result.return_value = save_resp
    setup["save_cli"].done_cb(save_fut)
    run_resp = MagicMock()
    run_resp.success = False
    run_resp.message = "step 3 INVALID_MOTION_PLAN at source approach"
    run_resp.steps_executed = 2
    run_fut = MagicMock(); run_fut.result.return_value = run_resp
    setup["run_cli"].done_cb(run_fut)
    last = setup["events"].publish_event.call_args_list[-1][0][0]
    assert last["eventType"] == "JOB_FAILED"
    assert last["errorCode"] == "RB-400"
    assert last["stepsExecuted"] == 2


def test_run_program_unavailable_after_save_success_emits_br007():
    setup = _make_handler(run_ready=False)
    setup["handler"].handle("run_program", _basic_payload(), "c-job-8")
    save_resp = MagicMock(); save_resp.success = True; save_resp.message = ""
    save_fut = MagicMock(); save_fut.result.return_value = save_resp
    setup["save_cli"].done_cb(save_fut)
    last = setup["events"].publish_event.call_args_list[-1][0][0]
    assert last["eventType"] == "JOB_FAILED"
    assert last["errorCode"] == "BR-007"


# ── unknown category fallback ────────────────────────────────────────


def test_handle_unknown_category_warns():
    setup = _make_handler()
    setup["handler"].handle("unknown_cat", {}, "c-job-9")
    setup["node"].get_logger.return_value.warn.assert_called()
