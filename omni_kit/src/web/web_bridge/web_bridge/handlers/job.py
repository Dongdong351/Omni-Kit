"""JobHandler — JOB 도메인 cmd 처리 (cmd/run_program).

ROBOT-006 JOB 실행 매핑. 1차 MVP는 pickplace 패턴(source → target) 1개만 지원:
  - SaveProgram.srv: pickplace template 등록 (grip params, offset 포함)
  - RunProgram.srv: program 실행 + source/target pose runtime override

흐름:
  cmd/run_program 수신
    ↓
  JOB_STARTED publish (즉시, jobId echo)
    ↓
  SaveProgram (placeholder source/target waypoint + grip params + offset, overwrite=True)
    ↓
  RunProgram (program_name + repeat_count + source/target pose override)
    ↓
  JOB_COMPLETED (success) 또는 JOB_FAILED (BR-007 or RB-400)

설계 메모 (docs/web_mqtt_bridge.md §4.4b 참조):
- 1차 MVP는 PICK→PLACE 2-step 한정. 자유 step 시퀀스는 2차 MVP
- 중간 step별 STEP_STARTED는 1차 MVP 미발행 (motion_state로 간접 확인 가능)
- placeholder waypoint name "B"/"D"는 ext_control config/waypoints/에 등록된 이름 가정.
  yaml에 없으면 SaveProgram fail → JOB_FAILED RB-400으로 회신
"""
from __future__ import annotations

import time
from typing import List

from rclpy.callback_groups import CallbackGroup
from rclpy.node import Node

from geometry_msgs.msg import PoseStamped
from voice_robot_interfaces.srv import RunProgram, SaveProgram

from ..event_publisher import EventPublisher
from ..geometry import rpy_deg_to_quat
from ..state_cache import StateCache
from .base import BaseHandler


# placeholder waypoint name — ext_control config/waypoints/에 등록된 이름.
# RunProgram의 pose override가 적용되어 실제 좌표는 매번 다르지만, SaveProgram
# 호출 시점에 program의 source/target step 생성을 위해 name이 필요.
_PLACEHOLDER_SOURCE_WAYPOINT = "B"
_PLACEHOLDER_TARGET_WAYPOINT = "D"


