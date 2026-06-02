"""ProgramRunner 단위 테스트 — schema v2 (setup/loop/teardown) + pickplace template."""

from dataclasses import dataclass
from unittest.mock import MagicMock

import pytest
from geometry_msgs.msg import Pose

from ur5_ext_control.program_runner import (
    ProgramData,
    ProgramRunner,
    ProgramStep,
    ProgramStorage,
    YamlProgramBackend,
    build_pickplace_program,
)
from ur5_ext_control.waypoint_storage import (
    WaypointData,
    WaypointStorage,
    YamlBackend,
)


@dataclass
class _FakePilzResult:
    success: bool
    message: str = "fake"
    trajectory: object = None
    planning_time: float = 0.0
    execution_time: float = 0.0


class _FakePilz:
    def __init__(self, results: list[bool] | None = None) -> None:
        self.calls: list[dict] = []        # 모든 motion call (pose + joint)
        self.joint_calls: list[dict] = []  # plan_and_execute_joint만
        self._results = list(results or [])

    def plan_and_execute(self, target_pose, motion_type, vel_scale, acc_scale, dry_run):
        self.calls.append({
            "kind": "pose",
            "pose": target_pose,
            "motion": motion_type,
            "vel": vel_scale,
            "acc": acc_scale,
        })
        ok = self._results.pop(0) if self._results else True
        return _FakePilzResult(success=ok, message=("ok" if ok else "fail"))

    def plan_and_execute_joint(self, target_joints, vel_scale, acc_scale, dry_run):
        entry = {
            "kind": "joint",
            "joints": list(target_joints),
            "vel": vel_scale,
            "acc": acc_scale,
        }
        self.calls.append(entry)
        self.joint_calls.append(entry)
        ok = self._results.pop(0) if self._results else True
        return _FakePilzResult(success=ok, message=("ok" if ok else "fail"))


class _FakeResolver:
    @staticmethod
    def base_pose_to_tool0(pose: Pose) -> Pose:
        return pose


def _wp_pose(x_mm=400.0, y_mm=0.0, z_mm=300.0) -> Pose:
    p = Pose()
    p.position.x = x_mm / 1000.0
    p.position.y = y_mm / 1000.0
    p.position.z = z_mm / 1000.0
    p.orientation.x = 1.0
    p.orientation.y = 0.0
    p.orientation.z = 0.0
    p.orientation.w = 0.0
    return p


def _make_runner(tmp_path, results=None):
    wp_dir = tmp_path / "wp"
    pg_dir = tmp_path / "pg"
    wp_dir.mkdir()
    pg_dir.mkdir()
    waypoints = WaypointStorage(YamlBackend(str(wp_dir)))
    programs = ProgramStorage(YamlProgramBackend(str(pg_dir)))
    waypoints.save(WaypointData.from_pose("home", _wp_pose(0, 0, 500)), overwrite=True)
    waypoints.save(WaypointData.from_pose("B", _wp_pose(400, 0, 200)), overwrite=True)
    waypoints.save(WaypointData.from_pose("D", _wp_pose(0, 400, 200)), overwrite=True)
    pilz = _FakePilz(results)
    runner = ProgramRunner(
        node=MagicMock(),
        pilz_client=pilz,
        frame_resolver=_FakeResolver(),
        waypoint_storage=waypoints,
        program_storage=programs,
        default_vel_scale=0.1,
        default_acc_scale=0.1,
        workspace_check_fn=lambda pose: (True, "ok"),
    )
    return runner, pilz, waypoints, programs


# ── build_pickplace_program ───────────────────────────────────────────

def test_pickplace_template_structure():
    p = build_pickplace_program(
        name="Q", source_waypoint="B", target_waypoint="D",
        approach_offset_z_mm=50.0, home_waypoint="home",
    )
    assert p.name == "Q"
    assert p.source_waypoint == "B"
    assert p.target_waypoint == "D"
    assert p.approach_offset_z_mm == 50.0
    assert p.home_waypoint == "home"
    assert len(p.setup_steps) == 1
    assert p.setup_steps[0].waypoint == "home"
    assert p.setup_steps[0].motion == "PTP"
    # 9 step: source approach(PTP+off) → gripper_open(pre-reset) → src LIN
    # → gripper_close → src LIN(+off) → target approach(PTP+off) → tgt LIN
    # → gripper_open → tgt LIN(+off)
    assert len(p.loop_steps) == 9
    expected = [
        ("waypoint", "B", "PTP", 50.0),
        ("action", "gripper_open", None, None),    # NEW pre-pickup reset
        ("waypoint", "B", "LIN", None),
        ("action", "gripper_close", None, None),
        ("waypoint", "B", "LIN", 50.0),
        ("waypoint", "D", "PTP", 50.0),
        ("waypoint", "D", "LIN", None),
        ("action", "gripper_open", None, None),
        ("waypoint", "D", "LIN", 50.0),
    ]
    for step, exp in zip(p.loop_steps, expected):
        assert step.type == exp[0]
        if exp[0] == "waypoint":
            assert step.waypoint == exp[1]
            assert step.motion == exp[2]
            assert step.approach_offset_z_mm == exp[3]
        else:  # action
            assert step.action == exp[1]
    assert len(p.teardown_steps) == 1
    assert p.teardown_steps[0].waypoint == "home"


