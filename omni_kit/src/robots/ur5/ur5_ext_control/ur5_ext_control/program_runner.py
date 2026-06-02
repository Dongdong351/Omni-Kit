"""ProgramRunner — pickplace 패턴 program 자동 생성 / 저장 / 실행.

사용자 의도: save_program(name, source, target) 한 번 호출 → pickplace template
자동 생성 → yaml로 저장. 이후 run_program(name, repeat_count)로 재실행.

Program 구조 (schema_version=2):

    setup_steps    한 번 실행      (예: PTP to home)
    loop_steps     repeat_count 회 (pickplace 8-step unit)
    teardown_steps 한 번 실행      (예: PTP to home)

pickplace template (build_pickplace_program):

    setup:    PTP to home
    loop:     1. PTP source approach (base_link z+offset)
              2. action gripper_open  (release_width — pre-pickup reset, 충돌 방지)
              3. LIN source           (하강)
              4. action gripper_close
              5. LIN source approach  (상승)
              6. PTP target approach
              7. LIN target           (하강)
              8. action gripper_open
              9. LIN target approach  (상승)
    teardown: PTP to home

step 2 gripper_open 추가 이유 (2026-05-08): 초기 gripper 상태가 close거나 다른
width로 open인 경우 LIN 하강 시 작업물과 충돌. 매 loop iteration 시작 시
release_width로 reset해 안전.

approach_offset_z_mm은 step에 명시된 값(>0)만 적용. 음수도 가능 (z- 방향 approach,
드물지만 부착물에 따라). 0이면 offset 미적용.

action step (v2 partial wire):
  gripper_open / gripper_close → voice_robot_interfaces/SetGripper service 호출.
  service unavailable이면 soft fallback (warning + placeholder sleep) — OnRobot
  driver 미실행 환경에서도 program runner 검증 가능. 사용자가 OnRobot driver
  띄우면 자동으로 wire.
실패 시 즉시 abort. cancel은 step 사이 + gripper 호출 polling 안에서.
"""

from __future__ import annotations

import os
import tempfile
import time
from abc import ABC, abstractmethod
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional

import yaml
from geometry_msgs.msg import Pose

from .waypoint_storage import validate_name, WaypointStorage


SCHEMA_VERSION = 2
GRIPPER_FALLBACK_SLEEP_SEC = 0.5  # SetGripper service unavailable 시 fallback dwell.
DEFAULT_APPROACH_OFFSET_Z_MM = 100.0
DEFAULT_HOME_WAYPOINT = "home"
# pickplace template gripper default. SaveProgram에 0 주면 이 값 사용.
DEFAULT_GRIP_WIDTH_MM = 37.5
DEFAULT_RELEASE_WIDTH_MM = 55.0
DEFAULT_GRIP_FORCE_N = 40.0

# program yaml의 action 이름 → SetGripper.srv의 action 필드 값 매핑.
# OnRobot 등 외부 driver가 'open'/'close' 표준값을 받음 가정.
DEFAULT_GRIPPER_ACTION_MAP = {
    "gripper_open": "open",
    "gripper_close": "close",
}


@dataclass
class ProgramStep:
    """단일 step. type='waypoint' | 'action'."""

    type: str
    waypoint: Optional[str] = None
    motion: str = "PTP"
    vel_scale: Optional[float] = None
    acc_scale: Optional[float] = None
    approach_offset_z_mm: Optional[float] = None
    action: Optional[str] = None
    width_mm: Optional[float] = None
    force_n: Optional[float] = None

    @classmethod
    def from_dict(cls, d: dict) -> "ProgramStep":
        if "waypoint" in d:
            return cls(
                type="waypoint",
                waypoint=str(d["waypoint"]),
                motion=str(d.get("motion", "PTP")).upper(),
                vel_scale=float(d["vel_scale"]) if "vel_scale" in d else None,
                acc_scale=float(d["acc_scale"]) if "acc_scale" in d else None,
                approach_offset_z_mm=(
                    float(d["approach_offset_z_mm"])
                    if "approach_offset_z_mm" in d else None
                ),
            )
        if "action" in d:
            return cls(
                type="action",
                action=str(d["action"]),
                width_mm=float(d["width_mm"]) if "width_mm" in d else None,
                force_n=float(d["force_n"]) if "force_n" in d else None,
            )
        raise ValueError(f"step에 'waypoint' 또는 'action' 키 필요: {d}")

    def to_dict(self) -> dict:
        if self.type == "waypoint":
            d: dict = {"waypoint": self.waypoint, "motion": self.motion}
            if self.vel_scale is not None:
                d["vel_scale"] = self.vel_scale
            if self.acc_scale is not None:
                d["acc_scale"] = self.acc_scale
            if self.approach_offset_z_mm is not None:
                d["approach_offset_z_mm"] = self.approach_offset_z_mm
            return d
        if self.type == "action":
            d = {"action": self.action}
            if self.width_mm is not None:
                d["width_mm"] = self.width_mm
            if self.force_n is not None:
                d["force_n"] = self.force_n
            return d
        raise ValueError(f"unknown step type: {self.type!r}")


