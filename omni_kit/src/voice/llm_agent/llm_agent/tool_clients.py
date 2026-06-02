"""Tool clients — adapter layer between Anthropic tool_use blocks and the
actual ROS2 service / action calls (or, for now, a console mock).

Two implementations:

  RealToolClient  — TASK-1 진입: 손동완 ur5_ext_control srv/action layer를
                    LLM tool에 1:1 미러. docs/ur5_quickstart.md
                    §"인터페이스 요약 표"의 path / 타입이 SoT — 추측 금지.
                    Phase 1의 /ur5_command topic publish + slot_key_map 흐름은
                    본 마이그레이션에서 폐기.

  MockToolClient  — prints a `[MOCK]` line for each tool call and returns
                    canned successful results. Used for the Session 5 (b)
                    end-to-end demo; engaged by setting
                    LLM_AGENT_MOCK_DRIVER=true.
"""

from __future__ import annotations

import json
import logging
import os
import queue
import threading
import time
from typing import Any, Callable, Optional, Protocol

from rclpy.action import ActionClient
from std_srvs.srv import Trigger
from voice_robot_interfaces.action import MoveToPose
from voice_robot_interfaces.msg import SubjobStep
from voice_robot_interfaces.srv import (
    ComposeProgram,
    CorrectGraspWithVision,
    EmergencyStop,
    ListPrograms,
    ListWaypoints,
    MoveToWaypoint,
    RunProgram,
    SaveProgram,
    SaveWaypoint,
    SaveWaypointFromJoints,
    SelectVisionPickPose,
    SetFreedrive,
    SetGripper,
)

from .confirm_keyword import load_confirm_keywords
from .vision_block_mapping import save_program_vision_ref_error


log = logging.getLogger(__name__)


# 손동완 ur5_ext_control bringup이 노출하는 srv path — docs/ur5_quickstart.md
# §"인터페이스 요약 표"가 single source of truth. 추측 금지.
_SRV_PATHS: dict[str, str] = {
    "recover":          "/ur5/ext/recover",
    "emergency_stop":   "/ur5/ext/emergency_stop",
    "set_freedrive":    "/ur5/ext/set_freedrive",
    "save_waypoint":    "/ur5/ext/save_waypoint",
    "save_waypoint_from_joints": "/ur5/ext/save_waypoint_from_joints",
    "list_waypoints":   "/ur5/ext/list_waypoints",
    "move_to_waypoint": "/ur5/ext/move_to_waypoint",
    "save_program":     "/ur5/ext/save_program",
    "list_programs":    "/ur5/ext/list_programs",
    "run_program":      "/ur5/ext/run_program",
    "set_gripper":      "/ur5/set_gripper",
    "select_vision_block": "/vision/select_pick_pose",
    # TASK-2 신규 — 서버 측 구현 follow-up:
    "compose_program":  "/ur5/ext/compose_program",       # 손동완 영역
    "correct_grasp_with_vision": "/vision/correct_grasp",  # 김경한 영역
}
_SRV_TYPES: dict[str, Any] = {
    "recover":          Trigger,
    "emergency_stop":   EmergencyStop,
    "set_freedrive":    SetFreedrive,
    "save_waypoint":    SaveWaypoint,
    "save_waypoint_from_joints": SaveWaypointFromJoints,
    "list_waypoints":   ListWaypoints,
    "move_to_waypoint": MoveToWaypoint,
    "save_program":     SaveProgram,
    "list_programs":    ListPrograms,
    "run_program":      RunProgram,
    "set_gripper":      SetGripper,
    "select_vision_block": SelectVisionPickPose,
    # TASK-2 신규:
    "compose_program":  ComposeProgram,
    "correct_grasp_with_vision": CorrectGraspWithVision,
}
_MOVE_TO_POSE_ACTION_PATH: str = "/ur5/move_to_pose"


# v4 티칭 흐름 sub-job kind enum + relative_move direction enum.
# tool_schemas.py + tool_clients.py + (Phase 1.5+) compose_program 핸들러에서
# 동일 SoT로 사용. ssafy_기업_연계_프로젝트_기획.md SoT 정합.
_SUBJOB_KINDS: tuple[str, ...] = (
    "grasp",              # reference_waypoint 위에서 그리퍼 close
    "relative_move",      # tool frame 상대 변위 (direction + distance_cm)
    "vision_correct",     # D415 비전 좌표 보정 (reference_waypoint)
    "release",            # 안전 release (그리퍼 open)
    "move_to_waypoint",   # waypoint 이름 이동
)
_RELATIVE_MOVE_DIRECTIONS: tuple[str, ...] = (
    "up", "down",         # tool frame Z± (현재 TCP 기준 위/아래)
    "left", "right",      # tool frame X± (TCP 기준 좌/우)
    "forward", "back",    # tool frame Y± (TCP 기준 앞/뒤)
)
# relative_move LLM tool input(cm) → tool frame Vector3(mm). 핸들러에서 사용.
_RELATIVE_MOVE_DISTANCE_MAX_CM: float = 50.0   # 안전 한계 — 50cm

# relative_move direction → tool frame unit vector (× distance_mm).
# docs/ur5_quickstart.md SoT — "5cm 위로" → tool z+50 매핑 정합. 단 tool 자세에
# 따라 user "위로" 의도와 어긋날 수 있어, 어긋나면 사용자 발화 재확인 흐름.
_DIRECTION_TO_TOOL_VEC3: dict[str, tuple[float, float, float]] = {
    "up":      (0.0, 0.0, +1.0),   # tool +Z
    "down":    (0.0, 0.0, -1.0),   # tool -Z
    "right":   (+1.0, 0.0, 0.0),   # tool +X
    "left":    (-1.0, 0.0, 0.0),   # tool -X
    "forward": (0.0, +1.0, 0.0),   # tool +Y
    "back":    (0.0, -1.0, 0.0),   # tool -Y
}


class ToolClient(Protocol):
    """Each method takes the tool's input dict, returns a dict that becomes
    the `content` of the corresponding tool_result block back to the LLM."""

    def move_to_waypoint(self, args: dict[str, Any]) -> dict[str, Any]: ...
    def pick_and_place(self, args: dict[str, Any]) -> dict[str, Any]: ...
    def set_gripper(self, args: dict[str, Any]) -> dict[str, Any]: ...
    def save_waypoint(self, args: dict[str, Any]) -> dict[str, Any]: ...
    def save_waypoint_from_joints(self, args: dict[str, Any]) -> dict[str, Any]: ...
    def set_freedrive(self, args: dict[str, Any]) -> dict[str, Any]: ...
    def list_waypoints(self, args: dict[str, Any]) -> dict[str, Any]: ...
    def list_programs(self, args: dict[str, Any]) -> dict[str, Any]: ...
    def save_program(self, args: dict[str, Any]) -> dict[str, Any]: ...
    def run_program(self, args: dict[str, Any]) -> dict[str, Any]: ...
    def set_waypoint_alias(self, args: dict[str, Any]) -> dict[str, Any]: ...
    def define_subjob(self, args: dict[str, Any]) -> dict[str, Any]: ...
    def compose_program(self, args: dict[str, Any]) -> dict[str, Any]: ...
    def relative_move(self, args: dict[str, Any]) -> dict[str, Any]: ...
    def move_to_pose(self, args: dict[str, Any]) -> dict[str, Any]: ...
    def correct_grasp_with_vision(self, args: dict[str, Any]) -> dict[str, Any]: ...
    def select_vision_block(self, args: dict[str, Any]) -> dict[str, Any]: ...
    def confirm_with_user(self, args: dict[str, Any]) -> dict[str, Any]: ...
    def ask_clarification(self, args: dict[str, Any]) -> dict[str, Any]: ...
    def emergency_stop(self, args: dict[str, Any]) -> dict[str, Any]: ...
    def recover(self, args: dict[str, Any]) -> dict[str, Any]: ...
    def speak(self, args: dict[str, Any]) -> dict[str, Any]: ...


