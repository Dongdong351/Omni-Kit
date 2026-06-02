"""Helpers for mapping spoken block numbers to vision pose labels."""

from __future__ import annotations

import re
from typing import Any


_BLOCK_LABEL_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?:vision\s*:\s*)?block[_\-\s]*(\d+)", re.IGNORECASE),
    re.compile(r"(\d+)\s*번\s*(?:블럭|블록|block)", re.IGNORECASE),
    re.compile(r"(?:블럭|블록|block)\s*(\d+)\s*번?", re.IGNORECASE),
)
_BLOCK_REF_RE = re.compile(
    r"(?:vision\s*:\s*)?block[_\-\s]*(\d+)",
    re.IGNORECASE,
)
_KOREAN_BLOCK_REF_RE = re.compile(
    r"(\d+)\s*번\s*(?:블럭|블록|block)",
    re.IGNORECASE,
)
_BARE_NUMBER_RE = re.compile(r"(\d+)\s*번?")
_SAVE_INTENT_RE = re.compile(r"(?:저장|기록|등록|박아|save)", re.IGNORECASE)
_POSITION_INTENT_RE = re.compile(r"(?:위치|좌표|자리|pose)", re.IGNORECASE)
_EXPLICIT_NAME_RE = re.compile(
    r"(?:이름|명칭|좌표\s*이름|waypoint|웨이포인트|"
    r"[A-Za-z가-힣_][A-Za-z0-9가-힣_]*\s*(?:으로|로)\s*저장)",
    re.IGNORECASE,
)
_VISION_BLOCK_PROGRAM_TOOLS = {"save_program", "run_program", "pick_and_place"}
_VISION_BLOCK_PROGRAM_INTENT_RE = re.compile(
    r"(?:프로그램|옮|이동|놓|놔|쌓|pick|place|run|execute|실행|수행|저장|작성|생성|만들)",
    re.IGNORECASE,
)
_VISION_BLOCK_EXECUTION_INTENT_RE = re.compile(
    r"(?:실행|수행|돌려|구동|시작|run|execute|옮겨\s*줘|이동\s*시켜\s*줘|"
    r"이동\s*해\s*줘|놓아\s*줘|놔\s*줘|쌓아\s*줘)",
    re.IGNORECASE,
)
_SAVE_PROGRAM_OPTION_FIELDS = (
    "approach_offset_z_mm",
    "home_waypoint",
    "default_vel_scale",
    "default_acc_scale",
    "grip_width_mm",
    "release_width_mm",
    "grip_force_n",
    "overwrite",
)
_RUN_PROGRAM_OPTION_FIELDS = (
    "repeat_count",
    "vel_scale_override",
    "acc_scale_override",
)


def _block_label(number_text: str) -> str:
    return f"block_{int(number_text)}"


def normalize_block_label(value: Any, *, allow_bare_number: bool = False) -> str | None:
    """Return ``block_n`` for supported block spellings."""
    text = str(value or "").strip()
    if not text:
        return None

    match = _BLOCK_REF_RE.fullmatch(text)
    if match:
        return _block_label(match.group(1))

    match = _KOREAN_BLOCK_REF_RE.fullmatch(text)
    if match:
        return _block_label(match.group(1))

    if allow_bare_number:
        match = _BARE_NUMBER_RE.fullmatch(text)
        if match:
            return _block_label(match.group(1))

    return None


def extract_block_labels(text: str) -> list[str]:
    """Extract block labels from a user utterance, preserving mention order."""
    matches: list[tuple[int, int, str]] = []
    for pattern in _BLOCK_LABEL_PATTERNS:
        for match in pattern.finditer(text or ""):
            matches.append((match.start(), match.end(), _block_label(match.group(1))))

    labels: list[str] = []
    seen_mentions: set[tuple[int, str]] = set()
    for start, _end, label in sorted(matches, key=lambda item: (item[0], item[1])):
        mention_key = (start, label)
        if mention_key in seen_mentions:
            continue
        seen_mentions.add(mention_key)
        labels.append(label)
    return labels


def is_default_block_waypoint_save_request(text: str) -> bool:
    """Return True when a block save utterance should use the default name."""
    normalized = text or ""
    return (
        len(extract_block_labels(normalized)) == 1
        and bool(_SAVE_INTENT_RE.search(normalized))
        and bool(_POSITION_INTENT_RE.search(normalized))
        and not bool(_EXPLICIT_NAME_RE.search(normalized))
    )


def vision_ref_to_label(value: Any) -> str | None:
    """Return the waypoint label for ``vision:<label>`` references."""
    text = str(value or "").strip()
    prefix, sep, raw_label = text.partition(":")
    if sep != ":" or prefix.strip().lower() != "vision":
        return None

    label = raw_label.strip()
    if not label:
        return None
    return normalize_block_label(label, allow_bare_number=True) or label


def _is_tcp_source(value: Any) -> bool:
    text = str(value or "").strip().lower()
    return text in ("", "tcp", "current_tcp")


def _is_explicitly_mentioned(value: Any, user_text: str) -> bool:
    text = str(value or "").strip()
    return bool(text and text in (user_text or ""))


def _rewrite_save_waypoint_args(args: dict[str, Any], labels: list[str]) -> dict[str, Any]:
    updated = dict(args)
    source_label = vision_ref_to_label(updated.get("source"))
    if source_label is None:
        explicit_source_label = normalize_block_label(
            updated.get("source"),
            allow_bare_number=True,
        )
        if explicit_source_label is not None:
            source_label = explicit_source_label
        elif labels and _is_tcp_source(updated.get("source")):
            source_label = labels[0]

    if source_label is None:
        return updated

    updated["source"] = f"vision:{source_label}"
    name = str(updated.get("name") or "").strip()
    if not name or normalize_block_label(name, allow_bare_number=True) == source_label:
        updated["name"] = source_label
    return updated