def test_pickplace_template_default_offset_when_zero():
    # 0 → DEFAULT_APPROACH_OFFSET_Z_MM (100.0)으로 fallback.
    p = build_pickplace_program("Q", "B", "D", approach_offset_z_mm=0.0)
    assert p.approach_offset_z_mm == 100.0


def test_pickplace_template_gripper_default_when_zero():
    # gripper width/force 0 → template default.
    p = build_pickplace_program(
        "Q", "B", "D",
        grip_width_mm=0.0, release_width_mm=0.0, grip_force_n=0.0,
    )
    close_step = next(s for s in p.loop_steps if s.action == "gripper_close")
    open_step = next(s for s in p.loop_steps if s.action == "gripper_open")
    assert close_step.width_mm == 37.5   # DEFAULT_GRIP_WIDTH_MM
    assert close_step.force_n == 40.0    # DEFAULT_GRIP_FORCE_N
    assert open_step.width_mm == 55.0    # DEFAULT_RELEASE_WIDTH_MM
    assert open_step.force_n == 40.0


def test_pickplace_template_gripper_user_values():
    p = build_pickplace_program(
        "Q", "B", "D",
        grip_width_mm=25.0, release_width_mm=80.0, grip_force_n=60.0,
    )
    close_step = next(s for s in p.loop_steps if s.action == "gripper_close")
    open_step = next(s for s in p.loop_steps if s.action == "gripper_open")
    assert close_step.width_mm == 25.0
    assert close_step.force_n == 60.0
    assert open_step.width_mm == 80.0
    assert open_step.force_n == 60.0


def test_pickplace_template_default_home_when_empty():
    p = build_pickplace_program("Q", "B", "D", home_waypoint="")
    assert p.home_waypoint == "home"


# ── ProgramStorage save/load round-trip ──────────────────────────────

def test_program_storage_save_load_round_trip(tmp_path):
    backend = YamlProgramBackend(str(tmp_path))
    storage = ProgramStorage(backend)
    p = build_pickplace_program("Q", "B", "D", approach_offset_z_mm=30.0)
    storage.save(p, overwrite=False)

    assert storage.exists("Q")
    loaded = storage.load("Q")
    assert loaded.name == "Q"
    assert loaded.source_waypoint == "B"
    assert loaded.target_waypoint == "D"
    assert loaded.approach_offset_z_mm == 30.0
    assert len(loaded.setup_steps) == 1
    assert len(loaded.loop_steps) == 9   # 8 → 9 (pre-pickup gripper_open 추가)
    assert len(loaded.teardown_steps) == 1


def test_program_storage_overwrite_false_raises(tmp_path):
    storage = ProgramStorage(YamlProgramBackend(str(tmp_path)))
    p = build_pickplace_program("X", "B", "D")
    storage.save(p, overwrite=False)
    with pytest.raises(FileExistsError):
        storage.save(p, overwrite=False)
    storage.save(p, overwrite=True)   # OK


def test_program_storage_list_sorted(tmp_path):
    storage = ProgramStorage(YamlProgramBackend(str(tmp_path)))
    storage.save(build_pickplace_program("zebra", "B", "D"), overwrite=False)
    storage.save(build_pickplace_program("apple", "B", "D"), overwrite=False)
    storage.save(build_pickplace_program("mango", "B", "D"), overwrite=False)
    assert storage.list_names() == ["apple", "mango", "zebra"]


# ── ProgramRunner — setup / loop × repeat / teardown ─────────────────

def test_run_pickplace_repeat_1(tmp_path):
    runner, pilz, _, programs = _make_runner(tmp_path)
    p = build_pickplace_program("Q", "B", "D", approach_offset_z_mm=50.0)
    programs.save(p, overwrite=False)

    result = runner.run("Q", repeat_count=1, cancel_check_fn=lambda: False)
    assert result.success
    # setup(1) + loop(9) × 1 + teardown(1) = 11. action 3개(open/close/open) 포함.
    assert result.steps_executed == 11
    waypoint_calls = [c for c in pilz.calls]
    # 1(setup home PTP) + 6(loop 6 waypoint steps; 3 action 제외) + 1(teardown) = 8
    assert len(waypoint_calls) == 8


