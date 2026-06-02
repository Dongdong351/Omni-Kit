"""llm_agent_node — bridges /voice/transcript to Claude (via GMS) and routes
its tool_use blocks to either MockToolClient (LLM_AGENT_MOCK_DRIVER=true)
or RealToolClient (TASK-1: /tts/text publisher + ur5_ext_control srv/action
client layer — docs/ur5_quickstart.md §"인터페이스 요약 표" SoT).

Stop-keyword bypass (PROJECT_BRIEF §12.3):
  Before any LLM call, the transcript is matched against voice.yaml's
  `stop_keywords`. A hit dispatches `emergency_stop` directly on the tool
  client and skips the LLM round-trip entirely.

Worker-thread pattern (P3):
  /voice/transcript callbacks run on the rclpy executor thread and only push
  the utterance into a queue. A daemon worker thread pops utterances and runs
  the LLM round-trip. confirm_with_user lives in the worker thread and waits
  on a separate confirm_q while `confirm_pending` is set — incoming
  transcripts are routed there instead of starting a new LLM turn. This
  lets multi-turn confirm flows wait for the user's next utterance without
  blocking the spin loop.

Multi-turn tool loop:
  Standard Anthropic Messages pattern — when the model returns
  `stop_reason='tool_use'` we append the assistant message, run each
  tool_use locally, append a `user` message containing the matching
  tool_result blocks, and re-call the API. We cap the loop at
  `max_tool_turns` to avoid runaway sessions.
"""

from __future__ import annotations

import json
import logging
import os
import queue
import threading
import time
from typing import Any

import rclpy
from rclpy.node import Node
from std_msgs.msg import String
from voice_robot_interfaces.msg import ConversationMessage, Utterance, VisionPickPoseArray

from .gms_client import GmsClient
from .interaction_mode import load_interaction_mode
from .stop_keyword import load_stop_keywords, matches_stop
from .system_prompt import build_system_prompt
from .tool_clients import dispatch, make_tool_client
from .vision_block_mapping import (
    build_vision_block_program_steps,
    rewrite_tool_call_for_vision_blocks,
    vision_ref_to_label,
)
from .vision_abnormal_alert import (
    DEFAULT_ABNORMAL_SCAN_WAYPOINT_ALIASES,
    DEFAULT_ABNORMAL_SCAN_WAYPOINT_ALIAS_MAP,
    DEFAULT_ABNORMAL_SCAN_WAYPOINT_NAME,
    DEFAULT_ABNORMAL_SCAN_WAYPOINT_NAMES,
    VisionAbnormalAlertTracker,
    is_abnormal_scan_active,
    normalize_abnormal_scan_waypoint,
)
from .vision_selection_state import format_vision_selection_state


log = logging.getLogger(__name__)


# T-45 페르소나 wake-up 키워드. 첫 사용자 발화를 LLM round-trip 없이 직접
# parse — 결정성 + 빠른 응답. fast 키워드 먼저 매칭 후 stable. 양쪽 동시
# 등장 시 fast 우선 (시연 default 발화 가정).
_PERSONA_FAST_KEYWORDS: tuple[str, ...] = (
    "빠른",       # "빠른 모드"
    "빠르게",     # "빠르게 가자 / 빠르게 시작"
    "빠르고",     # "빠르고 간단히"
    "빨리",       # "빨리"
    "fast", "시연", "데모", "demo",
)
_PERSONA_STABLE_KEYWORDS: tuple[str, ...] = (
    "안정", "안전", "현장", "stable",
)
_PERSONA_MAX_RESOLUTION_ATTEMPTS: int = 2


def _string_tuple_param(value: Any) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, (list, tuple)):
        return tuple(str(item).strip() for item in value if str(item).strip())
    text = str(value).strip()
    return (text,) if text else ()


def _unique_string_tuple(values: Any) -> tuple[str, ...]:
    items = _string_tuple_param(values)
    unique: list[str] = []
    seen: set[str] = set()
    for item in items:
        if item in seen:
            continue
        seen.add(item)
        unique.append(item)
    return tuple(unique)


def _parse_persona_mode(text: str) -> str | None:
    """Return "fast" / "stable" / None.

    Korean keywords are matched against the lowercased transcript via simple
    substring presence. fast keywords win over stable when both appear (rare
    — user verbosity edge case)."""
    norm = text.lower().strip()
    for kw in _PERSONA_FAST_KEYWORDS:
        if kw in norm:
            return "fast"
    for kw in _PERSONA_STABLE_KEYWORDS:
        if kw in norm:
            return "stable"
    return None


def _persona_to_interaction_mode(persona_mode: str | None, fallback: str) -> str:
    """Map persona_mode → existing INTERACTION MODE box enum.

    persona_mode "stable" is the user-facing label; the internal enum is
    "safe" (D-37 트랙 C). Preserves voice.yaml + interaction_mode.py wiring."""
    if persona_mode == "fast":
        return "fast"
    if persona_mode == "stable":
        return "safe"
    return fallback