def _rewrite_save_program_args(
    args: dict[str, Any],
    _labels: list[str],
    _user_text: str,
) -> dict[str, Any]:
    return dict(args)


def rewrite_tool_args_for_vision_blocks(
    tool_name: str,
    args: dict[str, Any],
    user_text: str,
) -> dict[str, Any]:
    """Rewrite LLM tool args when the current utterance names vision blocks."""
    labels = extract_block_labels(user_text)
    if tool_name == "save_waypoint":
        return _rewrite_save_waypoint_args(args, labels)
    if tool_name == "save_program":
        return _rewrite_save_program_args(args, labels, user_text)
    return dict(args)


def rewrite_tool_call_for_vision_blocks(
    tool_name: str,
    args: dict[str, Any],
    user_text: str,
) -> tuple[str, dict[str, Any]]:
    """Rewrite the whole tool call when block defaults should avoid questions."""
    labels = extract_block_labels(user_text)
    if (
        tool_name == "ask_clarification"
        and labels
        and is_default_block_waypoint_save_request(user_text)
    ):
        label = labels[0]
        return "save_waypoint", {
            "name": label,
            "source": f"vision:{label}",
            "overwrite": True,
        }
    return tool_name, rewrite_tool_args_for_vision_blocks(tool_name, args, user_text)


def is_vision_block_program_execution_request(text: str) -> bool:
    """Return True when a block move utterance asks for actual execution."""
    return bool(_VISION_BLOCK_EXECUTION_INTENT_RE.search(text or ""))


def _program_name_from_args(
    args: dict[str, Any],
    user_text: str,
    default_name: str,
) -> str:
    for field in ("name", "program_name"):
        candidate = str(args.get(field) or "").strip()
        if candidate and _is_explicitly_mentioned(candidate, user_text):
            return candidate
    return default_name


def _waypoint_name_set(values: set[str] | list[str] | tuple[str, ...] | None) -> set[str]:
    if values is None:
        return set()
    return {str(value).strip() for value in values if str(value).strip()}


def build_vision_block_program_steps(
    tool_name: str,
    args: dict[str, Any],
    user_text: str,
    *,
    known_waypoints: set[str] | list[str] | tuple[str, ...] | None = None,
) -> list[tuple[str, dict[str, Any]]] | None:
    """Build the canonical save_waypoint/save_program/run_program flow.

    This handles LLM mis-maps for utterances such as "4번 블럭을 8번 블럭으로
    옮기는 프로그램 실행".  The returned steps intentionally pass only saved
    waypoint names into save_program; vision:<label> stays confined to
    save_waypoint.source.  If block_n is already in known_waypoints, the
    program uses that saved waypoint and does not refresh it from vision.
    """
    if tool_name not in _VISION_BLOCK_PROGRAM_TOOLS:
        return None
    if not _VISION_BLOCK_PROGRAM_INTENT_RE.search(user_text or ""):
        return None

    labels = extract_block_labels(user_text)
    if len(labels) < 2:
        return None

    source_label, target_label = labels[0], labels[1]
    if source_label == target_label:
        return None

    default_program_name = f"{source_label}_to_{target_label}"
    program_name = _program_name_from_args(args, user_text, default_program_name)
    existing_waypoints = _waypoint_name_set(known_waypoints)

    save_program_args: dict[str, Any] = {
        "name": program_name,
        "source_waypoint": source_label,
        "target_waypoint": target_label,
        "overwrite": True,
    }
    for field in _SAVE_PROGRAM_OPTION_FIELDS:
        if field in args:
            save_program_args[field] = args[field]

    steps: list[tuple[str, dict[str, Any]]] = []
    for label in (source_label, target_label):
        if label in existing_waypoints:
            continue
        steps.append((
            "save_waypoint",
            {
                "name": label,
                "source": f"vision:{label}",
                "overwrite": True,
            },
        ))
    steps.append(("save_program", save_program_args))

    if is_vision_block_program_execution_request(user_text):
        run_program_args: dict[str, Any] = {
            "program_name": program_name,
            "repeat_count": 1,
        }
        for field in _RUN_PROGRAM_OPTION_FIELDS:
            if field in args:
                run_program_args[field] = args[field]
        steps.append(("run_program", run_program_args))

    return steps


def save_program_vision_ref_error(args: dict[str, Any]) -> str | None:
    """Return a user-facing error if save_program receives vision:<label>."""
    refs: list[tuple[str, str, str]] = []
    for field in ("source_waypoint", "target_waypoint"):
        raw = str(args.get(field) or "").strip()
        label = vision_ref_to_label(raw)
        if label is not None:
            refs.append((field, raw, label))
    if not refs:
        return None

    hints = [
        (
            f"{field}={raw!r}는 save_program에서 직접 사용할 수 없습니다. "
            f"먼저 save_waypoint(name={label!r}, source='vision:{label}', "
            "overwrite=true)로 저장한 뒤 "
            f"{field}={label!r}를 사용하세요."
        )
        for field, raw, label in refs
    ]
    return " ".join(hints)


def resolve_save_program_waypoint_refs(
    args: dict[str, Any],
) -> tuple[dict[str, Any], list[dict[str, str]]]:
    """Deprecated compatibility shim.

    save_program no longer snapshots ``vision:<label>`` endpoints.  Callers
    should use build_vision_block_program_steps() before dispatch, or reject
    direct vision refs with save_program_vision_ref_error().
    """
    return dict(args), []