def test_run_pickplace_repeat_3(tmp_path):
    runner, pilz, _, programs = _make_runner(tmp_path)
    p = build_pickplace_program("Q", "B", "D")
    programs.save(p, overwrite=False)

    result = runner.run("Q", repeat_count=3, cancel_check_fn=lambda: False)
    assert result.success
    # setup(1) + loop(9) × 3 + teardown(1) = 29
    assert result.steps_executed == 29
    # PilzClient 호출: 1(setup) + 6×3(loop waypoints) + 1(teardown) = 20
    assert len(pilz.calls) == 20


def test_run_pickplace_repeat_zero_runs_once(tmp_path):
    runner, _, _, programs = _make_runner(tmp_path)
    programs.save(build_pickplace_program("Q", "B", "D"), overwrite=False)
    result = runner.run("Q", repeat_count=0, cancel_check_fn=lambda: False)
    assert result.success
    assert result.steps_executed == 11   # 1 + 9 + 1


def test_step_failure_aborts_during_loop(tmp_path):
    # results 적용은 PilzClient 호출에만. loop step 1은 action(gripper_open, fallback)이라
    # PilzClient 호출 X. 따라서:
    #   setup(call 1, True) → loop[0] PTP approach(call 2, True) → loop[1] action(skip pilz)
    #   → loop[2] LIN source(call 3, False) → abort.
    runner, pilz, _, programs = _make_runner(tmp_path, results=[True, True, False])
    programs.save(build_pickplace_program("Q", "B", "D"), overwrite=False)
    result = runner.run("Q", repeat_count=1, cancel_check_fn=lambda: False)
    assert not result.success
    assert "step_failed" in result.message
    assert "loop[0]" in result.message
    # setup(1) + loop step 0(1) + loop step 1 action(1) = 3 succeeded before failure
    assert result.steps_executed == 3


def test_cancel_between_setup_and_loop(tmp_path):
    runner, pilz, _, programs = _make_runner(tmp_path)
    programs.save(build_pickplace_program("Q", "B", "D"), overwrite=False)

    counter = {"n": 0}

    def cancel_fn():
        counter["n"] += 1
        return counter["n"] > 1   # 첫 호출 False (setup 통과), 두 번째 True (loop 진입 차단)

    result = runner.run("Q", repeat_count=1, cancel_check_fn=cancel_fn)
    assert not result.success
    assert "cancelled" in result.message
    assert "loop[0]" in result.message
    assert result.steps_executed == 1   # setup만 실행


def test_action_step_fallback_when_no_gripper_client(tmp_path, monkeypatch):
    """gripper_client=None (default) → soft fallback (sleep). 모든 action 성공."""
    monkeypatch.setattr(
        "ur5_ext_control.program_runner.GRIPPER_FALLBACK_SLEEP_SEC", 0.0
    )
    runner, pilz, _, programs = _make_runner(tmp_path)
    programs.save(build_pickplace_program("Q", "B", "D"), overwrite=False)
    result = runner.run("Q", repeat_count=1, cancel_check_fn=lambda: False)
    assert result.success
    # action steps은 PilzClient 호출 안 함 (loop의 9 step 중 3개는 action)
    assert len(pilz.calls) == 8   # setup(1) + loop_waypoints(6) + teardown(1)


class _FakeGripperResponse:
    def __init__(self, success=True, object_detected=False, message=""):
        self.success = success
        self.object_detected = object_detected
        self.message = message


class _FakeFuture:
    def __init__(self, response):
        self._response = response
        self._done = True   # 즉시 완료 (테스트 단순화)

    def done(self) -> bool:
        return self._done

    def result(self):
        return self._response


class _FakeGripperRequest:
    def __init__(self):
        self.action = ""
        self.width_mm = 0.0
        self.force_n = 0.0


class _FakeGripperClient:
    def __init__(self, ready=True, response=None):
        self._ready = ready
        self._response = response or _FakeGripperResponse()
        self.calls = []

    def service_is_ready(self) -> bool:
        return self._ready

    def call_async(self, req):
        self.calls.append({
            "action": req.action,
            "width_mm": req.width_mm,
            "force_n": req.force_n,
        })
        return _FakeFuture(self._response)


def _make_runner_with_gripper(tmp_path, gripper_client=None, results=None):
    wp_dir = tmp_path / "wp"
    pg_dir = tmp_path / "pg"
    wp_dir.mkdir()
    pg_dir.mkdir()
    waypoints = WaypointStorage(YamlBackend(str(wp_dir)))
    programs = ProgramStorage(YamlProgramBackend(str(pg_dir)))
    waypoints.save(WaypointData.from_pose("home", _wp_pose(0, 0, 500)), overwrite=True)
    waypoints.save(WaypointData.from_pose("B", _wp_pose(400, 0, 200)), overwrite=True)
    waypoints.save(WaypointData.from_pose("D", _wp_pose(0, 400, 200)), overwrite=True)
    pilz = _FakePilz(results)
    runner = ProgramRunner(
        node=MagicMock(),
        pilz_client=pilz,
        frame_resolver=_FakeResolver(),
        waypoint_storage=waypoints,
        program_storage=programs,
        default_vel_scale=0.1,
        default_acc_scale=0.1,
        workspace_check_fn=lambda pose: (True, "ok"),
        gripper_client=gripper_client,
        gripper_request_factory=_FakeGripperRequest,
    )
    return runner, pilz, programs


