from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Iterable


ABNORMAL_BLOCK_ALERT_TEMPLATE = (
    "비정상 위치 정상 범위 바깥에 검정색 블럭 {count}개가 보여요."
)
DEFAULT_ABNORMAL_SCAN_WAYPOINT_NAME = "right_jig"
DEFAULT_ABNORMAL_SCAN_WAYPOINT_NAMES = ("right_jig", "left_jig")
DEFAULT_ABNORMAL_SCAN_WAYPOINT_ALIASES = ("right_zig", "오른쪽 지그")
DEFAULT_ABNORMAL_SCAN_WAYPOINT_ALIAS_MAP = {
    "right_jig": ("right_zig", "오른쪽 지그", "오른쪽지그"),
    "left_jig": ("left_zig", "왼쪽 지그", "왼쪽지그"),
}


@dataclass(frozen=True)
class VisionAbnormalAlertDecision:
    count: int
    text: str | None
    reason: str
    labels: tuple[str, ...] = ()

    @property
    def single_label(self) -> str | None:
        if len(self.labels) != 1:
            return None
        return self.labels[0]


def _alias_key(value: str) -> str:
    return "".join(str(value).lower().split())


def normalize_abnormal_scan_waypoint(
    name: str,
    *,
    canonical_name: str = DEFAULT_ABNORMAL_SCAN_WAYPOINT_NAME,
    aliases: Iterable[str] = DEFAULT_ABNORMAL_SCAN_WAYPOINT_ALIASES,
    canonical_names: Iterable[str] | None = None,
    alias_map: dict[str, Iterable[str]] | None = None,
) -> str:
    raw = str(name or "").strip()
    if not raw:
        return ""
    aliases_tuple = tuple(aliases)

    if (
        canonical_names is None
        and alias_map is None
        and str(canonical_name or "").strip() == DEFAULT_ABNORMAL_SCAN_WAYPOINT_NAME
        and aliases_tuple == DEFAULT_ABNORMAL_SCAN_WAYPOINT_ALIASES
    ):
        canonical_names = DEFAULT_ABNORMAL_SCAN_WAYPOINT_NAMES
        alias_map = DEFAULT_ABNORMAL_SCAN_WAYPOINT_ALIAS_MAP

    if canonical_names is not None or alias_map is not None:
        accepted: dict[str, str] = {}
        for canonical in canonical_names or ():
            canonical_text = str(canonical or "").strip()
            if canonical_text:
                accepted[_alias_key(canonical_text)] = canonical_text
        for canonical, canonical_aliases in (alias_map or {}).items():
            canonical_text = str(canonical or "").strip()
            if not canonical_text:
                continue
            accepted[_alias_key(canonical_text)] = canonical_text
            for alias in canonical_aliases:
                alias_text = str(alias or "").strip()
                if alias_text:
                    accepted[_alias_key(alias_text)] = canonical_text
        return accepted.get(_alias_key(raw), raw)

    canonical = str(canonical_name or "").strip()
    if not canonical:
        return raw

    raw_key = _alias_key(raw)
    accepted = {_alias_key(canonical)}
    accepted.update(_alias_key(alias) for alias in aliases_tuple if str(alias).strip())
    if raw_key in accepted:
        return canonical
    return raw


def is_abnormal_block_clear_request(text: str) -> bool:
    normalized = "".join(str(text or "").split())
    if "블럭" not in normalized and "블록" not in normalized:
        return False
    if "비정상" not in normalized:
        return any(keyword in normalized for keyword in ("치워", "정리"))
    return any(keyword in normalized for keyword in ("치워", "정리", "옮겨"))


def is_abnormal_scan_active(
    *,
    now_sec: float,
    start_sec: float | None,
    end_sec: float | None,
) -> bool:
    if start_sec is None or end_sec is None:
        return False
    now = float(now_sec)
    return float(start_sec) <= now <= float(end_sec)


def support_snapped_candidates(
    detections: Iterable[Any],
    *,
    support_height_m: float,
    height_tolerance_m: float = 1e-6,
) -> tuple[Any, ...]:
    candidates: list[Any] = []
    for detection in detections:
        if not bool(getattr(detection, "support_snapped", False)):
            continue
        candidate_height = float(getattr(detection, "support_height_m", math.inf))
        if math.isclose(
            candidate_height,
            support_height_m,
            rel_tol=0.0,
            abs_tol=height_tolerance_m,
        ):
            candidates.append(detection)
    return tuple(candidates)


def count_support_snapped_candidates(
    detections: Iterable[Any],
    *,
    support_height_m: float,
    height_tolerance_m: float = 1e-6,
) -> int:
    return len(
        support_snapped_candidates(
            detections,
            support_height_m=support_height_m,
            height_tolerance_m=height_tolerance_m,
        )
    )


def _candidate_labels(candidates: Iterable[Any]) -> tuple[str, ...]:
    labels: list[str] = []
    for candidate in candidates:
        label = str(getattr(candidate, "label", "") or "").strip()
        if label:
            labels.append(label)
    return tuple(labels)


class VisionAbnormalAlertTracker:
    def __init__(
        self,
        *,
        enabled: bool = True,
        support_height_m: float = 0.0,
        min_interval_sec: float = 10.0,
    ) -> None:
        self.enabled = bool(enabled)
        self.support_height_m = float(support_height_m)
        self.min_interval_sec = max(0.0, float(min_interval_sec))
        self._last_count = 0
        self._last_spoken_sec = -math.inf
        self._spoken_in_window = False

    def reset(self) -> None:
        self._last_count = 0
        self._last_spoken_sec = -math.inf
        self._spoken_in_window = False

    def evaluate(
        self,
        detections: Iterable[Any],
        *,
        now_sec: float,
    ) -> VisionAbnormalAlertDecision:
        if not self.enabled:
            return VisionAbnormalAlertDecision(
                count=0,
                text=None,
                reason="disabled",
            )

        candidates = support_snapped_candidates(
            detections,
            support_height_m=self.support_height_m,
        )
        count = len(candidates)
        labels = _candidate_labels(candidates)
        previous_count = self._last_count
        self._last_count = count

        if count <= 0:
            return VisionAbnormalAlertDecision(
                count=count,
                text=None,
                reason="reset" if previous_count > 0 else "zero",
                labels=labels,
            )

        if self._spoken_in_window:
            return VisionAbnormalAlertDecision(
                count=count,
                text=None,
                reason="already_spoken",
                labels=labels,
            )

        self._last_spoken_sec = float(now_sec)
        self._spoken_in_window = True
        return VisionAbnormalAlertDecision(
            count=count,
            text=ABNORMAL_BLOCK_ALERT_TEMPLATE.format(count=count),
            reason="changed" if count != previous_count else "repeat",
            labels=labels,
        )