@dataclass
class ProgramData:
    """schema v2 — setup/loop/teardown 분리.

    setup_steps와 teardown_steps는 한 번씩만 실행.
    loop_steps는 repeat_count 만큼 반복.
    """

    name: str
    description: str = ""
    default_vel_scale: float = 0.1
    default_acc_scale: float = 0.1
    setup_steps: List[ProgramStep] = field(default_factory=list)
    loop_steps: List[ProgramStep] = field(default_factory=list)
    teardown_steps: List[ProgramStep] = field(default_factory=list)
    # template 정보 (재실행/디버깅용 메타). 자동 생성 program에 채움.
    source_waypoint: Optional[str] = None
    target_waypoint: Optional[str] = None
    approach_offset_z_mm: Optional[float] = None
    home_waypoint: Optional[str] = None

    @classmethod
    def from_dict(cls, d: dict) -> "ProgramData":
        version = int(d.get("schema_version", SCHEMA_VERSION))
        if version != SCHEMA_VERSION:
            raise ValueError(
                f"unsupported schema_version {version} (expected {SCHEMA_VERSION})"
            )
        setup = [ProgramStep.from_dict(s) for s in d.get("setup_steps", [])]
        loop = [ProgramStep.from_dict(s) for s in d.get("loop_steps", [])]
        teardown = [ProgramStep.from_dict(s) for s in d.get("teardown_steps", [])]
        return cls(
            name=str(d["name"]),
            description=str(d.get("description", "")),
            default_vel_scale=float(d.get("default_vel_scale", 0.1)),
            default_acc_scale=float(d.get("default_acc_scale", 0.1)),
            setup_steps=setup,
            loop_steps=loop,
            teardown_steps=teardown,
            source_waypoint=d.get("source_waypoint"),
            target_waypoint=d.get("target_waypoint"),
            approach_offset_z_mm=(
                float(d["approach_offset_z_mm"])
                if "approach_offset_z_mm" in d else None
            ),
            home_waypoint=d.get("home_waypoint"),
        )

    def to_dict(self) -> dict:
        d: dict = {
            "schema_version": SCHEMA_VERSION,
            "name": self.name,
            "description": self.description,
            "default_vel_scale": self.default_vel_scale,
            "default_acc_scale": self.default_acc_scale,
            "setup_steps": [s.to_dict() for s in self.setup_steps],
            "loop_steps": [s.to_dict() for s in self.loop_steps],
            "teardown_steps": [s.to_dict() for s in self.teardown_steps],
        }
        if self.source_waypoint is not None:
            d["source_waypoint"] = self.source_waypoint
        if self.target_waypoint is not None:
            d["target_waypoint"] = self.target_waypoint
        if self.approach_offset_z_mm is not None:
            d["approach_offset_z_mm"] = self.approach_offset_z_mm
        if self.home_waypoint is not None:
            d["home_waypoint"] = self.home_waypoint
        return d