def test_gripper_service_called_when_ready(tmp_path):
    """gripper_client.service_is_ready()=True → 실제 호출."""
    gripper = _FakeGripperClient(ready=True, response=_FakeGripperResponse(success=True))
    runner, pilz, programs = _make_runner_with_gripper(tmp_path, gripper_client=gripper)
    programs.save(build_pickplace_program("Q", "B", "D"), overwrite=False)
    result = runner.run("Q", repeat_count=1, cancel_check_fn=lambda: False)
    assert result.success
    # loop의 action 3개 (pre-pickup gripper_open + gripper_close + post-place gripper_open)
    assert len(gripper.calls) == 3
    assert gripper.calls[0]["action"] == "open"   # pre-pickup reset (NEW)
    assert gripper.calls[1]["action"] == "close"
    assert gripper.calls[2]["action"] == "open"


def test_gripper_fallback_when_not_ready(tmp_path, monkeypatch):
    """service_is_ready()=False → fallback (sleep)."""
    monkeypatch.setattr(
        "ur5_ext_control.program_runner.GRIPPER_FALLBACK_SLEEP_SEC", 0.0
    )
    gripper = _FakeGripperClient(ready=False)
    runner, pilz, programs = _make_runner_with_gripper(tmp_path, gripper_client=gripper)
    programs.save(build_pickplace_program("Q", "B", "D"), overwrite=False)
    result = runner.run("Q", repeat_count=1, cancel_check_fn=lambda: False)
    assert result.success
    assert len(gripper.calls) == 0  # 호출 안 함 (fallback)


def test_gripper_failure_aborts_program(tmp_path):
    """SetGripper response.success=False → step_failed."""
    gripper = _FakeGripperClient(
        ready=True,
        response=_FakeGripperResponse(success=False, message="grip slipped"),
    )
    runner, pilz, programs = _make_runner_with_gripper(tmp_path, gripper_client=gripper)
    programs.save(build_pickplace_program("Q", "B", "D"), overwrite=False)
    result = runner.run("Q", repeat_count=1, cancel_check_fn=lambda: False)
    assert not result.success
    assert "gripper_fail" in result.message
    # 첫 gripper call (pre-pickup gripper_open)에서 abort. 후속 안 실행.
    assert len(gripper.calls) == 1
    assert gripper.calls[0]["action"] == "open"   # pre-pickup reset 위치


def test_gripper_passes_width_force(tmp_path):
    gripper = _FakeGripperClient(ready=True)
    runner, pilz, programs = _make_runner_with_gripper(tmp_path, gripper_client=gripper)
    p = build_pickplace_program("Q", "B", "D")
    # 새 template 인덱스: loop_steps[3] = gripper_close (이전 [2]에서 변경 — pre-pickup
    # gripper_open이 [1]로 들어와 close가 [3]).
    p.loop_steps[3].width_mm = 30.0
    p.loop_steps[3].force_n = 20.0
    programs.save(p, overwrite=False)
    runner.run("Q", repeat_count=1, cancel_check_fn=lambda: False)
    # gripper.calls[1]이 close (calls[0]은 pre-pickup open).
    assert gripper.calls[1]["action"] == "close"
    assert gripper.calls[1]["width_mm"] == 30.0
    assert gripper.calls[1]["force_n"] == 20.0


def test_approach_offset_z_applied_correctly(tmp_path):
    runner, pilz, _, programs = _make_runner(tmp_path)
    programs.save(
        build_pickplace_program("Q", "B", "D", approach_offset_z_mm=50.0),
        overwrite=False,
    )
    runner.run("Q", repeat_count=1, cancel_check_fn=lambda: False)
    # B z=200mm. approach pose: 200+50=250mm = 0.25m
    # Setup: home(z=500mm) PTP — pilz.calls[0]
    # Loop step 0: B approach (PTP, z=250mm) — pilz.calls[1]
    # Loop step 1: B (LIN, z=200mm) — pilz.calls[2]
    # Loop step 3: B approach (LIN, z=250mm) — pilz.calls[3]
    # Loop step 4: D approach (PTP, z=250mm) — pilz.calls[4]
    # Loop step 5: D (LIN, z=200mm) — pilz.calls[5]
    # Loop step 7: D approach (LIN, z=250mm) — pilz.calls[6]
    # Teardown: home(z=500mm) PTP — pilz.calls[7]
    assert pilz.calls[0]["pose"].position.z == pytest.approx(0.5)   # home setup
    assert pilz.calls[1]["pose"].position.z == pytest.approx(0.25)  # B approach
    assert pilz.calls[1]["motion"] == "PTP"
    assert pilz.calls[2]["pose"].position.z == pytest.approx(0.20)  # B
    assert pilz.calls[2]["motion"] == "LIN"
    assert pilz.calls[3]["pose"].position.z == pytest.approx(0.25)  # B approach (LIN up)
    assert pilz.calls[3]["motion"] == "LIN"
    assert pilz.calls[7]["pose"].position.z == pytest.approx(0.5)   # home teardown