# Confirm 응답 키워드 — 자연 한국어 발화 매칭. 부분 문자열 (`kw in norm`)
# 매칭, no 우선 (RealToolClient.confirm_with_user에서 cancel을 yes 보다 먼저
# 검사 — "아니요 네" 같이 헷갈리는 발화에서 안전 측 선택).
#
# 시연 시나리오 v6 피드백 1 — voice.yaml에서 로드 + confirm_keyword.py
# FALLBACK 폴백. system_prompt v4 CONFIRM RESPONSES 박스에서 ambiguous
# 처리(yes / no 둘 다 매칭 안 됨, 예: "잘 모르겠어") → ask_clarification.
_CONFIRM_YES, _CONFIRM_NO = load_confirm_keywords()


class RealToolClient:
    """Real tool client — TASK-1 (ur5_ext_control srv migration).

    Wired publisher:
      tts_pub          → /tts/text (std_msgs/String) — speak / 친절 안내 발화

    Wired srv clients (TASK-1 — keys match `_SRV_PATHS`):
      recover, emergency_stop, set_freedrive, save_waypoint, list_waypoints,
      move_to_waypoint, save_program, list_programs, run_program, set_gripper

    Wired action client:
      move_to_pose     → /ur5/move_to_pose (TASK-2 relative_move 진입)

    Multi-turn confirm flow uses two callbacks injected by llm_agent_node:
      confirm_q        → queue.Queue receiving the next utterance text
                         (llm_agent_node routes /voice/transcript here while
                          confirm_pending is set)
      confirm_pending  → threading.Event toggled by this client around get()
    """

    def __init__(
        self,
        *,
        tts_pub: Optional[Any] = None,
        srv_clients: Optional[dict[str, Any]] = None,
        move_to_pose_action: Optional[Any] = None,
        confirm_q: Optional["queue.Queue[str]"] = None,
        confirm_pending: Optional[threading.Event] = None,
        spoken_q: Optional["queue.Queue[str]"] = None,
        conversation_cb: Optional[Callable[[str], None]] = None,
    ) -> None:
        self._tts_pub = tts_pub
        # 손동완 ur5_ext_control srv clients (TASK-1) — keys match `_SRV_PATHS`.
        # 빈 dict면 _call_sync가 graceful False+message로 처리.
        self._srv_clients: dict[str, Any] = dict(srv_clients) if srv_clients else {}
        # /ur5/move_to_pose action client (Pilz PTP/LIN) — TASK-2 relative_move
        # tool 활성.
        self._move_to_pose_action = move_to_pose_action
        # v4 티칭 흐름 state (TASK-2):
        # - alias_map[N] = waypoint_name — "A=1번이야" 매핑.
        # - subjobs[N] = {"kind": ..., "params": {...}} — 6 sub-job 정의.
        # 둘 다 노드 메모리 (재시작 시 reset). 시스템 프롬프트 CURRENT STATE에
        # llm_agent_node가 turn 시작 시 inject (commit 6).
        self._alias_map: dict[int, str] = {}
        self._subjobs: dict[int, dict[str, Any]] = {}
        self._confirm_q = confirm_q
        self._confirm_pending = confirm_pending
        # /tts/spoken queue — llm_agent_node forwards every tts_node spoken
        # echo here so confirm_with_user can wait until its prompt finished
        # speaking before starting the response timeout (P5 fix).
        self._spoken_q = spoken_q
        # 발화 문장을 web 대화창(evt/conversation assistant final)으로 forward
        # 하는 콜백 — _utter가 거치는 모든 TTS 발화에 적용 (web 대화창 = 발화
        # 문장). None이면 forward 안 함.
        self._conversation_cb = conversation_cb

    # ------------------------------------------------------------------
    def _call_sync(
        self,
        name: str,
        request: Any,
        *,
        timeout_s: float = 10.0,
        wait_s: float = 2.0,
    ) -> Optional[Any]:
        """Synchronous srv call from a non-executor thread (worker).

        Pattern: worker calls `client.call_async(req)`, then polls the
        future while the main thread's `rclpy.spin()` processes the
        response. Returns the response on success, or None on:
          - missing client (no node was passed to `make_tool_client`)
          - service unavailable within `wait_s`
          - response not received within `timeout_s`

        Each tool handler maps a None to its `{success: False, message: ...}`
        contract so the LLM gets actionable feedback instead of a crash.
        """
        client = self._srv_clients.get(name)
        if client is None:
            log.warning("RealToolClient._call_sync: no srv client wired for %r", name)
            return None
        if not client.wait_for_service(timeout_sec=wait_s):
            log.warning(
                "RealToolClient._call_sync: %r at %s not available within %.1fs",
                name, _SRV_PATHS.get(name, "?"), wait_s,
            )
            return None
        future = client.call_async(request)
        deadline = time.monotonic() + timeout_s
        while not future.done():
            if time.monotonic() >= deadline:
                log.warning(
                    "RealToolClient._call_sync: %r did not respond within %.1fs",
                    name, timeout_s,
                )
                return None
            time.sleep(0.02)
        return future.result()

    # ------------------------------------------------------------------
    def _wait_for_spoken(self, target: str, max_wait: float) -> bool:
        """Drain self._spoken_q until `target` arrives or max_wait elapses.

        Returns True if matched, False on timeout. Stale entries (echoes of
        earlier utterances) are silently dropped — confirm_with_user only
        cares about its own prompt finishing playback.
        """
        if self._spoken_q is None:
            return False
        import time
        deadline = time.monotonic() + max_wait
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                log.warning(
                    "confirm_with_user: tts_node did not echo %r within %.1fs "
                    "(starting response timeout anyway)", target, max_wait,
                )
                return False
            try:
                got = self._spoken_q.get(timeout=remaining)
            except queue.Empty:
                return False
            if got.strip() == target.strip():
                return True
            # otherwise: stale echo from a previous utterance, keep waiting

    # ------------------------------------------------------------------
    def _utter(self, text: str) -> None:
        """Best-effort TTS publish + web 대화창 forward. Silent (with log) if
        tts_pub missing."""
        if not text:
            return
        if self._tts_pub is None:
            log.warning("RealToolClient._utter: no tts_pub, dropping %r", text)
            return
        from std_msgs.msg import String
        self._tts_pub.publish(String(data=text))
        # 발화 문장을 web 대화창에 assistant final로 표시 (req②).
        if self._conversation_cb is not None:
            try:
                self._conversation_cb(text)
            except Exception as exc:
                log.warning(
                    "RealToolClient._utter: conversation_cb failed: %s", exc,
                )

    # ------------------------------------------------------------------
    def speak(self, args: dict[str, Any]) -> dict[str, Any]:
        text = (args.get("text") or "").strip()
        if not text:
            return {"spoken": False, "error": "empty text"}
        if self._tts_pub is None:
            raise NotImplementedError(
                "RealToolClient.speak: /tts/text publisher not wired."
            )
        self._utter(text)
        return {"spoken": True, "text": text}

    # ------------------------------------------------------------------
    def move_to_waypoint(self, args: dict[str, Any]) -> dict[str, Any]:
        name = (args.get("name") or "").strip()
        if not name:
            return {"success": False, "message": "name 필드가 비어있습니다."}
        req = MoveToWaypoint.Request()
        req.waypoint_name = name
        req.vel_scale = float(args.get("vel_scale", 0.3))
        req.acc_scale = float(args.get("acc_scale", 0.1))
        resp = self._call_sync("move_to_waypoint", req, timeout_s=60.0)
        if resp is None:
            return {
                "success": False,
                "message": "/ur5/ext/move_to_waypoint 호출 실패 (서비스 미연결 또는 타임아웃).",
            }
        return {"success": resp.success, "message": resp.message}

    def pick_and_place(self, args: dict[str, Any]) -> dict[str, Any]:
        source = (args.get("source") or "").strip()
        target = (args.get("target") or "").strip()
        if not source or not target:
            return {"success": False, "message": "source/target 필드가 비어있습니다."}
        if source == target:
            return {
                "success": False,
                "message": f"source와 target이 같음 ({source!r}) — pick_and_place 의미 없음.",
            }
        # A안 — Phase 1 시연 회귀 호환 흐름:
        # 1) /ur5/ext/save_program (pickplace template, overwrite=true)
        # 2) /ur5/ext/run_program (repeat=1)
        # 임시 program 이름 단일 — overwrite=true로 yaml 누적 회피.
        # v4 티칭 흐름의 본격 composite program은 TASK-2의 compose_program tool.
        PROG_NAME = "_voice_pp_tmp"
        save_req = SaveProgram.Request()
        save_req.name = PROG_NAME
        save_req.source_waypoint = source
        save_req.target_waypoint = target
        save_req.approach_offset_z_mm = 0.0   # srv default 50.0mm 사용
        save_req.home_waypoint = ""           # srv default "home" 사용
        save_req.default_vel_scale = 0.0      # 노드 default(0.1)
        save_req.default_acc_scale = 0.0
        save_req.grip_width_mm = 0.0          # template default(30mm)
        save_req.release_width_mm = 0.0       # template default(70mm)
        save_req.grip_force_n = 0.0           # template default(40N)
        save_req.overwrite = True
        save_resp = self._call_sync("save_program", save_req, timeout_s=10.0)
        if save_resp is None:
            return {
                "success": False,
                "message": "/ur5/ext/save_program 호출 실패 (pick_and_place 1단계).",
            }
        if not save_resp.success:
            return {
                "success": False,
                "message": f"save_program 거부: {save_resp.message}",
            }
        run_req = RunProgram.Request()
        run_req.program_name = PROG_NAME
        run_req.repeat_count = 1
        run_req.vel_scale_override = 0.0
        run_req.acc_scale_override = 0.0
        run_resp = self._call_sync("run_program", run_req, timeout_s=600.0)
        if run_resp is None:
            return {
                "success": False,
                "message": "/ur5/ext/run_program 호출 실패 (pick_and_place 2단계).",
            }
        return {
            "success": run_resp.success,
            "message": (
                f"pick_and_place {source} → {target} via {PROG_NAME}: "
                f"{run_resp.message} (steps={run_resp.steps_executed})"
            ),
        }

    def emergency_stop(self, args: dict[str, Any]) -> dict[str, Any]:
        # docs/ur5_quickstart.md SoT — graceful=false 기본 (즉시 정지:
        # urscript stopj + cancel + dashboard stop 3채널). "부드럽게 멈춰"
        # 발화에서만 graceful=true.
        req = EmergencyStop.Request()
        req.graceful = bool(args.get("graceful", False))
        req.source = "voice"
        resp = self._call_sync("emergency_stop", req, timeout_s=2.0, wait_s=0.5)
        if resp is None:
            self._utter(
                "긴급 정지 채널 호출에 실패했어요. 안전을 위해 펜던트의 "
                "빨간 버튼을 눌러주세요."
            )
            return {
                "success": False,
                "acknowledged": False,
                "message": "/ur5/ext/emergency_stop 호출 실패 — 펜던트 빨강 버튼 안내.",
            }
        return {
            "success": resp.acknowledged,
            "acknowledged": resp.acknowledged,
            "message": (
                f"emergency_stop dispatched (graceful={req.graceful})"
                if resp.acknowledged
                else "emergency_stop returned acknowledged=False"
            ),
        }

    def recover(self, args: dict[str, Any]) -> dict[str, Any]:
        # /ur5/ext/recover (Trigger) — 펜던트 ▶ 효과. estop / protective_stop
        # 후 또는 노드 시작 직후 1회. LLM tool로 노출 + LlmAgentNode init에서
        # 자동 1회 호출 (둘 다).
        # _wait_s는 내부 호출자(LlmAgentNode init auto-recover) 전용 — schema에
        # 노출되지 X 하므로 LLM은 무시.
        wait_s = float(args.get("_wait_s", 2.0))
        resp = self._call_sync("recover", Trigger.Request(), timeout_s=10.0, wait_s=wait_s)
        if resp is None:
            return {"success": False, "message": "/ur5/ext/recover 호출 실패."}
        return {"success": resp.success, "message": resp.message}

    # ------------------------------------------------------------------
    # 1:1 srv mirrors — TASK-1 commit 2.
    # ------------------------------------------------------------------
    def set_gripper(self, args: dict[str, Any]) -> dict[str, Any]:
        action = (args.get("action") or "").strip().lower()
        if action not in ("close", "open", "stop"):
            return {
                "success": False,
                "message": f"action은 close/open/stop 중 하나여야 합니다 (got {action!r}).",
            }
        req = SetGripper.Request()
        req.action = action
        req.width_mm = float(args.get("width_mm", 0.0))
        req.force_n = float(args.get("force_n", 0.0))
        resp = self._call_sync("set_gripper", req, timeout_s=10.0)
        if resp is None:
            return {"success": False, "message": "/ur5/set_gripper 호출 실패."}
        return {
            "success": resp.success,
            "object_detected": resp.object_detected,
            "message": resp.message,
        }

    def save_waypoint(self, args: dict[str, Any]) -> dict[str, Any]:
        name = (args.get("name") or "").strip()
        if not name:
            return {"success": False, "message": "name 필드가 비어있습니다."}
        req = SaveWaypoint.Request()
        req.name = name
        req.overwrite = bool(args.get("overwrite", True))
        if hasattr(req, "source"):
            req.source = str(args.get("source") or "").strip()
        elif str(args.get("source") or "").strip() not in ("", "tcp"):
            return {
                "success": False,
                "message": (
                    "SaveWaypoint.srv가 source 필드를 아직 지원하지 않습니다. "
                    "voice_robot_interfaces를 다시 빌드하세요."
                ),
            }
        resp = self._call_sync("save_waypoint", req, timeout_s=5.0)
        if resp is None:
            return {"success": False, "message": "/ur5/ext/save_waypoint 호출 실패."}
        p = resp.saved_pose
        return {
            "success": resp.success,
            "saved_pose": {
                "position":    {"x": p.position.x,    "y": p.position.y,    "z": p.position.z},
                "orientation": {"x": p.orientation.x, "y": p.orientation.y,
                                "z": p.orientation.z, "w": p.orientation.w},
            },
        }

    def save_waypoint_from_joints(self, args: dict[str, Any]) -> dict[str, Any]:
        # 손동완 SaveWaypointFromJoints srv (commit 365c352) — joint 6개 (deg)
        # → /compute_fk 가상 FK → tool0→TCP offset 178.9mm → workspace check →
        # yaml 저장. robot 안 움직임. D-13 정합 — 단위 변환 srv 측 한 곳에서.
        name = (args.get("name") or "").strip()
        if not name:
            return {"success": False, "message": "name 필드가 비어있습니다."}
        joints = args.get("joints_deg") or []
        if not isinstance(joints, (list, tuple)) or len(joints) != 6:
            return {
                "success": False,
                "message": (
                    f"joints_deg는 길이 6 리스트여야 합니다 "
                    f"(현재 {len(joints) if isinstance(joints, (list, tuple)) else type(joints).__name__})."
                ),
            }
        try:
            joints_f = [float(v) for v in joints]
        except (TypeError, ValueError):
            return {"success": False, "message": "joints_deg 값이 숫자가 아닙니다."}
        req = SaveWaypointFromJoints.Request()
        req.name = name
        req.joints_deg = joints_f
        req.overwrite = bool(args.get("overwrite", True))
        resp = self._call_sync("save_waypoint_from_joints", req, timeout_s=10.0)
        if resp is None:
            return {
                "success": False,
                "message": "/ur5/ext/save_waypoint_from_joints 호출 실패.",
            }
        p = resp.saved_pose
        return {
            "success": resp.success,
            "message": resp.message,
            "saved_pose": {
                "position":    {"x": p.position.x,    "y": p.position.y,    "z": p.position.z},
                "orientation": {"x": p.orientation.x, "y": p.orientation.y,
                                "z": p.orientation.z, "w": p.orientation.w},
            },
        }

    def set_freedrive(self, args: dict[str, Any]) -> dict[str, Any]:
        req = SetFreedrive.Request()
        req.enable = bool(args.get("enable", False))
        resp = self._call_sync("set_freedrive", req, timeout_s=5.0)
        if resp is None:
            return {"success": False, "message": "/ur5/ext/set_freedrive 호출 실패."}
        return {"success": resp.success}

    def run_program(self, args: dict[str, Any]) -> dict[str, Any]:
        name = (args.get("program_name") or "").strip()
        if not name:
            return {"success": False, "message": "program_name 필드가 비어있습니다."}
        req = RunProgram.Request()
        req.program_name = name
        req.repeat_count = int(args.get("repeat_count", 1))
        req.vel_scale_override = float(args.get("vel_scale_override", 0.0))
        req.acc_scale_override = float(args.get("acc_scale_override", 0.0))
        # repeat_count가 큰 경우 (시연 N회 반복) timeout이 부족할 수 있음 —
        # repeat_count × 60초 + 60s baseline 박음.
        timeout_s = max(60.0, 60.0 * max(1, req.repeat_count) + 60.0)
        resp = self._call_sync("run_program", req, timeout_s=timeout_s)
        if resp is None:
            return {"success": False, "message": "/ur5/ext/run_program 호출 실패."}
        return {
            "success": resp.success,
            "message": resp.message,
            "steps_executed": resp.steps_executed,
        }

    def list_programs(self, args: dict[str, Any]) -> dict[str, Any]:
        resp = self._call_sync("list_programs", ListPrograms.Request(), timeout_s=5.0)
        if resp is None:
            return {"names": [], "error": "/ur5/ext/list_programs 호출 실패."}
        return {"names": list(resp.names)}

    def save_program(self, args: dict[str, Any]) -> dict[str, Any]:
        # 시연 시나리오 v5 step 4 — pickplace template program 저장. yaml 저장
        # 자체는 모션 미발생이지만 추후 run_program 흐름의 입력이라 system_prompt
        # REQUIRED FLOW에 포함됨 (confirm_with_user 박은 후 호출).
        vision_ref_error = save_program_vision_ref_error(args)
        if vision_ref_error:
            return {"success": False, "message": vision_ref_error}

        name = (args.get("name") or "").strip()
        source = (args.get("source_waypoint") or "").strip()
        target = (args.get("target_waypoint") or "").strip()
        if not name:
            return {"success": False, "message": "name 필드가 비어있습니다."}
        if not source or not target:
            return {
                "success": False,
                "message": "source_waypoint / target_waypoint 필드가 비어있습니다.",
            }
        if source == target:
            return {
                "success": False,
                "message": f"source_waypoint와 target_waypoint가 같음 ({source!r}).",
            }
        req = SaveProgram.Request()
        req.name = name
        req.source_waypoint = source
        req.target_waypoint = target
        req.approach_offset_z_mm = float(args.get("approach_offset_z_mm", 0.0))
        req.home_waypoint = (args.get("home_waypoint") or "").strip()
        req.default_vel_scale = float(args.get("default_vel_scale", 0.0))
        req.default_acc_scale = float(args.get("default_acc_scale", 0.0))
        req.grip_width_mm = float(args.get("grip_width_mm", 0.0))
        req.release_width_mm = float(args.get("release_width_mm", 0.0))
        req.grip_force_n = float(args.get("grip_force_n", 0.0))
        req.overwrite = bool(args.get("overwrite", True))
        resp = self._call_sync("save_program", req, timeout_s=10.0)
        if resp is None:
            return {"success": False, "message": "/ur5/ext/save_program 호출 실패."}
        return {
            "success": resp.success,
            "message": resp.message,
        }

    # ------------------------------------------------------------------
    # v4 티칭 흐름 — state-only tools (TASK-2 commit 2).
    # ------------------------------------------------------------------
    def set_waypoint_alias(self, args: dict[str, Any]) -> dict[str, Any]:
        name = (args.get("waypoint_name") or "").strip()
        slot_raw = args.get("slot_number")
        if not name:
            return {"success": False, "message": "waypoint_name 필드가 비어있습니다."}
        try:
            slot = int(slot_raw)
        except (TypeError, ValueError):
            return {"success": False, "message": f"slot_number 정수 변환 실패: {slot_raw!r}"}
        if slot <= 0:
            return {"success": False, "message": f"slot_number는 양의 정수: {slot}"}
        self._alias_map[slot] = name
        return {
            "success": True,
            "message": f"alias 박음: {slot}번 → {name}",
            "alias_map": dict(self._alias_map),
        }

    def define_subjob(self, args: dict[str, Any]) -> dict[str, Any]:
        sjid_raw = args.get("subjob_id")
        kind = (args.get("kind") or "").strip()
        params = dict(args.get("params") or {})
        try:
            sjid = int(sjid_raw)
        except (TypeError, ValueError):
            return {"success": False, "message": f"subjob_id 정수 변환 실패: {sjid_raw!r}"}
        if sjid <= 0:
            return {"success": False, "message": f"subjob_id는 양의 정수: {sjid}"}
        if kind not in _SUBJOB_KINDS:
            return {
                "success": False,
                "message": f"unknown kind {kind!r} — allowed: {', '.join(_SUBJOB_KINDS)}",
            }
        # Per-kind params 검증.
        if kind in ("grasp", "vision_correct", "move_to_waypoint"):
            ref_raw = params.get("reference_waypoint")
            ref = ref_raw.strip() if isinstance(ref_raw, str) else ""
            if not ref:
                return {
                    "success": False,
                    "message": f"kind={kind!r}는 params.reference_waypoint (string) 필수.",
                }
            params["reference_waypoint"] = ref
        elif kind == "relative_move":
            direction = params.get("direction")
            direction = direction.strip() if isinstance(direction, str) else ""
            if direction not in _RELATIVE_MOVE_DIRECTIONS:
                return {
                    "success": False,
                    "message": (
                        f"kind=relative_move direction은 "
                        f"{'/'.join(_RELATIVE_MOVE_DIRECTIONS)} 중 하나 (got {direction!r})."
                    ),
                }
            try:
                d_cm = float(params.get("distance_cm"))
            except (TypeError, ValueError):
                return {
                    "success": False,
                    "message": f"distance_cm 숫자 변환 실패: {params.get('distance_cm')!r}",
                }
            if d_cm <= 0 or d_cm > _RELATIVE_MOVE_DISTANCE_MAX_CM:
                return {
                    "success": False,
                    "message": (
                        f"distance_cm은 (0, {_RELATIVE_MOVE_DISTANCE_MAX_CM:.0f}] cm 범위: {d_cm}"
                    ),
                }
            params["direction"] = direction
            params["distance_cm"] = d_cm
        # release: width_mm / force_n는 옵션 — 0이면 template default. 검증 X.
        self._subjobs[sjid] = {"kind": kind, "params": params}
        return {
            "success": True,
            "message": f"subjob 박음: {sjid}번 = {kind}",
            "subjobs": {str(k): v for k, v in self._subjobs.items()},
        }

    @staticmethod
    def _subjob_dict_to_step(sjid: int, sj: dict[str, Any]) -> SubjobStep:
        """state subjob dict → SubjobStep msg. cm → mm 변환은 본 위치 단일."""
        step = SubjobStep()
        step.subjob_id = int(sjid)
        step.kind = str(sj.get("kind", ""))
        p = sj.get("params") or {}
        step.reference_waypoint = str(p.get("reference_waypoint", ""))
        step.direction = str(p.get("direction", ""))
        try:
            step.distance_mm = float(p.get("distance_cm", 0.0)) * 10.0
        except (TypeError, ValueError):
            step.distance_mm = 0.0
        try:
            step.width_mm = float(p.get("width_mm", 0.0))
        except (TypeError, ValueError):
            step.width_mm = 0.0
        try:
            step.force_n = float(p.get("force_n", 0.0))
        except (TypeError, ValueError):
            step.force_n = 0.0
        return step

    def compose_program(self, args: dict[str, Any]) -> dict[str, Any]:
        name = (args.get("program_name") or "").strip()
        if not name:
            return {"success": False, "message": "program_name 필드가 비어있습니다."}
        ids_raw = args.get("subjob_ids")
        if not isinstance(ids_raw, list) or not ids_raw:
            return {
                "success": False,
                "message": "subjob_ids는 비어있지 않은 list여야 합니다 (예: [1,2,3,4,5,6]).",
            }
        steps: list[SubjobStep] = []
        missing: list[int] = []
        for raw in ids_raw:
            try:
                sjid = int(raw)
            except (TypeError, ValueError):
                return {
                    "success": False,
                    "message": f"subjob_ids 안에 정수 변환 실패한 값: {raw!r}",
                }
            sj = self._subjobs.get(sjid)
            if sj is None:
                missing.append(sjid)
                continue
            steps.append(self._subjob_dict_to_step(sjid, sj))
        if missing:
            return {
                "success": False,
                "message": (
                    f"미정의 subjob: {missing}. define_subjob으로 먼저 박은 후 "
                    f"compose_program 다시 호출."
                ),
            }
        req = ComposeProgram.Request()
        req.program_name = name
        req.steps = steps
        req.overwrite = bool(args.get("overwrite", True))
        resp = self._call_sync("compose_program", req, timeout_s=10.0)
        if resp is None:
            return {
                "success": False,
                "message": (
                    f"/ur5/ext/compose_program 미연결 — 손동완 서버 합류 후 활성. "
                    f"({len(steps)} subjobs 변환 박힘 단 srv 미연결)"
                ),
            }
        return {"success": resp.success, "message": resp.message}

    # ------------------------------------------------------------------
    def _send_action_goal_sync(
        self,
        goal: Any,
        *,
        name: str = "move_to_pose",
        timeout_s: float = 30.0,
        wait_s: float = 2.0,
    ) -> Optional[Any]:
        """Synchronous action call from worker thread (relative_move 등).

        _call_sync의 action 버전 — send_goal_async + goal_handle.get_result_async
        polling. timeout 시 best-effort cancel. 반환:
          - None: action client 미연결 / 서버 timeout / 거부 / execution timeout
          - result: action result message (예: MoveToPose.Result)
        """
        ac = self._move_to_pose_action
        if ac is None:
            log.warning(
                "RealToolClient._send_action_goal_sync: no action client wired (%s)", name,
            )
            return None
        if not ac.wait_for_server(timeout_sec=wait_s):
            log.warning(
                "RealToolClient._send_action_goal_sync: %s server not available within %.1fs",
                name, wait_s,
            )
            return None
        deadline = time.monotonic() + timeout_s
        send_future = ac.send_goal_async(goal)
        while not send_future.done():
            if time.monotonic() >= deadline:
                log.warning(
                    "RealToolClient._send_action_goal_sync: %s send_goal timed out", name,
                )
                return None
            time.sleep(0.02)
        goal_handle = send_future.result()
        if goal_handle is None or not goal_handle.accepted:
            log.warning(
                "RealToolClient._send_action_goal_sync: %s goal rejected", name,
            )
            return None
        result_future = goal_handle.get_result_async()
        while not result_future.done():
            if time.monotonic() >= deadline:
                log.warning(
                    "RealToolClient._send_action_goal_sync: %s execution timeout — best-effort cancel",
                    name,
                )
                try:
                    goal_handle.cancel_goal_async()
                except Exception:
                    pass
                return None
            time.sleep(0.05)
        return result_future.result().result

    def relative_move(self, args: dict[str, Any]) -> dict[str, Any]:
        direction = (args.get("direction") or "").strip()
        if direction not in _RELATIVE_MOVE_DIRECTIONS:
            return {
                "success": False,
                "message": (
                    f"direction은 {'/'.join(_RELATIVE_MOVE_DIRECTIONS)} 중 하나 "
                    f"(got {direction!r})."
                ),
            }
        try:
            d_cm = float(args.get("distance_cm"))
        except (TypeError, ValueError):
            return {
                "success": False,
                "message": f"distance_cm 숫자 변환 실패: {args.get('distance_cm')!r}",
            }
        if d_cm <= 0 or d_cm > _RELATIVE_MOVE_DISTANCE_MAX_CM:
            return {
                "success": False,
                "message": (
                    f"distance_cm은 (0, {_RELATIVE_MOVE_DISTANCE_MAX_CM:.0f}] cm 범위: {d_cm}"
                ),
            }
        d_mm = d_cm * 10.0
        ux, uy, uz = _DIRECTION_TO_TOOL_VEC3[direction]

        from geometry_msgs.msg import Vector3
        goal = MoveToPose.Goal()
        goal.reference_frame = "tool"
        goal.position_mm = Vector3(x=ux * d_mm, y=uy * d_mm, z=uz * d_mm)
        goal.orientation_rpy_deg = Vector3()
        goal.motion_type = "LIN"
        goal.vel_scale = 0.1
        goal.acc_scale = 0.1
        goal.dry_run = False
        goal.home_name = ""

        res = self._send_action_goal_sync(goal, timeout_s=30.0)
        if res is None:
            return {
                "success": False,
                "message": (
                    "/ur5/move_to_pose action 호출 실패 (서버 미연결, 거부, 또는 타임아웃)."
                ),
            }
        return {
            "success": bool(res.success),
            "message": str(res.message),
            "planning_time_sec": float(res.planning_time_sec),
            "execution_time_sec": float(res.execution_time_sec),
        }

    def move_to_pose(self, args: dict[str, Any]) -> dict[str, Any]:
        # 시나리오 2 — frame-explicit pose 이동 (move_to_pose action 직접 호출).
        # relative_move는 tool frame 6 enum direction을 cm 단위로 받아 내부에서
        # Vector3로 변환했지만, 본 핸들러는 LLM이 schema에 맞춰 그대로 채운
        # reference_frame / position_mm / orientation_rpy_deg / motion_type을
        # action goal에 1:1로 옮긴다. system_prompt SCENARIO V5 FLOW + FRAME-
        # EXPLICIT POSE MOVE 박스 참조.
        from geometry_msgs.msg import Vector3
        ALLOWED_FRAMES = ("base", "tool", "home")
        ALLOWED_MOTIONS = ("LIN", "PTP")

        ref = (args.get("reference_frame") or "").strip().lower()
        if ref not in ALLOWED_FRAMES:
            return {
                "success": False,
                "message": (
                    f"reference_frame은 {'/'.join(ALLOWED_FRAMES)} 중 하나 (got {ref!r})."
                ),
            }

        motion = (args.get("motion_type") or "LIN").strip().upper()
        if motion not in ALLOWED_MOTIONS:
            return {
                "success": False,
                "message": (
                    f"motion_type은 {'/'.join(ALLOWED_MOTIONS)} 중 하나 (got {motion!r})."
                ),
            }
        # srv 정의: reference_frame='home'이면 motion_type 무시 + 항상 PTP.
        if ref == "home":
            motion = "PTP"

        pos = args.get("position_mm") or {}
        ori = args.get("orientation_rpy_deg") or {}
        try:
            px = float(pos.get("x", 0.0))
            py = float(pos.get("y", 0.0))
            pz = float(pos.get("z", 0.0))
            ox = float(ori.get("x", 0.0))
            oy = float(ori.get("y", 0.0))
            oz = float(ori.get("z", 0.0))
        except (TypeError, ValueError, AttributeError):
            return {
                "success": False,
                "message": "position_mm / orientation_rpy_deg 숫자 변환 실패.",
            }

        goal = MoveToPose.Goal()
        goal.reference_frame = ref
        goal.position_mm = Vector3(x=px, y=py, z=pz)
        goal.orientation_rpy_deg = Vector3(x=ox, y=oy, z=oz)
        goal.motion_type = motion
        goal.vel_scale = float(args.get("vel_scale", 0.0))
        goal.acc_scale = float(args.get("acc_scale", 0.0))
        goal.dry_run = bool(args.get("dry_run", False))
        goal.home_name = (args.get("home_name") or "").strip()

        res = self._send_action_goal_sync(goal, timeout_s=60.0)
        if res is None:
            return {
                "success": False,
                "message": (
                    "/ur5/move_to_pose action 호출 실패 (서버 미연결, 거부, 또는 타임아웃)."
                ),
            }
        return {
            "success": bool(res.success),
            "message": str(res.message),
            "planning_time_sec": float(res.planning_time_sec),
            "execution_time_sec": float(res.execution_time_sec),
        }

    def correct_grasp_with_vision(self, args: dict[str, Any]) -> dict[str, Any]:
        ref = (args.get("reference_waypoint") or "").strip()
        if not ref:
            return {"success": False, "message": "reference_waypoint 필드가 비어있습니다."}
        req = CorrectGraspWithVision.Request()
        req.reference_waypoint = ref
        resp = self._call_sync("correct_grasp_with_vision", req, timeout_s=5.0)
        if resp is None:
            # mock-first: 김경한 vision 합류 전 synthetic ±5mm 더미. e2e 흐름
            # 통과 의도 — srv 미연결을 graceful False가 아닌 success=True +
            # [MOCK MODE] tag로 반환해 LLM이 후속 단계 진입 가능. 김경한 합류
            # 시 srv impl swap 후 자연스럽게 real 응답으로 전환.
            return {
                "success": True,
                "delta_mm": {"x": 5.0, "y": 0.0, "z": 0.0},
                "corrected_pose": None,
                "message": (
                    f"[MOCK MODE] /vision/correct_grasp 미연결 — synthetic +5mm in x "
                    f"(reference={ref!r}). 김경한 vision 합류 시 srv impl swap."
                ),
            }
        p = resp.corrected_pose
        return {
            "success": resp.success,
            "delta_mm": {
                "x": float(resp.dx_mm),
                "y": float(resp.dy_mm),
                "z": float(resp.dz_mm),
            },
            "corrected_pose": {
                "position":    {"x": p.position.x,    "y": p.position.y,    "z": p.position.z},
                "orientation": {"x": p.orientation.x, "y": p.orientation.y,
                                "z": p.orientation.z, "w": p.orientation.w},
            },
            "message": resp.message,
        }

    def select_vision_block(self, args: dict[str, Any]) -> dict[str, Any]:
        req = SelectVisionPickPose.Request()
        req.clear_selection = bool(args.get("clear_selection", False))
        label = str(args.get("label") or "").strip()
        if label.isdigit():
            label = f"block_{int(label)}"
        req.label = label
        if not req.clear_selection and not req.label:
            return {"success": False, "message": "label 필드가 비어있습니다."}
        resp = self._call_sync("select_vision_block", req, timeout_s=3.0)
        if resp is None:
            return {"success": False, "message": "/vision/select_pick_pose 호출 실패."}
        return {
            "success": resp.success,
            "selected_label": resp.selected_label,
            "message": resp.message,
        }

    # ------------------------------------------------------------------
    def list_waypoints(self, args: dict[str, Any]) -> dict[str, Any]:
        resp = self._call_sync("list_waypoints", ListWaypoints.Request(), timeout_s=5.0)
        if resp is None:
            return {"names": [], "error": "/ur5/ext/list_waypoints 호출 실패."}
        return {"names": list(resp.names)}

    def ask_clarification(self, args: dict[str, Any]) -> dict[str, Any]:
        question = (args.get("question") or "").strip()
        if not question:
            return {"asked": False, "error": "empty question"}
        # Q1 fix: TTS는 여기서 발화하지 않음. LLM이 같은 turn에서 speak(question)을
        # 호출하도록 시스템 프롬프트에 룰 박음 — 두 곳에서 publish하면 같은 문장
        # 이중 발화 함정 발생.
        return {"asked": True, "question": question}

    def confirm_with_user(self, args: dict[str, Any]) -> dict[str, Any]:
        prompt = (args.get("prompt") or "확인이 필요해요").strip()
        timeout = float(args.get("timeout_sec", 20.0))
        # P5 fix: 안내 멘트는 짧게. "1초 이상 길게" 안내는 시연 시 별도
        # 사용자 가이드로 옮김 — TTS 발화 시간 줄이는 게 응답 마진 확보에 정합.
        spoken_text = prompt
        self._utter(spoken_text)

        if self._confirm_q is None or self._confirm_pending is None:
            # standalone test mode — auto-yes, surfaces as channel="test"
            log.warning("confirm_with_user: no confirm queue wired, auto-confirming")
            return {"confirmed": True, "channel": "test"}

        # P5 fix: wait for tts_node to finish speaking the prompt before
        # starting the response timeout. /tts/spoken echoes the original
        # text once the audio sink finishes playback. Drain stale entries
        # and look only for our prompt; bail to a sane upper bound if the
        # TTS pipeline silently drops the message.
        if self._spoken_q is not None:
            self._wait_for_spoken(spoken_text, max_wait=30.0)

        self._confirm_pending.set()
        try:
            try:
                response = self._confirm_q.get(timeout=timeout)
            except queue.Empty:
                self._utter("응답이 없어 취소했어요.")
                return {"confirmed": False, "channel": "timeout"}
        finally:
            self._confirm_pending.clear()

        norm = response.strip().lower()
        # cancel/no 우선 (예: "아니요 네" 헷갈리는 발화에서 안전 측 선택).
        is_no = any(kw in norm for kw in _CONFIRM_NO)
        is_yes = any(kw in norm for kw in _CONFIRM_YES)
        if is_no:
            self._utter("취소했어요.")
            return {"confirmed": False, "channel": "voice", "response": response}
        if is_yes:
            return {"confirmed": True, "channel": "voice", "response": response}
        self._utter("네 또는 아니요로 답해주세요. 모호해서 취소했어요.")
        return {"confirmed": False, "channel": "ambiguous", "response": response}