def build_pickplace_program(
    name: str,
    source_waypoint: str,
    target_waypoint: str,
    approach_offset_z_mm: float = DEFAULT_APPROACH_OFFSET_Z_MM,
    home_waypoint: str = DEFAULT_HOME_WAYPOINT,
    default_vel_scale: float = 0.3,
    default_acc_scale: float = 0.3,
    grip_width_mm: float = DEFAULT_GRIP_WIDTH_MM,
    release_width_mm: float = DEFAULT_RELEASE_WIDTH_MM,
    grip_force_n: float = DEFAULT_GRIP_FORCE_N,
) -> ProgramData:
    """pickplace 표준 패턴 program 자동 생성.

    setup:    PTP to home
    loop:     8 step (source approach → src → grip → src approach →
                       target approach → tgt → place → tgt approach)
    teardown: PTP to home
    """
    if approach_offset_z_mm == 0.0:
        approach_offset_z_mm = DEFAULT_APPROACH_OFFSET_Z_MM
    if not home_waypoint:
        home_waypoint = DEFAULT_HOME_WAYPOINT
    if grip_width_mm <= 0.0:
        grip_width_mm = DEFAULT_GRIP_WIDTH_MM
    if release_width_mm <= 0.0:
        release_width_mm = DEFAULT_RELEASE_WIDTH_MM
    if grip_force_n <= 0.0:
        grip_force_n = DEFAULT_GRIP_FORCE_N

    home_step = ProgramStep(type="waypoint", waypoint=home_waypoint, motion="PTP")
    loop_steps = [
        # source pickup
        ProgramStep(
            type="waypoint", waypoint=source_waypoint, motion="PTP",
            approach_offset_z_mm=approach_offset_z_mm,
        ),
        # 매 loop 시작 시 gripper를 release_width로 reset — 초기 상태가 close거나
        # 다른 width로 열려있으면 LIN 하강 시 작업물과 충돌. 안전 reset.
        ProgramStep(
            type="action", action="gripper_open",
            width_mm=release_width_mm, force_n=grip_force_n,
        ),
        ProgramStep(type="waypoint", waypoint=source_waypoint, motion="LIN"),
        ProgramStep(
            type="action", action="gripper_close",
            width_mm=grip_width_mm, force_n=grip_force_n,
        ),
        ProgramStep(
            type="waypoint", waypoint=source_waypoint, motion="LIN",
            approach_offset_z_mm=approach_offset_z_mm,
        ),
        # target place
        ProgramStep(
            type="waypoint", waypoint=target_waypoint, motion="PTP",
            approach_offset_z_mm=approach_offset_z_mm,
        ),
        ProgramStep(type="waypoint", waypoint=target_waypoint, motion="LIN"),
        ProgramStep(
            type="action", action="gripper_open",
            width_mm=release_width_mm, force_n=grip_force_n,
        ),
        ProgramStep(
            type="waypoint", waypoint=target_waypoint, motion="LIN",
            approach_offset_z_mm=approach_offset_z_mm,
        ),
    ]
    return ProgramData(
        name=name,
        description=(
            f"pickplace {source_waypoint} -> {target_waypoint} "
            f"(grip_w={grip_width_mm}mm release_w={release_width_mm}mm "
            f"force={grip_force_n}N)"
        ),
        default_vel_scale=default_vel_scale,
        default_acc_scale=default_acc_scale,
        setup_steps=[home_step],
        loop_steps=loop_steps,
        teardown_steps=[home_step],
        source_waypoint=source_waypoint,
        target_waypoint=target_waypoint,
        approach_offset_z_mm=approach_offset_z_mm,
        home_waypoint=home_waypoint,
    )


class ProgramBackend(ABC):
    @abstractmethod
    def save(self, data: ProgramData, overwrite: bool) -> None: ...

    @abstractmethod
    def load(self, name: str) -> ProgramData: ...

    @abstractmethod
    def list_names(self) -> List[str]: ...

    @abstractmethod
    def exists(self, name: str) -> bool: ...


class YamlProgramBackend(ProgramBackend):
    def __init__(self, directory: str) -> None:
        self._dir = os.path.abspath(os.path.expanduser(directory))
        os.makedirs(self._dir, exist_ok=True)
        if not os.access(self._dir, os.W_OK):
            raise PermissionError(f"programs directory not writable: {self._dir}")

    @property
    def directory(self) -> str:
        return self._dir

    def _path(self, name: str) -> str:
        validate_name(name)
        return os.path.join(self._dir, f"{name}.yaml")

    def exists(self, name: str) -> bool:
        return os.path.isfile(self._path(name))

    def save(self, data: ProgramData, overwrite: bool) -> None:
        path = self._path(data.name)
        if os.path.exists(path) and not overwrite:
            raise FileExistsError(f"program {data.name!r} exists (overwrite=False)")
        fd, tmp = tempfile.mkstemp(prefix=f".{data.name}.", suffix=".yaml.tmp", dir=self._dir)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                yaml.safe_dump(data.to_dict(), f, sort_keys=False, allow_unicode=True)
            os.replace(tmp, path)
        except Exception:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    def load(self, name: str) -> ProgramData:
        path = self._path(name)
        if not os.path.isfile(path):
            raise FileNotFoundError(f"program {name!r} not found at {path}")
        with open(path, "r", encoding="utf-8") as f:
            d = yaml.safe_load(f)
        if not isinstance(d, dict):
            raise ValueError(f"program {name!r} yaml is not a mapping")
        d.setdefault("name", name)
        return ProgramData.from_dict(d)

    def list_names(self) -> List[str]:
        try:
            entries = os.listdir(self._dir)
        except FileNotFoundError:
            return []
        return sorted(
            os.path.splitext(e)[0]
            for e in entries
            if e.endswith(".yaml") and not e.startswith(".")
        )