def test_load_failed_for_missing_program(tmp_path):
    runner, _, _, _ = _make_runner(tmp_path)
    result = runner.run("missing", repeat_count=1, cancel_check_fn=lambda: False)
    assert not result.success
    assert "load_failed" in result.message
    assert result.steps_executed == 0


def test_program_default_vel_used_when_no_step_override(tmp_path):
    runner, pilz, _, programs = _make_runner(tmp_path)
    p = build_pickplace_program(
        "Q", "B", "D",
        default_vel_scale=0.5, default_acc_scale=0.5,
    )
    programs.save(p, overwrite=False)
    runner.run("Q", repeat_count=1, cancel_check_fn=lambda: False)
    # 모든 호출에 vel=0.5, acc=0.5 (template steps에 vel_scale 명시 X)
    assert all(c["vel"] == pytest.approx(0.5) for c in pilz.calls)
    assert all(c["acc"] == pytest.approx(0.5) for c in pilz.calls)


def test_run_override_supersedes_program_default(tmp_path):
    runner, pilz, _, programs = _make_runner(tmp_path)
    p = build_pickplace_program(
        "Q", "B", "D",
        default_vel_scale=0.5, default_acc_scale=0.5,
    )
    programs.save(p, overwrite=False)
    runner.run(
        "Q", repeat_count=1, cancel_check_fn=lambda: False,
        vel_scale_override=0.05, acc_scale_override=0.05,
    )
    # override가 program default 0.5를 덮어 0.05로 모두 호출
    assert all(c["vel"] == pytest.approx(0.05) for c in pilz.calls)
    assert all(c["acc"] == pytest.approx(0.05) for c in pilz.calls)


def test_step_vel_supersedes_run_override(tmp_path):
    # step.vel_scale가 명시된 step은 run override보다 우선.
    runner, pilz, _, programs = _make_runner(tmp_path)
    # 첫 loop step에만 vel_scale=0.9 명시 (template 직접 수정).
    p = build_pickplace_program("Q", "B", "D", default_vel_scale=0.5)
    p.loop_steps[0].vel_scale = 0.9
    programs.save(p, overwrite=False)
    runner.run(
        "Q", repeat_count=1, cancel_check_fn=lambda: False,
        vel_scale_override=0.05,
    )
    # pilz.calls[0]: setup (override) → 0.05
    # pilz.calls[1]: loop step 0 (step 명시 0.9) → 0.9
    # pilz.calls[2..]: loop steps with override → 0.05
    assert pilz.calls[0]["vel"] == pytest.approx(0.05)
    assert pilz.calls[1]["vel"] == pytest.approx(0.9)
    for c in pilz.calls[2:]:
        assert c["vel"] == pytest.approx(0.05)


def test_zero_override_falls_back_to_program_default(tmp_path):
    runner, pilz, _, programs = _make_runner(tmp_path)
    p = build_pickplace_program("Q", "B", "D", default_vel_scale=0.4)
    programs.save(p, overwrite=False)
    # override=0 → program default 사용
    runner.run(
        "Q", repeat_count=1, cancel_check_fn=lambda: False,
        vel_scale_override=0.0, acc_scale_override=0.0,
    )
    assert all(c["vel"] == pytest.approx(0.4) for c in pilz.calls)