class LlmAgentNode(Node):
    def __init__(self) -> None:
        super().__init__("llm_agent_node")

        self.declare_parameter("transcript_topic", "/voice/transcript")
        self.declare_parameter("spoken_topic", "/tts/spoken")
        self.declare_parameter("max_tool_turns", 6)
        self.declare_parameter("max_tokens", 512)
        self.declare_parameter("vision_abnormal_alert_enabled", True)
        self.declare_parameter("vision_pick_poses_topic", "/vision/pick_poses")
        self.declare_parameter("vision_abnormal_support_height_m", 0.0)
        self.declare_parameter("vision_abnormal_alert_min_interval_sec", 10.0)
        self.declare_parameter(
            "vision_abnormal_scan_waypoint_names",
            list(DEFAULT_ABNORMAL_SCAN_WAYPOINT_NAMES),
        )
        self.declare_parameter(
            "vision_abnormal_scan_waypoint_name",
            DEFAULT_ABNORMAL_SCAN_WAYPOINT_NAME,
        )
        self.declare_parameter(
            "vision_abnormal_scan_waypoint_aliases",
            list(DEFAULT_ABNORMAL_SCAN_WAYPOINT_ALIASES),
        )
        self.declare_parameter("vision_abnormal_scan_start_delay_sec", 3.0)
        self.declare_parameter("vision_abnormal_scan_window_sec", 30.0)
        self.declare_parameter("vision_abnormal_command_context_ttl_sec", 30.0)
        transcript_topic = self.get_parameter("transcript_topic").value
        spoken_topic = self.get_parameter("spoken_topic").value
        self._max_tool_turns = int(self.get_parameter("max_tool_turns").value)
        self._max_tokens = int(self.get_parameter("max_tokens").value)
        vision_pick_poses_topic = self.get_parameter("vision_pick_poses_topic").value
        self._vision_abnormal_scan_waypoint_name = str(
            self.get_parameter("vision_abnormal_scan_waypoint_name").value
            or DEFAULT_ABNORMAL_SCAN_WAYPOINT_NAME
        ).strip()
        configured_scan_waypoints = _unique_string_tuple(
            self.get_parameter("vision_abnormal_scan_waypoint_names").value
        )
        if not configured_scan_waypoints:
            configured_scan_waypoints = (self._vision_abnormal_scan_waypoint_name,)
        elif (
            self._vision_abnormal_scan_waypoint_name
            and self._vision_abnormal_scan_waypoint_name not in configured_scan_waypoints
        ):
            configured_scan_waypoints = (
                *configured_scan_waypoints,
                self._vision_abnormal_scan_waypoint_name,
            )
        self._vision_abnormal_scan_waypoint_names = configured_scan_waypoints
        self._vision_abnormal_scan_waypoint_aliases = _string_tuple_param(
            self.get_parameter("vision_abnormal_scan_waypoint_aliases").value
        )
        self._vision_abnormal_scan_waypoint_alias_map = {
            key: _unique_string_tuple(value)
            for key, value in DEFAULT_ABNORMAL_SCAN_WAYPOINT_ALIAS_MAP.items()
        }
        legacy_scan_waypoint = (
            self._vision_abnormal_scan_waypoint_name
            or DEFAULT_ABNORMAL_SCAN_WAYPOINT_NAME
        )
        self._vision_abnormal_scan_waypoint_alias_map[legacy_scan_waypoint] = (
            _unique_string_tuple(
                (
                    *self._vision_abnormal_scan_waypoint_alias_map.get(
                        legacy_scan_waypoint,
                        (),
                    ),
                    *self._vision_abnormal_scan_waypoint_aliases,
                )
            )
        )
        self._vision_abnormal_scan_start_delay_sec = max(
            0.0,
            float(self.get_parameter("vision_abnormal_scan_start_delay_sec").value),
        )
        self._vision_abnormal_scan_window_sec = max(
            self._vision_abnormal_scan_start_delay_sec,
            float(self.get_parameter("vision_abnormal_scan_window_sec").value),
        )
        self._vision_abnormal_command_context_ttl_sec = max(
            0.0,
            float(self.get_parameter("vision_abnormal_command_context_ttl_sec").value),
        )
        self._vision_abnormal_alert = VisionAbnormalAlertTracker(
            enabled=bool(self.get_parameter("vision_abnormal_alert_enabled").value),
            support_height_m=float(
                self.get_parameter("vision_abnormal_support_height_m").value
            ),
            min_interval_sec=float(
                self.get_parameter("vision_abnormal_alert_min_interval_sec").value
            ),
        )

        # GMS client init can raise if GMS_KEY is missing — surface that
        # explicitly but stay alive so smoke testing the rest of the
        # pipeline (stt_node etc.) is still possible.
        try:
            self._client: GmsClient | None = GmsClient()
            self.get_logger().info(
                f"GMS client ready: model={self._client.model}"
            )
        except RuntimeError as exc:
            self._client = None
            self.get_logger().error(
                f"GMS client unavailable — running in inert mode: {exc}"
            )

        # Lazy import here so the schema list is built once per process.
        from .tool_schemas import all_tools
        self._tools = all_tools()

        # Worker queues for the P3 multi-turn confirm flow + P5 spoken sync.
        self._transcript_q: "queue.Queue[tuple[str, int] | None]" = queue.Queue()
        self._confirm_q: "queue.Queue[str]" = queue.Queue()
        self._confirm_pending = threading.Event()
        self._spoken_q: "queue.Queue[str]" = queue.Queue()
        self._shutdown = threading.Event()
        self._known_waypoints_in_turn: set[str] = set()
        self._vision_block_waypoints_saved_in_turn: set[str] = set()
        self._vision_block_programs_saved_in_turn: set[str] = set()

        # Q2 multi-turn memory (pattern A): accumulate user/assistant messages
        # across utterances within this process. Reset on process restart.
        # Phase 1 only — Phase 1.5+ candidates: sliding window / RAG (D-23).
        self._conversation: list[dict[str, Any]] = []
        self._vision_state_lock = threading.Lock()
        self._latest_vision_pick_poses: VisionPickPoseArray | None = None
        self._latest_vision_pick_poses_at: float | None = None
        self._vision_abnormal_scan_start_sec: float | None = None
        self._vision_abnormal_scan_end_sec: float | None = None
        self._vision_abnormal_scan_was_active = False
        self._latest_abnormal_alert_labels: tuple[str, ...] = ()
        self._latest_abnormal_alert_count = 0
        self._latest_abnormal_alert_at: float | None = None

        self._tool_client = make_tool_client(
            self,
            confirm_q=self._confirm_q,
            confirm_pending=self._confirm_pending,
            spoken_q=self._spoken_q,
            # 발화 문장(speak / confirm prompt 등 _utter 경유)을 web 대화창에
            # assistant final로 표시 (req②). conversation publisher / turn_id가
            # 노드 소유라 콜백으로 전달. lambda는 호출 시점(_utter)에 실행되므로
            # 아래에서 생성되는 _conversation_pub / _turn_id 참조 OK.
            conversation_cb=lambda t: self._publish_conversation(
                "assistant", t, status="final",
            ),
        )
        self._vision_alert_tts_pub = None
        if self._vision_abnormal_alert.enabled:
            self._vision_alert_tts_pub = getattr(self._tool_client, "_tts_pub", None)
            if self._vision_alert_tts_pub is None:
                self._vision_alert_tts_pub = self.create_publisher(String, "/tts/text", 10)
        mode = "MOCK" if type(self._tool_client).__name__ == "MockToolClient" else "REAL"
        self.get_logger().info(
            f"tool client: {type(self._tool_client).__name__} ({mode} mode) ; "
            f"tools={len(self._tools)}"
        )

        self._stop_keywords = load_stop_keywords()
        self.get_logger().info(f"stop keywords: {list(self._stop_keywords)}")

        # D-37 트랙 C — INTERACTION MODE 정적 로드 (PR 1). voice.yaml의
        # interaction_mode 키를 노드 부팅 시 1회 박힘. PR 2 진입 시 동적 전환
        # tool (set_interaction_mode) 호출로 self._interaction_mode 갱신 → 다음
        # _run_llm_turn에서 build_system_prompt 새 모드 반영.
        self._interaction_mode = load_interaction_mode()
        self.get_logger().info(
            f"interaction_mode: {self._interaction_mode!r} (PR 1 — 정적; "
            f"voice.yaml override 가능, 발화 동적 전환은 PR 2)"
        )

        # T-45 페르소나 wake-up state. 부팅 직후 None (unresolved). 첫 사용자
        # 발화에서 _on_transcript이 키워드를 parse해 "fast" / "stable" 설정 +
        # ack TTS publish. 미해석 시 재발화, 2회 누적 후 fallback "stable".
        # persona_mode가 resolve되기 전에는 transcript을 LLM worker로 routing
        # 하지 않는다 — 시연 페이스 + LLM round-trip 회피.
        self._persona_mode: str | None = None
        self._persona_resolution_attempts: int = 0

        self._sub = self.create_subscription(
            Utterance, transcript_topic, self._on_transcript, 10,
        )
        self._spoken_sub = self.create_subscription(
            String, spoken_topic, self._on_spoken, 10,
        )
        # 대화 publisher — STT 입력(user) + LLM 응답(assistant)을 ROS topic으로
        # 노출. web_bridge가 sub해서 omnikit/{robot_id}/evt/conversation으로
        # forward → backend → frontend 대화창. turn_id로 같은 발화 그룹화.
        self._conversation_pub = self.create_publisher(
            ConversationMessage, "/llm/conversation", 10,
        )
        # turn_id는 세션 식별자 — adapter 프로세스 1회 실행 동안 고정값.
        # (과거: 발화마다 +1) 세션 내 모든 conversation 메시지가 같은 값.
        # uint32 범위 — epoch seconds 하위 32bit.
        self._turn_id: int = int(time.time()) & 0xFFFFFFFF
        self._vision_pick_poses_sub = self.create_subscription(
            VisionPickPoseArray,
            vision_pick_poses_topic,
            self._on_vision_pick_poses,
            10,
        )
        self.get_logger().info(
            f"subscribed: {transcript_topic} ; spoken: {spoken_topic}"
        )
        self.get_logger().info(
            f"vision selection state: pick_poses={vision_pick_poses_topic}"
        )
        if self._vision_abnormal_alert.enabled:
            self.get_logger().info(
                "vision abnormal alert: "
                f"support_height_m={self._vision_abnormal_alert.support_height_m:.6f} "
                "once_per_window=true "
                f"scan_waypoints={list(self._vision_abnormal_scan_waypoint_names)!r} "
                f"aliases={self._vision_abnormal_scan_waypoint_alias_map!r} "
                f"window=+{self._vision_abnormal_scan_start_delay_sec:.1f}"
                f"..+{self._vision_abnormal_scan_window_sec:.1f}s"
            )
        else:
            self.get_logger().info("vision abnormal alert: disabled")

        self._worker = threading.Thread(
            target=self._worker_loop, name="llm_worker", daemon=True,
        )
        self._worker.start()

        # Fail-fast on duplicate-instance graph state — two llm_agent_nodes
        # would each receive every transcript, doubling LLM round-trips and
        # tool dispatches (T-? dual-utterance 함정).
        _fail_on_duplicate_node(self)

        # Ready greeting (Session 8a) — fires after the duplicate-node check
        # so we never greet from a doomed instance. Background thread keeps
        # __init__ snappy; the thread does its own TTS sub-matching wait.
        self._greeting_enabled = (
            os.environ.get("LLM_AGENT_GREETING", "true").strip().lower()
            in ("1", "true", "yes", "on")
        )
        # T-45 — wake-up TTS는 페르소나 선택 질문이 default. 사용자가 응답한
        # 발화를 _on_transcript이 직접 parse해 persona_mode 결정.
        self._greeting_text = os.environ.get(
            "LLM_AGENT_GREETING_TEXT",
            "안녕하세요. 빠른 모드와 안정 모드 중 어느 쪽으로 시작할까요?",
        ).strip()

        if self._greeting_enabled and self._greeting_text:
            threading.Thread(
                target=self._fire_ready_greeting,
                name="llm_greeting",
                daemon=True,
            ).start()
        else:
            self.get_logger().info(
                f"ready_greeting: disabled "
                f"(LLM_AGENT_GREETING={os.environ.get('LLM_AGENT_GREETING', 'true')!r})"
            )

        # Auto-recover at startup — pendant ▶ 효과를 박아 노드 시작 직후 +
        # 직전 protective_stop / estop 잔재가 있어도 첫 발화 모션이 자연 통과.
        # RealToolClient 한정 (mock에선 의미 X). best-effort — 실패해도 LLM이
        # recover tool로 사용자 발화 매핑해 다시 호출 가능.
        if type(self._tool_client).__name__ == "RealToolClient":
            threading.Thread(
                target=self._fire_initial_recover,
                name="llm_initial_recover",
                daemon=True,
            ).start()

    # ------------------------------------------------------------------
    def _on_transcript(self, msg: Utterance) -> None:
        """rclpy callback — only routes; does no LLM work."""
        text = (msg.text or "").strip()
        if not text:
            self.get_logger().info("ignored empty transcript")
            return

        recv_ns = self.get_clock().now().nanoseconds
        self.get_logger().info(
            f"transcript: {text!r}  lang={msg.language} conf={msg.confidence:.3f}"
        )

        # 대화 publish (user role) — STT 발화 받자마자. confirm 라우팅이나
        # persona resolution보다 먼저 박아 frontend에 모든 사용자 발화 표시.
        # turn_id는 세션 고정값(__init__에서 1회 설정).
        self._publish_conversation("user", text, status="final")

        # If a confirm_with_user is in flight, route the utterance to it and
        # do NOT start a new LLM turn — the worker is parked on confirm_q.
        if self._confirm_pending.is_set():
            self.get_logger().info("  routing to confirm_q (confirm in flight)")
            self._confirm_q.put(text)
            return

        # T-45 페르소나 wake-up resolution — LLM round-trip 없이 키워드 parse.
        # persona가 unresolved이면 본 발화는 모드 선택 응답으로 간주하고 worker
        # 로 routing하지 않는다 (사용자가 동시에 모드+행동을 발화하는 edge
        # case는 1차에서 안전하게 모드 선택으로만 해석).
        if self._persona_mode is None:
            self._handle_persona_resolution(text)
            self._log_e2e(recv_ns)
            return

        # Stop-keyword bypass — handled in the callback thread for the
        # lowest possible latency (AC-6). The worker is not involved.
        # docs/ur5_quickstart.md SoT: voice "멈춰"/"정지"/"스톱" → graceful=false
        # (urscript stopj + cancel + dashboard stop 3채널). "부드럽게 멈춰"
        # graceful=true 흐름은 LLM tool 경로에서.
        kw = matches_stop(text, self._stop_keywords)
        if kw is not None:
            self.get_logger().warning(
                f"STOP keyword {kw!r} matched — bypassing LLM, "
                f"calling emergency_stop directly"
            )
            try:
                result = dispatch(
                    self._tool_client, "emergency_stop", {"graceful": False},
                )
                self.get_logger().info(f"emergency_stop result: {result}")
            except Exception as exc:
                self.get_logger().error(f"emergency_stop crashed: {exc}")
            self._log_e2e(recv_ns)
            return

        # Regular path — hand to worker.
        self._transcript_q.put((text, recv_ns))

    # ------------------------------------------------------------------
    def _handle_persona_resolution(self, text: str) -> None:
        """T-45 — parse persona keyword from user's first utterance.

        Runs in the rclpy executor thread (same thread as `_on_transcript`).
        Side effects:
          - On match: set `self._persona_mode`, sync `self._interaction_mode`
            via `_persona_to_interaction_mode()`, publish ack TTS via speak().
          - On miss with attempts < max: increment retry counter, re-ask via
            speak(). User's next utterance lands here again.
          - On miss with attempts >= max: fallback persona_mode = "stable",
            publish fallback ack TTS.
        """
        parsed = _parse_persona_mode(text)
        if parsed is not None:
            self._set_persona(parsed)
            return

        self._persona_resolution_attempts += 1
        if self._persona_resolution_attempts < _PERSONA_MAX_RESOLUTION_ATTEMPTS:
            self.get_logger().info(
                f"persona unresolved (attempt "
                f"{self._persona_resolution_attempts}/"
                f"{_PERSONA_MAX_RESOLUTION_ATTEMPTS}) — re-asking"
            )
            self._speak_direct(
                "빠른 모드 또는 안정 모드 중 어느 쪽으로 시작할까요?"
            )
            return

        self.get_logger().warning(
            f"persona unresolved after {self._persona_resolution_attempts} "
            f"attempts — falling back to 'stable'"
        )
        self._set_persona("stable", fallback=True)

    # ------------------------------------------------------------------
    def _set_persona(self, persona_mode: str, *, fallback: bool = False) -> None:
        self._persona_mode = persona_mode
        mapped = _persona_to_interaction_mode(
            persona_mode, fallback=self._interaction_mode
        )
        prev_iam = self._interaction_mode
        self._interaction_mode = mapped
        self.get_logger().info(
            f"persona resolved → {persona_mode!r} "
            f"(interaction_mode {prev_iam!r} → {mapped!r}"
            f"{', fallback default' if fallback else ''})"
        )
        ack = (
            "빠른 모드로 시작할게요." if persona_mode == "fast"
            else "안정 모드로 시작할게요."
        )
        self._speak_direct(ack)

    # ------------------------------------------------------------------
    def _speak_direct(self, text: str) -> None:
        """Publish TTS via the tool_client.speak() dispatch path — same
        plumbing as ready_greeting + LLM-driven speak. best-effort; failures
        are logged but never raised (wake-up flow must not crash the node)."""
        try:
            dispatch(self._tool_client, "speak", {"text": text})
        except Exception as exc:
            self.get_logger().error(
                f"speak_direct crashed: {type(exc).__name__}: {exc}"
            )

    # ------------------------------------------------------------------
    def _on_spoken(self, msg: String) -> None:
        """Forward /tts/spoken echoes into the tool client's spoken_q so
        confirm_with_user knows when its prompt finished playback (P5 fix)."""
        text = (msg.data or "").strip()
        if not text:
            return
        self._spoken_q.put(text)

    # ------------------------------------------------------------------
    def _on_vision_pick_poses(self, msg: VisionPickPoseArray) -> None:
        now_sec = time.monotonic()
        with self._vision_state_lock:
            self._latest_vision_pick_poses = msg
            self._latest_vision_pick_poses_at = now_sec

        if not self._vision_abnormal_alert.enabled:
            return

        if not self._vision_abnormal_scan_is_active(now_sec):
            if self._vision_abnormal_scan_was_active:
                self._vision_abnormal_alert.reset()
                self._clear_abnormal_alert_context()
                self._vision_abnormal_scan_was_active = False
            return

        if not self._vision_abnormal_scan_was_active:
            self._vision_abnormal_alert.reset()
            self._clear_abnormal_alert_context()
            self._vision_abnormal_scan_was_active = True

        decision = self._vision_abnormal_alert.evaluate(
            msg.detections,
            now_sec=now_sec,
        )

        if decision.count > 0 and decision.labels:
            self._record_abnormal_alert_context(
                decision.labels,
                count=decision.count,
                now_sec=now_sec,
            )
        else:
            self._clear_abnormal_alert_context()

        if decision.text is None:
            return

        if self._vision_alert_tts_pub is None:
            self.get_logger().warn(
                "vision abnormal alert: /tts/text publisher unavailable"
            )
            return

        text_msg = String()
        text_msg.data = decision.text
        self._vision_alert_tts_pub.publish(text_msg)
        self.get_logger().warn(
            "vision abnormal alert: "
            f"count={decision.count} labels={list(decision.labels)!r} "
            f"text={decision.text!r}"
        )

    # ------------------------------------------------------------------
    def _normalize_abnormal_scan_waypoint(self, name: str) -> str:
        return normalize_abnormal_scan_waypoint(
            name,
            canonical_names=self._vision_abnormal_scan_waypoint_names,
            alias_map=self._vision_abnormal_scan_waypoint_alias_map,
        )

    def _dispatch_tool(
        self,
        name: str,
        args: dict[str, Any],
        *,
        user_text: str = "",
    ) -> dict[str, Any]:
        vision_block_steps = build_vision_block_program_steps(
            name,
            dict(args),
            user_text,
            known_waypoints=(
                self._known_waypoints_in_turn
                | self._vision_block_waypoints_saved_in_turn
            ),
        )
        if vision_block_steps is not None:
            vision_block_steps = self._drop_completed_vision_block_steps(
                vision_block_steps,
            )
            self.get_logger().info(
                "vision block program flow normalized: "
                f"{name} {json.dumps(args, ensure_ascii=False)} -> "
                f"{json.dumps(vision_block_steps, ensure_ascii=False)}"
            )
            return self._dispatch_tool_sequence(vision_block_steps)

        tool_name, tool_args = rewrite_tool_call_for_vision_blocks(
            name,
            dict(args),
            user_text,
        )
        if tool_name != name or tool_args != args:
            self.get_logger().info(
                "vision block args normalized: "
                f"{name} {json.dumps(args, ensure_ascii=False)} -> "
                f"{tool_name} {json.dumps(tool_args, ensure_ascii=False)}"
            )
        if tool_name == "move_to_waypoint":
            raw_name = str(tool_args.get("name") or "").strip()
            normalized = self._normalize_abnormal_scan_waypoint(raw_name)
            if normalized and normalized != raw_name:
                self.get_logger().info(
                    "move_to_waypoint alias normalized: "
                    f"{raw_name!r} -> {normalized!r}"
                )
                tool_args["name"] = normalized

        result = dispatch(self._tool_client, tool_name, tool_args)
        self._after_tool_result(tool_name, tool_args, result)
        self._remember_vision_block_step(tool_name, tool_args, result)
        return result

    def _drop_completed_vision_block_steps(
        self,
        steps: list[tuple[str, dict[str, Any]]],
    ) -> list[tuple[str, dict[str, Any]]]:
        saved_waypoints = getattr(
            self,
            "_vision_block_waypoints_saved_in_turn",
            set(),
        )
        known_waypoints = getattr(
            self,
            "_known_waypoints_in_turn",
            set(),
        )
        saved_programs = getattr(
            self,
            "_vision_block_programs_saved_in_turn",
            set(),
        )
        pruned: list[tuple[str, dict[str, Any]]] = []
        for step_name, step_args in steps:
            if step_name == "save_waypoint":
                label = vision_ref_to_label(step_args.get("source"))
                waypoint_name = str(step_args.get("name") or "").strip()
                if (
                    label
                    and waypoint_name == label
                    and (label in saved_waypoints or label in known_waypoints)
                ):
                    continue
            if step_name == "save_program":
                program_name = str(step_args.get("name") or "").strip()
                if program_name and program_name in saved_programs:
                    continue
            pruned.append((step_name, step_args))
        return pruned

    def _remember_vision_block_step(
        self,
        name: str,
        args: dict[str, Any],
        result: dict[str, Any],
    ) -> None:
        if isinstance(result, dict) and result.get("success") is False:
            return
        if name == "save_waypoint":
            label = vision_ref_to_label(args.get("source"))
            waypoint_name = str(args.get("name") or "").strip()
            if label and waypoint_name == label:
                self._vision_block_waypoints_saved_in_turn.add(label)
                self._known_waypoints_in_turn.add(label)
        elif name == "save_program":
            program_name = str(args.get("name") or "").strip()
            if program_name:
                self._vision_block_programs_saved_in_turn.add(program_name)

    def _dispatch_tool_sequence(
        self,
        steps: list[tuple[str, dict[str, Any]]],
    ) -> dict[str, Any]:
        step_results: list[dict[str, Any]] = []
        for step_name, step_args in steps:
            result = dispatch(self._tool_client, step_name, step_args)
            self._after_tool_result(step_name, step_args, result)
            self._remember_vision_block_step(step_name, step_args, result)
            step_record = {
                "tool": step_name,
                "args": step_args,
                "result": result,
            }
            step_results.append(step_record)
            if isinstance(result, dict) and result.get("success") is False:
                return {
                    "success": False,
                    "message": (
                        "비전 블럭 이동 흐름 중 "
                        f"{step_name} 단계 실패: {result.get('message', result)}"
                    ),
                    "steps": step_results,
                }

        executed = steps[-1][0] == "run_program" if steps else False
        return {
            "success": True,
            "message": (
                "비전 블럭 이동 프로그램을 저장하고 실행했습니다."
                if executed
                else "비전 블럭 이동 프로그램을 저장했습니다."
            ),
            "steps": step_results,
        }

    def _after_tool_result(
        self,
        name: str,
        args: dict[str, Any],
        result: dict[str, Any],
    ) -> None:
        if name != "move_to_waypoint":
            return
        if not isinstance(result, dict) or not bool(result.get("success")):
            return
        waypoint = self._normalize_abnormal_scan_waypoint(
            str(args.get("name") or "")
        )
        if waypoint not in self._vision_abnormal_scan_waypoint_names:
            return
        self._open_abnormal_scan_window(time.monotonic(), waypoint=waypoint)

    def _open_abnormal_scan_window(
        self,
        completed_sec: float,
        *,
        waypoint: str,
    ) -> None:
        start_sec = completed_sec + self._vision_abnormal_scan_start_delay_sec
        end_sec = completed_sec + self._vision_abnormal_scan_window_sec
        with self._vision_state_lock:
            self._vision_abnormal_scan_start_sec = start_sec
            self._vision_abnormal_scan_end_sec = end_sec
            self._vision_abnormal_scan_was_active = False
            self._latest_abnormal_alert_labels = ()
            self._latest_abnormal_alert_count = 0
            self._latest_abnormal_alert_at = None
        self._vision_abnormal_alert.reset()
        self.get_logger().info(
            "vision abnormal scan armed: "
            f"waypoint={waypoint!r} "
            f"start_in={self._vision_abnormal_scan_start_delay_sec:.1f}s "
            f"end_in={self._vision_abnormal_scan_window_sec:.1f}s"
        )

    def _vision_abnormal_scan_is_active(self, now_sec: float) -> bool:
        with self._vision_state_lock:
            start_sec = self._vision_abnormal_scan_start_sec
            end_sec = self._vision_abnormal_scan_end_sec
        return is_abnormal_scan_active(
            now_sec=now_sec,
            start_sec=start_sec,
            end_sec=end_sec,
        )

    def _record_abnormal_alert_context(
        self,
        labels: tuple[str, ...],
        *,
        count: int,
        now_sec: float,
    ) -> None:
        normalized = tuple(
            label
            for label in (str(item or "").strip() for item in labels)
            if label
        )
        if not normalized:
            return
        with self._vision_state_lock:
            self._latest_abnormal_alert_labels = normalized
            self._latest_abnormal_alert_count = int(count)
            self._latest_abnormal_alert_at = float(now_sec)

    def _clear_abnormal_alert_context(self) -> None:
        with self._vision_state_lock:
            self._latest_abnormal_alert_labels = ()
            self._latest_abnormal_alert_count = 0
            self._latest_abnormal_alert_at = None

    def _latest_abnormal_context(
        self,
        now_sec: float,
    ) -> tuple[tuple[str, ...], int, float] | None:
        with self._vision_state_lock:
            labels = self._latest_abnormal_alert_labels
            count = self._latest_abnormal_alert_count
            alerted_at = self._latest_abnormal_alert_at
        if not labels or alerted_at is None:
            return None
        age_sec = now_sec - alerted_at
        if age_sec > self._vision_abnormal_command_context_ttl_sec:
            return None
        return labels, count, age_sec

    # ------------------------------------------------------------------
    def _current_vision_selection_state(self) -> str:
        with self._vision_state_lock:
            latest = self._latest_vision_pick_poses
            received_at = self._latest_vision_pick_poses_at
        age_sec = None if received_at is None else time.monotonic() - received_at
        return format_vision_selection_state(latest, age_sec=age_sec)

    def _current_vision_abnormal_context(self) -> str:
        context = self._latest_abnormal_context(time.monotonic())
        if context is None:
            return "none"
        labels, count, age_sec = context
        numbers: list[str] = []
        for label in labels:
            prefix, sep, suffix = label.rpartition("_")
            if prefix == "block" and sep and suffix.isdigit():
                numbers.append(suffix)
        number_text = "[" + ", ".join(numbers) + "]" if numbers else "[]"
        label_text = "[" + ", ".join(labels) + "]"
        return (
            f"detected abnormal blocks count={count}, labels={label_text}, "
            f"numbers={number_text}, age={max(0.0, age_sec):.1f}s"
        )

    # ------------------------------------------------------------------
    def _worker_loop(self) -> None:
        while not self._shutdown.is_set():
            try:
                item = self._transcript_q.get(timeout=0.5)
            except queue.Empty:
                continue
            if item is None:
                return
            text, recv_ns = item
            if self._client is None:
                self.get_logger().error(
                    "GMS client not available — skipping LLM call"
                )
                continue
            try:
                self._run_llm_turn(text)
            except Exception as exc:
                self.get_logger().error(
                    f"_run_llm_turn crashed: {type(exc).__name__}: {exc}"
                )
            # 턴 종료 — web UI 로딩 인디케이터 해제 보증 (req①). 발화가 한 줄도
            # 없던 턴(도구만 실행) / GMS 에러로 조기 return한 턴에서도 thinking이
            # idle로 반드시 닫히도록.
            self._publish_conversation("assistant", "", status="idle")
            self._log_e2e(recv_ns)

    # ------------------------------------------------------------------
    def _run_llm_turn(self, user_text: str) -> None:
        assert self._client is not None
        self._known_waypoints_in_turn = set()
        self._vision_block_waypoints_saved_in_turn = set()
        self._vision_block_programs_saved_in_turn = set()

        # LLM 연산 시작 — web UI 로딩 인디케이터 ON (req①). list_waypoints
        # 주입 + 첫 messages_create까지 포함하는 구간.
        self._publish_conversation("assistant", "", status="thinking")

        # Turn 시작 시 list_waypoints 1회 호출 — system_prompt CURRENT STATE
        # 박힘. srv 미연결 / 타임아웃 시 빈 list로 fallback (system_prompt가
        # "저장된 위치 없음" 안내 박힘). MockToolClient는 자체 _waypoints 박혀
        # canned 목록 반환.
        wp_names: list[str] | None = None
        try:
            res = dispatch(self._tool_client, "list_waypoints", {})
            if isinstance(res, dict):
                names = res.get("names")
                if isinstance(names, list):
                    wp_names = [str(n) for n in names]
                    self._known_waypoints_in_turn = {
                        str(n).strip() for n in names if str(n).strip()
                    }
        except Exception as exc:
            self.get_logger().warn(f"list_waypoints inject 실패 (best-effort): {exc}")
        # TASK-2 — alias_map / subjobs는 tool_client 안 메모리 state. system_prompt
        # CURRENT STATE 박스에 박힘 (사용자가 '1번 위치로 이동' 발화 시 LLM이
        # alias resolve해 move_to_waypoint(name="A") 호출 가능).
        aliases = getattr(self._tool_client, "_alias_map", {}) or {}
        subjobs = getattr(self._tool_client, "_subjobs", {}) or {}
        vision_selection = self._current_vision_selection_state()
        vision_abnormal_context = self._current_vision_abnormal_context()
        system_prompt = build_system_prompt(
            waypoints=wp_names,
            aliases=aliases,
            subjobs=subjobs,
            pose="unknown",
            scenario="none",
            vision_selection=vision_selection,
            vision_abnormal_context=vision_abnormal_context,
            interaction_mode=self._interaction_mode,
            persona_mode=self._persona_mode,
        )
        # Q2 multi-turn memory: append the new user utterance to the running
        # conversation, then pass the whole thing to the LLM. Each tool turn
        # appends its assistant + tool_result blocks below; the final
        # assistant message (the one ending the turn) is also kept so the
        # next user utterance can reference it.
        self._conversation.append({"role": "user", "content": user_text})
        messages = self._conversation
        self.get_logger().info(
            f"  conversation length: {len(messages)} messages"
        )

        for turn in range(self._max_tool_turns):
            if turn > 0:
                # tool 실행 후 다음 LLM 호출 — 다시 연산 중 (req①).
                self._publish_conversation("assistant", "", status="thinking")
            t0 = time.perf_counter()
            try:
                resp = self._client.messages_create(
                    max_tokens=self._max_tokens,
                    system=system_prompt,
                    tools=self._tools,
                    messages=messages,
                )
            except Exception as exc:
                self.get_logger().error(
                    f"GMS messages.create failed (turn {turn}): "
                    f"{type(exc).__name__}: {exc}"
                )
                return
            llm_ms = (time.perf_counter() - t0) * 1000

            self.get_logger().info(
                f"llm turn {turn}: stop_reason={resp.stop_reason} "
                f"in={resp.usage.input_tokens} out={resp.usage.output_tokens} "
                f"({llm_ms:.0f}ms)"
            )

            # LLM text block은 내부 추론 — TTS로 발화되지 않으므로 web 대화창에
            # forward하지 않는다 (req②: web 대화창 = 실제 발화 문장만. speak()
            # → _utter → conversation_cb 경로에서 assistant final 발행).
            # 디버그 가시성 위해 로그만 남김.
            for block in resp.content:
                if getattr(block, "type", None) == "text" and block.text.strip():
                    self.get_logger().info(f"  llm text: {block.text!r}")

            if resp.stop_reason != "tool_use":
                # End of conversation — model produced a final answer.
                # Q2: persist the final assistant message so the next
                # utterance can reference it.
                messages.append({
                    "role": "assistant",
                    "content": [self._block_as_dict(b) for b in resp.content],
                })
                return

            # Append assistant message + run all tool_use blocks.
            messages.append({
                "role": "assistant",
                "content": [self._block_as_dict(b) for b in resp.content],
            })

            tool_results: list[dict[str, Any]] = []
            for block in resp.content:
                if getattr(block, "type", None) != "tool_use":
                    continue
                self.get_logger().info(
                    f"  tool_use: {block.name}"
                    f"({json.dumps(block.input, ensure_ascii=False)})"
                )
                try:
                    result = self._dispatch_tool(
                        block.name,
                        dict(block.input),
                        user_text=user_text,
                    )
                    tool_results.append({
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": json.dumps(result, ensure_ascii=False),
                    })
                except NotImplementedError as exc:
                    self.get_logger().error(
                        f"tool {block.name!r} not wired: {exc}"
                    )
                    tool_results.append({
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": json.dumps(
                            {"success": False, "error": str(exc)}, ensure_ascii=False,
                        ),
                        "is_error": True,
                    })
                except Exception as exc:
                    self.get_logger().error(
                        f"tool {block.name!r} crashed: {exc}"
                    )
                    tool_results.append({
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": json.dumps(
                            {"success": False, "error": str(exc)}, ensure_ascii=False,
                        ),
                        "is_error": True,
                    })

            messages.append({"role": "user", "content": tool_results})

        self.get_logger().warning(
            f"max_tool_turns ({self._max_tool_turns}) reached — aborting tool loop"
        )

    # ------------------------------------------------------------------
    def _publish_conversation(
        self, role: str, content: str, status: str = "final",
    ) -> None:
        """ROS /llm/conversation publish (web_bridge가 MQTT로 forward).

        status: "thinking"(LLM 연산중) / "final"(확정 메시지) / "idle"(턴 종료).
        """
        msg = ConversationMessage()
        msg.role = role
        msg.content = content
        msg.turn_id = self._turn_id
        msg.status = status
        msg.timestamp = self.get_clock().now().to_msg()
        self._conversation_pub.publish(msg)

    # ------------------------------------------------------------------
    @staticmethod
    def _block_as_dict(block: Any) -> dict[str, Any]:
        t = getattr(block, "type", None)
        if t == "text":
            return {"type": "text", "text": block.text}
        if t == "tool_use":
            return {
                "type": "tool_use",
                "id": block.id,
                "name": block.name,
                "input": dict(block.input),
            }
        # Unknown block type — pass through best-effort.
        return {"type": t or "unknown", "raw": repr(block)}

    def _log_e2e(self, recv_ns: int) -> None:
        e2e_ms = (self.get_clock().now().nanoseconds - recv_ns) / 1e6
        self.get_logger().info(f"e2e transcript->done: {e2e_ms:.0f}ms")

    # ------------------------------------------------------------------
    def _fire_ready_greeting(self) -> None:
        """Init greeting + LLM warm-up (Session 8a).

        Publishes a hardcoded init message via the speak() tool so the user
        knows the stack is up, then primes the GMS connection + Sonnet model
        cache in the same thread so the user's first real utterance hits
        the warm path (no 6.5s cold-start on demo turn 0).

        We intentionally do NOT seed `self._conversation` — the greeting is
        a one-shot init signal, not part of the dialogue. Seeding a fake
        user/assistant pair would pollute recall flows ("내가 시킨 게 뭐지?")
        and assistant-only seeds would break the Anthropic API contract
        (messages array must start with a user role).
        """
        # Step 1: verify TTS publisher exists. RealToolClient owns _tts_pub;
        # MockToolClient does not — in mock mode we silently skip greeting.
        tts_pub = getattr(self._tool_client, "_tts_pub", None)
        if tts_pub is None:
            self.get_logger().info(
                "ready_greeting: TTS publisher unavailable "
                "(MockToolClient or unwired) — skipping greeting + warm-up"
            )
            return

        # Step 2: wait for /tts/text subscriber matching (T-14 pattern,
        # 10s deadline + best-effort fallback). Without a matched subscriber
        # the publish would silently drop on reliable QoS in fresh launches.
        matched = False
        deadline = time.monotonic() + 10.0
        while time.monotonic() < deadline:
            if tts_pub.get_subscription_count() >= 1:
                matched = True
                break
            time.sleep(0.2)
        if not matched:
            self.get_logger().warn(
                "ready_greeting: /tts/text subscriber not matched in 10s — "
                "firing anyway (best-effort)"
            )

        # Step 3: publish via speak() — same path the LLM takes, so /tts/spoken
        # sync (T-13) and any future TTS plumbing applies uniformly. We do
        # NOT append the result to `self._conversation` (see docstring).
        try:
            result = dispatch(
                self._tool_client, "speak", {"text": self._greeting_text},
            )
            self.get_logger().info(
                f"ready_greeting: speak dispatched "
                f"(text={self._greeting_text!r}) — {result}"
            )
        except Exception as exc:
            self.get_logger().error(
                f"ready_greeting: speak crashed: {type(exc).__name__}: {exc}"
            )

        # Step 4: warm up the LLM connection in parallel with greeting playback,
        # so the user's first utterance is a warm-path call (Session 7 cold
        # start was 4097~6571ms — we want that absorbed before turn 0).
        self._warm_up_llm()

    # ------------------------------------------------------------------
    def _warm_up_llm(self) -> None:
        """Fire-and-forget LLM ping to prime the GMS connection + Sonnet
        model cache. Response is discarded; failures are logged but never
        raised (greeting is best-effort)."""
        if self._client is None:
            self.get_logger().info(
                "ready_greeting: GMS client unavailable — skipping warm-up"
            )
            return
        try:
            t0 = time.perf_counter()
            # No system / tools — those are optional in the Messages API and
            # passing system=" " (or any whitespace-only string) trips an
            # Anthropic 400 ("text content blocks must contain non-whitespace
            # text"). The point is just to prime the connection + model cache.
            self._client.messages_create(
                max_tokens=8,
                messages=[{"role": "user", "content": "."}],
            )
            warm_ms = (time.perf_counter() - t0) * 1000
            self.get_logger().info(
                f"ready_greeting: LLM warm-up done ({warm_ms:.0f}ms) — "
                f"first utterance will be on warm path"
            )
        except Exception as exc:
            self.get_logger().warn(
                f"ready_greeting: LLM warm-up failed (best-effort): "
                f"{type(exc).__name__}: {exc}"
            )

    # ------------------------------------------------------------------
    def _fire_initial_recover(self) -> None:
        """One-shot /ur5/ext/recover at startup (= pendant ▶ 효과).

        손동완 ur5_ext_control bringup이 본 노드 직후 ~5-10초 박혀 진입하므로
        srv 매칭 전 호출 시 timeout이 박혀서, 5초 sleep 후 dispatch.
        그 후 _call_sync 자체의 wait_for_service(2s) + call timeout(10s)이
        최종 안전망. 실패는 best-effort — LLM이 사용자 발화 ('준비해' 등)에
        recover tool 매핑해 재시도 가능.
        """
        time.sleep(5.0)
        if self._shutdown.is_set():
            return
        try:
            # _wait_s를 30s로 박아 전체 deadline 약 40s 확보 (5s sleep + 30s
            # wait_for_service + 10s call timeout). 시연 환경 일반적인 부팅
            # 흐름에 충분.
            result = dispatch(
                self._tool_client, "recover", {"_wait_s": 30.0},
            )
            self.get_logger().info(f"initial_recover: {result}")
        except Exception as exc:
            self.get_logger().warn(
                f"initial_recover failed (best-effort): "
                f"{type(exc).__name__}: {exc}"
            )

    # ------------------------------------------------------------------
    def shutdown(self) -> None:
        self._shutdown.set()
        self._transcript_q.put(None)
        self._worker.join(timeout=2.0)