class ProgramStorage:
    """node에서 사용하는 facade. validate_name + backend dispatch."""

    def __init__(self, backend: ProgramBackend) -> None:
        self._backend = backend

    def save(self, data: ProgramData, overwrite: bool) -> None:
        validate_name(data.name)
        self._backend.save(data, overwrite)

    def load(self, name: str) -> ProgramData:
        validate_name(name)
        return self._backend.load(name)

    def list_names(self) -> List[str]:
        return self._backend.list_names()

    def exists(self, name: str) -> bool:
        validate_name(name)
        return self._backend.exists(name)


@dataclass
class RunResult:
    success: bool
    message: str
    steps_executed: int


class ProgramRunner:
    """schema v2 program 실행. setup → loop × repeat → teardown."""

    def __init__(
        self,
        node,
        pilz_client,
        frame_resolver,
        waypoint_storage: WaypointStorage,
        program_storage: ProgramStorage,
        default_vel_scale: float,
        default_acc_scale: float,
        workspace_check_fn: Callable[[Pose], "tuple[bool, str]"],
        gripper_client=None,
        gripper_request_factory=None,
        gripper_call_timeout_sec: float = 8.0,
    ) -> None:
        self._node = node
        self._pilz = pilz_client
        self._resolver = frame_resolver
        self._waypoints = waypoint_storage
        self._programs = program_storage
        self._default_vel = float(default_vel_scale)
        self._default_acc = float(default_acc_scale)
        self._check_workspace = workspace_check_fn
        # SetGripper service client. None이면 항상 fallback. unavailable 시 fallback.
        self._gripper_cli = gripper_client
        # SetGripper.Request() factory — 테스트에서 Mock 주입 가능.
        self._gripper_request_factory = gripper_request_factory
        self._gripper_timeout = float(gripper_call_timeout_sec)
        self._gripper_action_map = DEFAULT_GRIPPER_ACTION_MAP
        # run-scoped override (motion_cbg가 직렬화하므로 race 없음).
        self._vel_override: Optional[float] = None
        self._acc_override: Optional[float] = None
        # name → base_link TCP frame Pose. _run_waypoint_step에서 yaml load 대신 사용.
        # vision picking에서 program의 source_waypoint / target_waypoint를 매번 다른
        # 좌표로 실행하려고 도입. yaml은 dirty해지지 않음.
        self._pose_override_map: Dict[str, Pose] = {}
        self._cancel_check_fn: Optional[Callable[[], bool]] = None

    def run(
        self,
        program_name: str,
        repeat_count: int,
        cancel_check_fn: Callable[[], bool],
        vel_scale_override: float = 0.0,
        acc_scale_override: float = 0.0,
        source_pose_override: Optional[Pose] = None,
        target_pose_override: Optional[Pose] = None,
    ) -> RunResult:
        try:
            program = self._programs.load(program_name)
        except (ValueError, FileNotFoundError) as exc:
            return RunResult(False, f"load_failed: {exc}", 0)

        if repeat_count <= 0:
            repeat_count = 1

        # 0이면 None (program default 사용). 양수면 override.
        self._vel_override = vel_scale_override if vel_scale_override > 0 else None
        self._acc_override = acc_scale_override if acc_scale_override > 0 else None

        # Pose override 매핑 — program의 source/target waypoint 이름을 key로.
        # program이 source/target 이름을 안 갖고 있으면 (사용자 정의 yaml 등) silent skip.
        self._pose_override_map = {}
        if source_pose_override is not None and program.source_waypoint:
            self._pose_override_map[program.source_waypoint] = source_pose_override
        if target_pose_override is not None and program.target_waypoint:
            self._pose_override_map[program.target_waypoint] = target_pose_override
        self._cancel_check_fn = cancel_check_fn

        executed = 0
        self._node.get_logger().info(
            f"run_program({program.name!r}) repeat={repeat_count} "
            f"setup={len(program.setup_steps)} loop={len(program.loop_steps)} "
            f"teardown={len(program.teardown_steps)} "
            f"vel_override={self._vel_override} acc_override={self._acc_override} "
            f"pose_overrides={list(self._pose_override_map.keys())}"
        )

        try:
            # Setup (한 번만).
            ok, msg, executed = self._run_phase(
                "setup", program.setup_steps, program, cancel_check_fn, executed,
            )
            if not ok:
                return RunResult(False, msg, executed)

            # Loop × repeat_count.
            for iteration in range(repeat_count):
                ok, msg, executed = self._run_phase(
                    f"loop[{iteration}]", program.loop_steps, program, cancel_check_fn, executed,
                )
                if not ok:
                    return RunResult(False, msg, executed)

            # Teardown (한 번만).
            ok, msg, executed = self._run_phase(
                "teardown", program.teardown_steps, program, cancel_check_fn, executed,
            )
            if not ok:
                return RunResult(False, msg, executed)

            return RunResult(True, f"completed {executed} steps", executed)
        finally:
            self._vel_override = None
            self._acc_override = None
            self._pose_override_map = {}
            self._cancel_check_fn = None

    def _run_phase(
        self, label: str, steps: List[ProgramStep], program: ProgramData,
        cancel_check_fn: Callable[[], bool], executed: int,
    ) -> "tuple[bool, str, int]":
        for idx, step in enumerate(steps):
            if cancel_check_fn():
                return False, f"cancelled at {label} step={idx}", executed
            ok, msg = self._run_step(step, program)
            if not ok:
                return False, f"step_failed {label} step={idx} ({step.type}): {msg}", executed
            executed += 1
        return True, "ok", executed

    # ── internals ─────────────────────────────────────────────────────

    def _run_step(self, step: ProgramStep, program: ProgramData) -> "tuple[bool, str]":
        if step.type == "waypoint":
            return self._run_waypoint_step(step, program)
        if step.type == "action":
            return self._run_action_step(step)
        return False, f"unknown step type: {step.type!r}"

    def _run_waypoint_step(
        self, step: ProgramStep, program: ProgramData
    ) -> "tuple[bool, str]":
        if not step.waypoint:
            return False, "waypoint name missing"
        if step.motion not in ("PTP", "LIN"):
            return False, f"motion {step.motion!r} not in ('PTP','LIN')"

        # 우선순위: step → run override → program default → 노드 default.
        if step.vel_scale is not None:
            vel = step.vel_scale
        elif self._vel_override is not None:
            vel = self._vel_override
        else:
            vel = program.default_vel_scale
        if step.acc_scale is not None:
            acc = step.acc_scale
        elif self._acc_override is not None:
            acc = self._acc_override
        else:
            acc = program.default_acc_scale
        if vel <= 0.0:
            vel = self._default_vel
        if acc <= 0.0:
            acc = self._default_acc

        # Pose override (vision 통합) 우선 — yaml load skip. saved_joints 없으므로
        # 항상 pose 경로 + approach_offset 적용. workspace check도 동일.
        if step.waypoint in self._pose_override_map:
            tcp_pose = deepcopy(self._pose_override_map[step.waypoint])
            if step.approach_offset_z_mm:
                tcp_pose = self._apply_z_offset(tcp_pose, step.approach_offset_z_mm)

            ok_ws, ws_msg = self._check_workspace(tcp_pose)
            if not ok_ws:
                return False, f"workspace_violation: {ws_msg}"

            tool0_pose = self._resolver.base_pose_to_tool0(tcp_pose)
            result = self._pilz.plan_and_execute(
                target_pose=tool0_pose,
                motion_type=step.motion,
                vel_scale=vel,
                acc_scale=acc,
                dry_run=False,
            )
            if not result.success:
                return False, f"pilz: {result.message}"
            return True, "ok(override)"

        try:
            wp = self._waypoints.load(step.waypoint)
        except (ValueError, FileNotFoundError) as exc:
            return False, f"waypoint_load_failed: {exc}"

        # Joint PTP 우선 분기 — IK 우회로 singularity 자세도 안전 도달.
        # 조건: PTP + saved_joints_deg 있음 + approach_offset 없음.
        # approach offset은 saved_joints에 반영 안 되므로 pose 경로.
        # LIN은 cartesian 본질이라 항상 pose 경로.
        use_joint_goal = (
            step.motion == "PTP"
            and bool(wp.saved_joints_deg)
            and len(wp.saved_joints_deg) == 6
            and not step.approach_offset_z_mm
        )
        if use_joint_goal:
            from .units import deg_to_rad
            joints_rad = [deg_to_rad(d) for d in wp.saved_joints_deg]
            # workspace 검증 skip — saved_joints는 robot이 freedrive로 실제 도달한
            # 자세라 workspace 안 보장됨 (capture 시점 정책 기준).
            result = self._pilz.plan_and_execute_joint(
                target_joints=joints_rad,
                vel_scale=vel,
                acc_scale=acc,
                dry_run=False,
            )
            if not result.success:
                return False, f"pilz_joint: {result.message}"
            return True, "ok(joint)"

        # Pose 경로 (LIN, 또는 saved_joints 없음, 또는 approach offset 적용 step).
        tcp_pose = wp.to_pose()
        if step.approach_offset_z_mm:
            tcp_pose = self._apply_z_offset(tcp_pose, step.approach_offset_z_mm)

        ok_ws, ws_msg = self._check_workspace(tcp_pose)
        if not ok_ws:
            return False, f"workspace_violation: {ws_msg}"

        tool0_pose = self._resolver.base_pose_to_tool0(tcp_pose)
        result = self._pilz.plan_and_execute(
            target_pose=tool0_pose,
            motion_type=step.motion,
            vel_scale=vel,
            acc_scale=acc,
            dry_run=False,
        )
        if not result.success:
            return False, f"pilz: {result.message}"
        return True, "ok(pose)"

    def _run_action_step(self, step: ProgramStep) -> "tuple[bool, str]":
        if step.action not in self._gripper_action_map:
            return False, f"unknown action: {step.action!r}"

        # service unavailable → soft fallback (warning + dwell). OnRobot driver
        # 미실행 환경에서도 program runner 검증 가능.
        if (
            self._gripper_cli is None
            or not self._gripper_cli.service_is_ready()
            or self._gripper_request_factory is None
        ):
            self._node.get_logger().warn(
                f"[gripper fallback] {step.action} (SetGripper service unavailable, "
                f"sleep {GRIPPER_FALLBACK_SLEEP_SEC}s)"
            )
            time.sleep(GRIPPER_FALLBACK_SLEEP_SEC)
            return True, "fallback_ok"

        # 실제 호출.
        req = self._gripper_request_factory()
        req.action = self._gripper_action_map[step.action]
        req.width_mm = float(step.width_mm) if step.width_mm is not None else 0.0
        req.force_n = float(step.force_n) if step.force_n is not None else 0.0

        fut = self._gripper_cli.call_async(req)
        deadline = time.monotonic() + self._gripper_timeout
        while not fut.done():
            if self._cancel_check_fn and self._cancel_check_fn():
                # service 자체는 cancel 안 됨 — 결과 무시하고 abort 처리.
                return False, "cancelled during gripper call"
            if time.monotonic() > deadline:
                return False, f"gripper_timeout({self._gripper_timeout}s)"
            time.sleep(0.05)
        resp = fut.result()
        if resp is None:
            return False, "gripper_no_response"
        if not resp.success:
            return False, f"gripper_fail: {resp.message}"
        self._node.get_logger().info(
            f"[gripper] {step.action} → action={req.action} width={req.width_mm} "
            f"force={req.force_n} success={resp.success} object={resp.object_detected} "
            f"msg={resp.message!r}"
        )
        return True, "gripper_ok"

    @staticmethod
    def _apply_z_offset(base_pose: Pose, offset_z_mm: float) -> Pose:
        """base_link 기준 z+ offset 적용. orientation 유지."""
        out = deepcopy(base_pose)
        out.position.z += float(offset_z_mm) / 1000.0
        return out