def test_joint_ptp_when_saved_joints_present(tmp_path):
    """waypoint에 saved_joints_deg 있으면 PTP step은 joint goal로 (IK 우회).

    home_step (offset 없음, PTP)이 setup으로 가는데, home waypoint가 saved_joints
    가지면 joint PTP. PilzClient.plan_and_execute_joint 호출.
    """
    wp_dir = tmp_path / "wp"
    pg_dir = tmp_path / "pg"
    wp_dir.mkdir(); pg_dir.mkdir()
    waypoints = WaypointStorage(YamlBackend(str(wp_dir)))
    programs = ProgramStorage(YamlProgramBackend(str(pg_dir)))
    # home에 saved_joints 박아서 저장.
    home_wp = WaypointData.from_pose(
        "home", _wp_pose(0, 0, 500),
        saved_joints_rad=[0.0, -1.5708, 1.5708, -1.5708, -1.5708, 0.0],
    )
    waypoints.save(home_wp, overwrite=True)
    waypoints.save(WaypointData.from_pose("B", _wp_pose(400, 0, 200)), overwrite=True)
    waypoints.save(WaypointData.from_pose("D", _wp_pose(0, 400, 200)), overwrite=True)
    pilz = _FakePilz()
    runner = ProgramRunner(
        node=MagicMock(), pilz_client=pilz, frame_resolver=_FakeResolver(),
        waypoint_storage=waypoints, program_storage=programs,
        default_vel_scale=0.1, default_acc_scale=0.1,
        workspace_check_fn=lambda pose: (True, "ok"),
    )
    programs.save(build_pickplace_program("Q", "B", "D"), overwrite=False)
    runner.run("Q", repeat_count=1, cancel_check_fn=lambda: False)

    # setup home + teardown home은 joint goal (saved_joints 있음, offset 없음, PTP).
    # B/D는 saved_joints 없으므로 pose goal.
    assert pilz.calls[0]["kind"] == "joint"   # setup home
    assert pilz.calls[0]["joints"][0] == pytest.approx(0.0)
    assert pilz.calls[0]["joints"][1] == pytest.approx(-1.5708)
    assert pilz.calls[-1]["kind"] == "joint"  # teardown home
    # 중간 B/D step은 모두 pose goal.
    for c in pilz.calls[1:-1]:
        assert c["kind"] == "pose"


def test_pose_ptp_when_no_saved_joints(tmp_path):
    """saved_joints 없으면 PTP라도 pose goal (legacy / yaml 직접 작성 케이스)."""
    runner, pilz, _, programs = _make_runner(tmp_path)  # _make_runner는 saved_joints 없이 capture
    programs.save(build_pickplace_program("Q", "B", "D"), overwrite=False)
    runner.run("Q", repeat_count=1, cancel_check_fn=lambda: False)
    # 모든 motion call이 pose 기반.
    for c in pilz.calls:
        assert c["kind"] == "pose"
    assert len(pilz.joint_calls) == 0


def test_vision_saved_waypoint_without_joints_uses_pose_for_ptp(tmp_path):
    """vision source 저장본은 saved_joints가 없어 PTP도 pose goal로 실행."""
    runner, pilz, waypoints, programs = _make_runner(tmp_path)
    waypoints.save(
        WaypointData.from_pose("O", _wp_pose(500, 100, 30), saved_joints_rad=[]),
        overwrite=True,
    )
    program = ProgramData(
        name="vision_program",
        default_vel_scale=0.3,
        default_acc_scale=0.1,
        loop_steps=[ProgramStep(type="waypoint", waypoint="O", motion="PTP")],
    )
    programs.save(program, overwrite=False)

    result = runner.run(
        "vision_program",
        repeat_count=1,
        cancel_check_fn=lambda: False,
    )

    assert result.success, result.message
    assert len(pilz.calls) == 1
    assert pilz.calls[0]["kind"] == "pose"
    assert len(pilz.joint_calls) == 0


def test_approach_offset_forces_pose_goal_even_with_saved_joints(tmp_path):
    """approach_offset_z_mm 있는 step은 saved_joints 무시 (offset이 joints에 반영 안 됨)."""
    wp_dir = tmp_path / "wp"
    pg_dir = tmp_path / "pg"
    wp_dir.mkdir(); pg_dir.mkdir()
    waypoints = WaypointStorage(YamlBackend(str(wp_dir)))
    programs = ProgramStorage(YamlProgramBackend(str(pg_dir)))
    # B에 saved_joints 박음 — 그러나 approach offset 있는 step에서는 무시되어야.
    waypoints.save(WaypointData.from_pose("home", _wp_pose(0, 0, 500)), overwrite=True)
    b_wp = WaypointData.from_pose(
        "B", _wp_pose(400, 0, 200),
        saved_joints_rad=[0.1, -1.5, 1.6, -1.7, -1.5, 0.2],
    )
    waypoints.save(b_wp, overwrite=True)
    waypoints.save(WaypointData.from_pose("D", _wp_pose(0, 400, 200)), overwrite=True)
    pilz = _FakePilz()
    runner = ProgramRunner(
        node=MagicMock(), pilz_client=pilz, frame_resolver=_FakeResolver(),
        waypoint_storage=waypoints, program_storage=programs,
        default_vel_scale=0.1, default_acc_scale=0.1,
        workspace_check_fn=lambda pose: (True, "ok"),
    )
    programs.save(
        build_pickplace_program("Q", "B", "D", approach_offset_z_mm=50.0),
        overwrite=False,
    )
    runner.run("Q", repeat_count=1, cancel_check_fn=lambda: False)

    # B 관련 PilzClient 호출:
    #   loop step 0 (B PTP approach, offset=50)  → pose goal (offset → joint 무시)
    #   loop step 2 (B LIN, offset=None)         → pose goal (LIN은 항상 pose)
    #   loop step 4 (B LIN approach, offset=50)  → pose goal
    # B에 saved_joints 있어도 offset 또는 LIN 때문에 joint goal 사용 안 됨.
    # (home/D는 saved_joints 없음 → pose goal.)
    # joint goal 호출이 한 번도 없어야.
    assert len(pilz.joint_calls) == 0