class MockToolClient:
    """Console mock. Auto-confirms confirm_with_user so the demo flow is
    one-shot. Returns shapes that mirror the real srv responses (success/
    message/...) so the LLM can react meaningfully on multi-turn tool use.

    `tts_pub` (optional) — 지정하면 speak() / confirm_with_user prompt를
    /tts/text로 송출하여 실 마이크 e2e 흐름에서 사용자가 LLM 응답을 들을 수
    있게 합니다. None이면 콘솔 전용 (기존 흐름).
    """

    def __init__(
        self,
        prefix: str = "[MOCK]",
        *,
        tts_pub: Optional[Any] = None,
        conversation_cb: Optional[Callable[[str], None]] = None,
    ) -> None:
        self._prefix = prefix
        self._tts_pub = tts_pub
        self._conversation_cb = conversation_cb
        # Canned waypoint roster for the §21.7 demo scenarios.
        self._waypoints = ["1번", "2번"]
        # v4 teaching state — RealToolClient와 동일 attribute (TASK-2 commit 2).
        self._alias_map: dict[int, str] = {}
        self._subjobs: dict[int, dict[str, Any]] = {}

    def _utter(self, text: str) -> None:
        """tts_pub이 있으면 /tts/text로 송출 + web 대화창 forward. 마이크
        e2e에서 사용자가 응답을 들을 수 있도록 추가된 경로 — None이면 무시."""
        if not text or self._tts_pub is None:
            return
        from std_msgs.msg import String
        self._tts_pub.publish(String(data=text))
        if self._conversation_cb is not None:
            try:
                self._conversation_cb(text)
            except Exception as exc:
                log.warning(
                    "MockToolClient._utter: conversation_cb failed: %s", exc,
                )

    def _say(self, name: str, args: dict[str, Any]) -> None:
        print(f"{self._prefix} {name}({json.dumps(args, ensure_ascii=False)})", flush=True)

    def move_to_waypoint(self, args):
        self._say("move_to_waypoint", args)
        return {"success": True, "message": f"moved to {args.get('name')!r} (mock)"}

    def pick_and_place(self, args):
        self._say("pick_and_place", args)
        return {
            "success": True,
            "message": f"picked {args.get('source')!r} → placed {args.get('target')!r} (mock)",
        }

    def set_gripper(self, args):
        self._say("set_gripper", args)
        action = args.get("action", "open")
        object_detected = action in ("close", "grip")
        return {
            "success": True,
            "object_detected": object_detected,
            "message": f"gripper {action} ok (mock)",
        }

    def save_waypoint(self, args):
        self._say("save_waypoint", args)
        name = args.get("name") or "unnamed"
        if name not in self._waypoints:
            self._waypoints.append(name)
        return {
            "success": True,
            "saved_pose": "mock-pose",
            "source": args.get("source") or "tcp",
        }

    def save_waypoint_from_joints(self, args):
        self._say("save_waypoint_from_joints", args)
        name = args.get("name") or "unnamed"
        joints = args.get("joints_deg") or []
        if not isinstance(joints, (list, tuple)) or len(joints) != 6:
            return {
                "success": False,
                "message": "joints_deg 길이가 6이 아닙니다 (mock).",
            }
        if name not in self._waypoints:
            self._waypoints.append(name)
        return {
            "success": True,
            "message": f"saved waypoint {name!r} from joints {list(joints)} (mock)",
            "saved_pose": "mock-pose",
        }

    def set_freedrive(self, args):
        self._say("set_freedrive", args)
        return {"success": True}

    def list_waypoints(self, args):
        self._say("list_waypoints", args)
        return {"names": list(self._waypoints)}

    def run_program(self, args):
        self._say("run_program", args)
        return {
            "success": True,
            "message": f"ran {args.get('program_name')!r} (mock)",
            "steps_executed": 1,
        }

    def list_programs(self, args):
        self._say("list_programs", args)
        return {"names": ["pickplace", "_voice_pp_tmp"]}

    def save_program(self, args):
        vision_ref_error = save_program_vision_ref_error(args)
        if vision_ref_error:
            self._say("save_program", args)
            return {"success": False, "message": vision_ref_error}

        self._say("save_program", args)
        name = (args.get("name") or "").strip() or "unnamed"
        source = (args.get("source_waypoint") or "").strip()
        target = (args.get("target_waypoint") or "").strip()
        return {
            "success": True,
            "message": f"saved program {name!r} ({source!r} → {target!r}, mock)",
        }

    def set_waypoint_alias(self, args):
        self._say("set_waypoint_alias", args)
        slot = int(args.get("slot_number") or 0)
        name = (args.get("waypoint_name") or "").strip()
        if slot > 0 and name:
            self._alias_map[slot] = name
        return {
            "success": True,
            "message": f"{slot}번 → {name} (mock)",
            "alias_map": dict(self._alias_map),
        }

    def define_subjob(self, args):
        self._say("define_subjob", args)
        sjid = int(args.get("subjob_id") or 0)
        kind = (args.get("kind") or "").strip()
        params = dict(args.get("params") or {})
        if sjid > 0 and kind:
            self._subjobs[sjid] = {"kind": kind, "params": params}
        return {
            "success": True,
            "message": f"subjob {sjid} = {kind} (mock)",
            "subjobs": {str(k): v for k, v in self._subjobs.items()},
        }

    def compose_program(self, args):
        self._say("compose_program", args)
        name = (args.get("program_name") or "").strip()
        ids = list(args.get("subjob_ids") or [])
        return {
            "success": True,
            "message": f"composed {name!r} from {len(ids)} subjobs (mock)",
        }

    def relative_move(self, args):
        self._say("relative_move", args)
        return {
            "success": True,
            "message": (
                f"moved {args.get('direction')!r} {args.get('distance_cm')}cm "
                f"(tool frame, mock)"
            ),
            "planning_time_sec": 0.05,
            "execution_time_sec": 0.5,
        }

    def move_to_pose(self, args):
        self._say("move_to_pose", args)
        ref = (args.get("reference_frame") or "").strip().lower()
        motion = (args.get("motion_type") or "LIN").strip().upper()
        pos = args.get("position_mm") or {}
        return {
            "success": True,
            "message": (
                f"moved frame={ref!r} motion={motion!r} "
                f"pos=({pos.get('x', 0)}, {pos.get('y', 0)}, {pos.get('z', 0)}) mm (mock)"
            ),
            "planning_time_sec": 0.05,
            "execution_time_sec": 0.5,
        }

    def correct_grasp_with_vision(self, args):
        self._say("correct_grasp_with_vision", args)
        ref = (args.get("reference_waypoint") or "").strip()
        return {
            "success": True,
            "delta_mm": {"x": 5.0, "y": 0.0, "z": 0.0},
            "corrected_pose": None,
            "message": f"[MOCK] vision corrected reference={ref!r} +5mm in x",
        }

    def select_vision_block(self, args):
        self._say("select_vision_block", args)
        label = str(args.get("label") or "").strip()
        if label.isdigit():
            label = f"block_{int(label)}"
        return {
            "success": True,
            "selected_label": "" if args.get("clear_selection") else label,
            "message": "selection cleared" if args.get("clear_selection") else f"selected {label!r}",
        }

    def confirm_with_user(self, args):
        self._say("confirm_with_user", args)
        # 마이크 e2e: prompt도 송출하여 사용자가 confirm 흐름을 인지하도록 함.
        # auto-confirm은 콘솔 전용이라 사용자 응답을 기다리지 않음 (one-shot demo).
        prompt = (args.get("prompt") or "").strip()
        self._utter(prompt)
        print(f"{self._prefix}   -> auto-confirmed", flush=True)
        return {"confirmed": True, "channel": "voice"}

    def ask_clarification(self, args):
        self._say("ask_clarification", args)
        return {"asked": True}

    def emergency_stop(self, args):
        self._say("emergency_stop", args)
        return {"acknowledged": True}

    def recover(self, args):
        self._say("recover", args)
        return {"success": True, "message": "recovered (mock)"}

    def speak(self, args):
        self._say("speak", args)
        text = (args.get("text") or "").strip()
        self._utter(text)   # tts_pub이 있으면 /tts/text로 송출
        return {"spoken": True, "text": text}