def _fail_on_duplicate_node(node: Node, settle_s: float = 0.5) -> None:
    """Raise if another node with this exact name is already on the DDS graph.

    Two instances of llm_agent_node would each subscribe to /voice/transcript,
    each call GMS, and each dispatch every tool call — causing the
    dual-utterance / double-dispatch demo failure observed in P5.
    """
    import time
    time.sleep(settle_s)  # let DDS discovery settle
    self_name = node.get_name()
    names = [n for n, _ns in node.get_node_names_and_namespaces()]
    count = sum(1 for n in names if n == self_name)
    if count > 1:
        msg = (
            f"DUPLICATE NODE — another {self_name!r} is already on the graph "
            f"(count={count}). Two instances would dispatch every tool call "
            f"twice (dual-utterance TTS / double srv dispatch). "
            f"Cleanup: pkill -9 -f 'voice_stack|llm_agent_node|tts_node' ; "
            f"ros2 daemon stop ; rm -f /dev/shm/fastrtps_* ; ros2 daemon start"
        )
        node.get_logger().fatal(msg)
        raise RuntimeError(f"duplicate node detected: {self_name}")


def main(args=None) -> None:
    rclpy.init(args=args)
    node = LlmAgentNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.shutdown()
        node.destroy_node()
        if rclpy.ok():  # T-? avoid double-shutdown RCLError on SIGINT
            rclpy.shutdown()


if __name__ == "__main__":
    main()