class JobHandler(BaseHandler):
    @property
    def categories(self) -> List[str]:
        return ["run_program"]

    def __init__(
        self,
        node: Node,
        events: EventPublisher,
        state: StateCache,
        *,
        save_program_path: str,
        run_program_path: str,
        cbg: CallbackGroup,
    ):
        super().__init__(node, events, state)
        self._save_program_path = save_program_path
        self._run_program_path = run_program_path
        self._save_program_cli = node.create_client(
            SaveProgram, save_program_path, callback_group=cbg,
        )
        self._run_program_cli = node.create_client(
            RunProgram, run_program_path, callback_group=cbg,
        )

    def handle(self, category: str, payload: dict, correlation_id: str) -> None:
        if category != "run_program":
            self._node.get_logger().warn(f"JobHandler: unknown category {category}")
            return
        self._handle_run_program(payload, correlation_id)

    # ── cmd/run_program ──────────────────────────────────────────────

    def _handle_run_program(self, payload: dict, correlation_id: str) -> None:
        job_id = payload.get("jobId", "unknown")
        job_name = str(payload.get("jobName", ""))
        repeat_count = int(payload.get("repeatCount", 1))

        # JOB_STARTED 즉시 publish (web/backend가 실행 시작 인지)
        self._events.publish_event(
            {
                "eventType": "JOB_STARTED",
                "jobId": job_id,
                "jobName": job_name,
                "repeatCount": repeat_count,
            },
            correlation_id,
        )

        # 1. SaveProgram 가용성 확인.
        if not self._save_program_cli.service_is_ready():
            self._node.get_logger().warn(
                f"cmd/run_program: {self._save_program_path} unavailable"
            )
            self._events.publish_event(
                {
                    "eventType": "JOB_FAILED",
                    "result": "FAILURE",
                    "errorCode": "BR-007",
                    "jobId": job_id,
                    "message": "save_program_service_unavailable",
                },
                correlation_id,
            )
            return

        # unique program name — overwrite=True이지만 동시 실행 충돌 회피.
        program_name = f"web_{job_id}_{int(time.monotonic() * 1000)}"

        save_req = SaveProgram.Request()
        save_req.name = program_name
        save_req.source_waypoint = _PLACEHOLDER_SOURCE_WAYPOINT
        save_req.target_waypoint = _PLACEHOLDER_TARGET_WAYPOINT
        save_req.approach_offset_z_mm = float(payload.get("approachOffsetZ", 100.0))
        save_req.home_waypoint = str(payload.get("homeName", "home"))
        save_req.default_vel_scale = float(payload.get("speed", 0.3))
        save_req.default_acc_scale = float(payload.get("acceleration", 0.3))
        save_req.grip_width_mm = float(payload.get("gripWidth", 37.5))
        save_req.release_width_mm = float(payload.get("releaseWidth", 55.0))
        save_req.grip_force_n = float(payload.get("gripForce", 40.0))
        save_req.overwrite = True

        save_fut = self._save_program_cli.call_async(save_req)
        save_fut.add_done_callback(
            lambda f: self._on_save_done(f, payload, correlation_id, program_name, job_id, repeat_count)
        )

        self._node.get_logger().info(
            f"cmd/run_program → SaveProgram name={program_name!r} "
            f"jobId={job_id} repeat={repeat_count}"
        )

    def _on_save_done(self, f, payload, correlation_id, program_name, job_id, repeat_count):
        try:
            resp = f.result()
            success = bool(getattr(resp, "success", False)) if resp else False
            message = str(getattr(resp, "message", "")) if resp else ""
        except Exception as exc:  # pylint: disable=broad-except
            self._node.get_logger().error(f"SaveProgram call failed: {exc}")
            success = False
            message = str(exc)

        if not success:
            self._events.publish_event(
                {
                    "eventType": "JOB_FAILED",
                    "result": "FAILURE",
                    "errorCode": "RB-400",
                    "jobId": job_id,
                    "message": f"save_program: {message}",
                },
                correlation_id,
            )
            return

        # 2. RunProgram 호출.
        if not self._run_program_cli.service_is_ready():
            self._node.get_logger().warn(
                f"cmd/run_program: {self._run_program_path} unavailable"
            )
            self._events.publish_event(
                {
                    "eventType": "JOB_FAILED",
                    "result": "FAILURE",
                    "errorCode": "BR-007",
                    "jobId": job_id,
                    "message": "run_program_service_unavailable",
                },
                correlation_id,
            )
            return

        run_req = RunProgram.Request()
        run_req.program_name = program_name
        run_req.repeat_count = int(repeat_count)
        # vel/acc는 SaveProgram의 default 사용 (0=program default).
        run_req.vel_scale_override = 0.0
        run_req.acc_scale_override = 0.0
        # pose override — frame_id="base_link" 채우면 override 활성.
        run_req.source_pose_override = self._build_pose_stamped(payload.get("source", {}))
        run_req.target_pose_override = self._build_pose_stamped(payload.get("target", {}))

        run_fut = self._run_program_cli.call_async(run_req)
        run_fut.add_done_callback(
            lambda rf: self._on_run_done(rf, correlation_id, job_id)
        )

    def _on_run_done(self, f, correlation_id, job_id):
        try:
            resp = f.result()
            success = bool(getattr(resp, "success", False)) if resp else False
            message = str(getattr(resp, "message", "")) if resp else ""
            steps_executed = int(getattr(resp, "steps_executed", 0)) if resp else 0
        except Exception as exc:  # pylint: disable=broad-except
            self._node.get_logger().error(f"RunProgram call failed: {exc}")
            success = False
            message = str(exc)
            steps_executed = 0

        if success:
            self._events.publish_event(
                {
                    "eventType": "JOB_COMPLETED",
                    "result": "SUCCESS",
                    "jobId": job_id,
                    "stepsExecuted": steps_executed,
                    "message": message,
                },
                correlation_id,
            )
        else:
            self._events.publish_event(
                {
                    "eventType": "JOB_FAILED",
                    "result": "FAILURE",
                    "errorCode": "RB-400",
                    "jobId": job_id,
                    "stepsExecuted": steps_executed,
                    "message": message,
                },
                correlation_id,
            )

    # ── helpers ──────────────────────────────────────────────────────

    def _build_pose_stamped(self, pose_dict: dict) -> PoseStamped:
        """payload pose dict → PoseStamped (m, quaternion).

        payload: {posX, posY, posZ, rotX, rotY, rotZ} (mm, deg)
          좌표는 base (URScript/펜던트) 기준 — spec §4.7 `cmd/run_program`.
          evt/status currentPos와 동일 frame.
        PoseStamped: position in m, orientation as quaternion.

        Override 활성 조건:
          - pose_dict가 비어있지 않으면 frame_id="base" → ext_control의
            transform_to_base_frame이 base→base_link (Z축 180° 회전) 변환 후
            override로 인식
          - pose_dict가 빈 dict이면 frame_id="" → override 비활성 → ext_control이
            yaml waypoint 그대로 사용 (fallback)

        과거(~2026-05-18 단발 fix 전)에는 frame_id="base_link"로 박았는데
        좌표는 base 기준이라 ext_control transform_to_base_frame이 noop으로 빠져
        변환 누락 → robot이 X·Y 부호 반전된 위치로 plan되어 ISSUE-3 발현.
        """
        ps = PoseStamped()
        if not pose_dict:
            # override 미지정 — ext_control이 yaml waypoint 사용
            ps.header.frame_id = ""
            return ps
        ps.header.frame_id = "base"
        ps.pose.position.x = float(pose_dict.get("posX", 0.0)) / 1000.0
        ps.pose.position.y = float(pose_dict.get("posY", 0.0)) / 1000.0
        ps.pose.position.z = float(pose_dict.get("posZ", 0.0)) / 1000.0
        qx, qy, qz, qw = rpy_deg_to_quat(
            float(pose_dict.get("rotX", 0.0)),
            float(pose_dict.get("rotY", 0.0)),
            float(pose_dict.get("rotZ", 0.0)),
        )
        ps.pose.orientation.x = qx
        ps.pose.orientation.y = qy
        ps.pose.orientation.z = qz
        ps.pose.orientation.w = qw
        return ps
