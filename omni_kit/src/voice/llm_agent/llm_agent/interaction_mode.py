"""interaction_mode — load voice.yaml `interaction_mode`.

D-37 트랙 C: voice.yaml의 interaction_mode 키를 import time 1회 로드해서
system_prompt INTERACTION MODE 박스 + REQUIRED FLOW / CONFIRM SKIP RULES
박스 분기에 사용. 알 수 있는 값은 "safe" / "fast" 두 종류.

  - safe (default): 모든 모션 + 저장 confirm 요구. 시연 시나리오 v7 흐름 그대로.
  - fast: 일반 모션·저장 confirm 생략. 위험 작업 (emergency_stop, gripper close,
    set_freedrive(true), 큰 모션 ≥200mm, run_program(repeat_count≥2),
    pick_and_place)은 그대로 confirm 유지.

PR 1 (옵션 A) — 정적 로딩만. 동적 전환 (set_interaction_mode tool) 은 PR 2.
"""

from __future__ import annotations

import logging
from pathlib import Path

DEFAULT_INTERACTION_MODE = "safe"
ALLOWED_MODES = ("safe", "fast")

log = logging.getLogger(__name__)


def load_interaction_mode(config_path: Path | None = None) -> str:
    """Return the configured interaction mode ("safe" or "fast").

    Falls back to "safe" on missing yaml / missing key / unknown value /
    pyyaml ImportError. Always logs the source so live ops can verify.
    """
    if config_path is None:
        config_path = Path(__file__).resolve().parents[5] / "omni_kit/config/voice.yaml"
    try:
        import yaml  # type: ignore
    except ImportError:
        log.warning("pyyaml missing; using default interaction_mode=%s", DEFAULT_INTERACTION_MODE)
        return DEFAULT_INTERACTION_MODE

    if not config_path.is_file():
        log.warning(
            "voice.yaml not found at %s; using default interaction_mode=%s",
            config_path,
            DEFAULT_INTERACTION_MODE,
        )
        return DEFAULT_INTERACTION_MODE

    try:
        data = yaml.safe_load(config_path.read_text()) or {}
    except yaml.YAMLError as exc:  # pragma: no cover
        log.warning(
            "voice.yaml parse failed (%s); using default interaction_mode=%s",
            exc,
            DEFAULT_INTERACTION_MODE,
        )
        return DEFAULT_INTERACTION_MODE

    mode = data.get("interaction_mode")
    if mode is None:
        log.info(
            "voice.yaml has no `interaction_mode` key; using default %s",
            DEFAULT_INTERACTION_MODE,
        )
        return DEFAULT_INTERACTION_MODE

    mode_str = str(mode).strip().lower()
    if mode_str not in ALLOWED_MODES:
        log.warning(
            "voice.yaml interaction_mode=%r unknown (allowed: %s); using default %s",
            mode,
            list(ALLOWED_MODES),
            DEFAULT_INTERACTION_MODE,
        )
        return DEFAULT_INTERACTION_MODE
    return mode_str
