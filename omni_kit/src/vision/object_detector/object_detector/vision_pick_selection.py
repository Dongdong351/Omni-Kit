from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Sequence

from object_detector.box_detector import BoxDetection


@dataclass(frozen=True)
class LabeledDetection:
    label: str
    rank: int
    detection: BoxDetection


@dataclass
class _LabelTrack:
    rank: int
    center_m: tuple[float, float, float]
    last_seen_frame: int


def label_for_rank(rank: int) -> str:
    if rank < 1:
        raise ValueError("rank must be >= 1.")
    return f"block_{rank}"


def center_distance_m(left: tuple[float, float, float], right: tuple[float, float, float]) -> float:
    return math.sqrt(
        (left[0] - right[0]) ** 2
        + (left[1] - right[1]) ** 2
        + (left[2] - right[2]) ** 2
    )


class StableLabelTracker:
    def __init__(self, *, max_tracking_distance_m: float) -> None:
        if max_tracking_distance_m <= 0.0:
            raise ValueError("max_tracking_distance_m must be positive.")
        self._max_tracking_distance_m = float(max_tracking_distance_m)
        self._next_rank = 1
        self._frame_index = 0
        self._tracks: dict[int, _LabelTrack] = {}

    def label_detections(
        self,
        detections: Sequence[BoxDetection],
        *,
        max_count: int,
    ) -> tuple[LabeledDetection, ...]:
        if max_count <= 0:
            raise ValueError("max_count must be positive.")

        current = tuple(detections[:max_count])
        self._frame_index += 1
        if not current:
            return ()

        assignments: dict[int, int] = {}
        used_tracks: set[int] = set()
        candidate_pairs: list[tuple[float, int, int]] = []
        for candidate_index, detection in enumerate(current):
            for rank, track in self._tracks.items():
                distance = center_distance_m(track.center_m, detection.center_m)
                if distance <= self._max_tracking_distance_m:
                    candidate_pairs.append((distance, rank, candidate_index))

        for _distance, rank, candidate_index in sorted(candidate_pairs):
            if rank in used_tracks or candidate_index in assignments:
                continue
            assignments[candidate_index] = rank
            used_tracks.add(rank)

        for candidate_index, detection in enumerate(current):
            rank = assignments.get(candidate_index)
            if rank is None:
                rank = self._next_rank
                self._next_rank += 1
                assignments[candidate_index] = rank
            self._tracks[rank] = _LabelTrack(
                rank=rank,
                center_m=detection.center_m,
                last_seen_frame=self._frame_index,
            )

        return tuple(
            LabeledDetection(
                label=label_for_rank(assignments[index]),
                rank=assignments[index],
                detection=detection,
            )
            for index, detection in enumerate(current)
        )


def selected_detection_by_label(
    candidates: Sequence[LabeledDetection],
    label: str,
) -> LabeledDetection | None:
    normalized = str(label).strip()
    for candidate in candidates:
        if candidate.label == normalized:
            return candidate
    return None


class VisionPickSelectionTracker:
    def __init__(self) -> None:
        self.selected_center_m: tuple[float, float, float] | None = None
        self.selected_label = ""
        self.state = "unselected"
        self.last_seen_sec = 0.0

    @property
    def has_selection(self) -> bool:
        return self.selected_center_m is not None

    def clear(self) -> None:
        self.selected_center_m = None
        self.selected_label = ""
        self.state = "unselected"
        self.last_seen_sec = 0.0

    def select(
        self,
        label: str,
        candidates: Sequence[LabeledDetection],
        now_sec: float,
    ) -> LabeledDetection | None:
        selected = selected_detection_by_label(candidates, label)
        if selected is None:
            return None
        self.selected_center_m = selected.detection.center_m
        self.selected_label = selected.label
        self.state = "selected"
        self.last_seen_sec = now_sec
        return selected

    def update(
        self,
        candidates: Sequence[LabeledDetection],
        now_sec: float,
        *,
        max_tracking_distance_m: float,
        lost_timeout_sec: float,
    ) -> LabeledDetection | None:
        if self.selected_center_m is None:
            self.state = "unselected"
            self.selected_label = ""
            return None
        if not candidates:
            return self._mark_lost(now_sec, lost_timeout_sec)

        selected = selected_detection_by_label(candidates, self.selected_label)
        if selected is not None:
            self.selected_center_m = selected.detection.center_m
            self.state = "tracking"
            self.last_seen_sec = now_sec
            return selected
        return self._mark_lost(now_sec, lost_timeout_sec)

    def _mark_lost(self, now_sec: float, lost_timeout_sec: float) -> LabeledDetection | None:
        if now_sec - self.last_seen_sec > lost_timeout_sec:
            self.clear()
            return None
        self.state = "lost"
        return None