def test_workspace_violation_blocks_step(tmp_path):
    wp_dir = tmp_path / "wp"
    pg_dir = tmp_path / "pg"
    wp_dir.mkdir(); pg_dir.mkdir()
    waypoints = WaypointStorage(YamlBackend(str(wp_dir)))
    programs = ProgramStorage(YamlProgramBackend(str(pg_dir)))
    waypoints.save(WaypointData.from_pose("home", _wp_pose()), overwrite=True)
    waypoints.save(WaypointData.from_pose("B", _wp_pose()), overwrite=True)
    waypoints.save(WaypointData.from_pose("D", _wp_pose()), overwrite=True)
    pilz = _FakePilz()
    runner = ProgramRunner(
        node=MagicMock(),
        pilz_client=pilz,
        frame_resolver=_FakeResolver(),
        waypoint_storage=waypoints,
        program_storage=programs,
        default_vel_scale=0.1,
        default_acc_scale=0.1,
        workspace_check_fn=lambda pose: (False, "out_of_box"),
    )
    programs.save(build_pickplace_program("Q", "B", "D"), overwrite=False)
    result = runner.run("Q", repeat_count=1, cancel_check_fn=lambda: False)
    assert not result.success
    assert "workspace_violation" in result.message
    assert len(pilz.calls) == 0   # 첫 step부터 차단


# ── pose override (vision picking) ────────────────────────────────────

def test_source_pose_override_replaces_source_waypoint(tmp_path):
    """source_pose_override가 source step yaml load를 대체하는지 검증."""
    runner, pilz, waypoints, programs = _make_runner(tmp_path)
    programs.save(build_pickplace_program("Q", "B", "D"), overwrite=False)

    # 사용자 yaml에 저장된 B(400,0,200)와 다른 좌표를 override.
    override = _wp_pose(x_mm=500, y_mm=100, z_mm=250)
    result = runner.run(
        "Q", repeat_count=1, cancel_check_fn=lambda: False,
        source_pose_override=override,
    )
    assert result.success, result.message

    # pickplace template loop 8 step 중 source 관련은:
    #   PTP source approach (z+100), LIN source, LIN source approach (z+100).
    # 모두 override pose 기반(approach offset 적용 후) 인지 확인.
    pose_calls = [c for c in pilz.calls if c["kind"] == "pose"]
    src_pos = (override.position.x, override.position.y, override.position.z)

    # 첫 PTP source approach: x/y는 override, z는 override.z + 0.1.
    src_step1 = pose_calls[1]   # [0]은 setup PTP home
    assert (src_step1["pose"].position.x, src_step1["pose"].position.y) == src_pos[:2]
    assert abs(src_step1["pose"].position.z - (src_pos[2] + 0.1)) < 1e-9

    # LIN source (offset 없음).
    src_step2 = pose_calls[2]
    s2_pos = src_step2["pose"].position
    assert (s2_pos.x, s2_pos.y, s2_pos.z) == src_pos
    assert src_step2["motion"] == "LIN"


def test_target_pose_override_replaces_target_waypoint(tmp_path):
    """target_pose_override만 전달하면 target step만 override, source는 yaml 그대로."""
    runner, pilz, waypoints, programs = _make_runner(tmp_path)
    programs.save(build_pickplace_program("Q", "B", "D"), overwrite=False)

    override = _wp_pose(x_mm=100, y_mm=500, z_mm=180)
    result = runner.run(
        "Q", repeat_count=1, cancel_check_fn=lambda: False,
        target_pose_override=override,
    )
    assert result.success, result.message

    pose_calls = [c for c in pilz.calls if c["kind"] == "pose"]
    src_yaml = (0.4, 0.0, 0.2)  # B yaml: (400,0,200)mm

    # source 4개 step은 yaml B 좌표 기반이어야 함.
    assert (pose_calls[1]["pose"].position.x, pose_calls[1]["pose"].position.y) == src_yaml[:2]

    # target 관련 pose step (PTP approach, LIN, LIN approach)는 override 좌표.
    tgt_pos = (override.position.x, override.position.y, override.position.z)
    tgt_approach = pose_calls[4]   # PTP target approach
    assert (tgt_approach["pose"].position.x, tgt_approach["pose"].position.y) == tgt_pos[:2]
    assert abs(tgt_approach["pose"].position.z - (tgt_pos[2] + 0.1)) < 1e-9