def make_tool_client(
    node: Optional[Any] = None,
    *,
    confirm_q: Optional["queue.Queue[str]"] = None,
    confirm_pending: Optional[threading.Event] = None,
    spoken_q: Optional["queue.Queue[str]"] = None,
    conversation_cb: Optional[Callable[[str], None]] = None,
    force_mock: bool | None = None,
    prefix: str = "[MOCK]",
):
    """Factory used by llm_agent_node.

    Pass `node` (rclpy.node.Node) so the real client can publish to /tts/text
    and call the ur5_ext_control srv layer (10 srv + 1 action — see
    `_SRV_PATHS`). Pass `confirm_q` + `confirm_pending` so confirm_with_user
    can wait for the user's next utterance through the agent's transcript
    queue. Pass `spoken_q` so confirm_with_user can wait until tts_node
    finishes speaking the prompt before starting the response timeout
    (P5 fix). Mock mode skips ROS wiring entirely (console-only).

    Mock mode is opt-in: LLM_AGENT_MOCK_DRIVER must be a truthy string.
    """
    if force_mock is None:
        env = os.environ.get("LLM_AGENT_MOCK_DRIVER", "").strip().lower()
        force_mock = env in ("1", "true", "yes", "on")

    # node가 있으면 /tts/text publisher를 mock / real 양쪽에 모두 전달한다.
    # 마이크 e2e에서 사용자가 LLM 응답을 청취하기 위한 경로.
    tts_pub = None
    if node is not None:
        from std_msgs.msg import String
        tts_pub = node.create_publisher(String, "/tts/text", 10)

    if force_mock:
        return MockToolClient(
            prefix, tts_pub=tts_pub, conversation_cb=conversation_cb,
        )

    srv_clients: dict[str, Any] = {}
    move_to_pose_action: Optional[Any] = None
    if node is not None:
        # 손동완 ur5_ext_control srv clients — docs/ur5_quickstart.md
        # §"인터페이스 요약 표"의 path / 타입 그대로 사용.
        for name, srv_type in _SRV_TYPES.items():
            srv_clients[name] = node.create_client(srv_type, _SRV_PATHS[name])
        move_to_pose_action = ActionClient(node, MoveToPose, _MOVE_TO_POSE_ACTION_PATH)
    return RealToolClient(
        tts_pub=tts_pub,
        srv_clients=srv_clients,
        move_to_pose_action=move_to_pose_action,
        confirm_q=confirm_q, confirm_pending=confirm_pending,
        spoken_q=spoken_q,
        conversation_cb=conversation_cb,
    )


def dispatch(client: ToolClient, name: str, args: dict[str, Any]) -> dict[str, Any]:
    """Look up `name` on `client` and call it with `args`."""
    fn = getattr(client, name, None)
    if fn is None or not callable(fn):
        raise KeyError(f"tool client has no method named {name!r}")
    return fn(args)