def test_pose_override_skips_yaml_load(tmp_path):
    """override 사용 시 yaml load 자체를 건너뛰어 yaml 파일이 없어도 실행됨."""
    runner, pilz, _waypoints, programs = _make_runner(tmp_path)
    # 새 program: source/target은 yaml에 존재하지 않는 이름.
    program = build_pickplace_program("Z", "vision_src", "vision_tgt")
    programs.save(program, overwrite=False)
    # home은 default "home" — _make_runner가 저장해둠. setup/teardown용.

    src_override = _wp_pose(x_mm=450, y_mm=10, z_mm=100)
    tgt_override = _wp_pose(x_mm=200, y_mm=300, z_mm=80)
    result = runner.run(
        "Z", repeat_count=1, cancel_check_fn=lambda: False,
        source_pose_override=src_override,
        target_pose_override=tgt_override,
    )
    assert result.success, result.message
    # setup PTP home + 8 loop step 중 pose step + teardown PTP home = 총 8 pose call.
    # (action 2개는 fallback sleep으로 pose 안 만듦.)
    pose_calls = [c for c in pilz.calls if c["kind"] == "pose"]
    assert len(pose_calls) == 8


def test_reserved_vision_source_override_replaces_missing_waypoint(tmp_path):
    """source_waypoint='vision'은 override가 있으면 yaml 없이 source step에 적용."""
    runner, pilz, _waypoints, programs = _make_runner(tmp_path)
    programs.save(build_pickplace_program("Q", "vision", "D"), overwrite=False)

    override = _wp_pose(x_mm=500, y_mm=100, z_mm=120)
    result = runner.run(
        "Q", repeat_count=1, cancel_check_fn=lambda: False,
        source_pose_override=override,
    )
    assert result.success, result.message

    pose_calls = [c for c in pilz.calls if c["kind"] == "pose"]
    src_approach = pose_calls[1]
    assert src_approach["pose"].position.x == override.position.x
    assert src_approach["pose"].position.y == override.position.y
    assert abs(src_approach["pose"].position.z - (override.position.z + 0.1)) < 1e-9

    target_approach = pose_calls[4]
    assert target_approach["pose"].position.x == 0.0
    assert target_approach["pose"].position.y == 0.4


def test_pose_override_cleared_after_run(tmp_path):
    """Run 종료 후 _pose_override_map이 초기화되어 다음 run은 yaml 경로로 동작."""
    runner, pilz, _waypoints, programs = _make_runner(tmp_path)
    programs.save(build_pickplace_program("Q", "B", "D"), overwrite=False)

    override = _wp_pose(x_mm=999, y_mm=999, z_mm=999)
    runner.run(
        "Q", repeat_count=1, cancel_check_fn=lambda: False,
        source_pose_override=override,
    )
    assert runner._pose_override_map == {}   # finally가 초기화

    # 두 번째 run — override 없이. source step은 yaml B(0.4,0,0.2) 좌표여야.
    pilz.calls.clear()
    runner.run("Q", repeat_count=1, cancel_check_fn=lambda: False)
    pose_calls = [c for c in pilz.calls if c["kind"] == "pose"]
    src_step = pose_calls[1]
    assert abs(src_step["pose"].position.x - 0.4) < 1e-9
    assert abs(src_step["pose"].position.y - 0.0) < 1e-9


def test_pose_override_silent_skip_when_program_has_no_source_name(tmp_path):
    """program.source_waypoint가 None이면 override를 silent skip하고 crash 없이 yaml 경로 사용."""
    runner, pilz, waypoints, programs = _make_runner(tmp_path)
    # source_waypoint 메타 없는 program 직접 구성.
    custom = ProgramData(
        name="custom",
        default_vel_scale=0.3, default_acc_scale=0.3,
        setup_steps=[ProgramStep(type="waypoint", waypoint="home", motion="PTP")],
        loop_steps=[ProgramStep(type="waypoint", waypoint="B", motion="PTP")],
        teardown_steps=[ProgramStep(type="waypoint", waypoint="home", motion="PTP")],
        # source_waypoint=None, target_waypoint=None
    )
    programs.save(custom, overwrite=False)

    override = _wp_pose(x_mm=999, y_mm=999, z_mm=999)
    result = runner.run(
        "custom", repeat_count=1, cancel_check_fn=lambda: False,
        source_pose_override=override,
    )
    assert result.success, result.message
    # B step은 yaml load 경로를 탔는지 확인 (override 미적용 → x=0.4).
    pose_calls = [c for c in pilz.calls if c["kind"] == "pose"]
    b_step = pose_calls[1]
    assert abs(b_step["pose"].position.x - 0.4) < 1e-9
