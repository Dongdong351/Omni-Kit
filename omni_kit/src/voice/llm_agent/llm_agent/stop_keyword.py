"""stop_keyword — load + match voice.yaml `stop_keywords`.

PROJECT_BRIEF §12.3: a transcript that contains any stop keyword bypasses
the LLM entirely and triggers EmergencyStop directly. Implemented here as
a substring match (after stripping/lowering Korean is unaffected). The
config file is `omni_kit/config/voice.yaml`; if it is missing or has no
`stop_keywords` key we fall back to a hard-coded list and warn.
"""

from __future__ import annotations

import logging
from pathlib import Path

DEFAULT_STOP_KEYWORDS = ("멈춰", "스톱", "정지")

log = logging.getLogger(__name__)


def load_stop_keywords(config_path: Path | None = None) -> tuple[str, ...]:
    if config_path is None:
        # voice.yaml at omni_kit/config/voice.yaml relative to repo root.
        config_path = Path(__file__).resolve().parents[5] / "omni_kit/config/voice.yaml"
    try:
        import yaml  # type: ignore
    except ImportError:
        log.warning("pyyaml missing; using default stop keywords")
        return DEFAULT_STOP_KEYWORDS

    if not config_path.is_file():
        log.warning(
            "voice.yaml not found at %s; using default stop keywords", config_path,
        )
        return DEFAULT_STOP_KEYWORDS

    try:
        data = yaml.safe_load(config_path.read_text()) or {}
    except yaml.YAMLError as exc:  # pragma: no cover
        log.warning("voice.yaml parse failed (%s); using defaults", exc)
        return DEFAULT_STOP_KEYWORDS

    keywords = data.get("stop_keywords")
    if not keywords:
        log.warning(
            "voice.yaml has no `stop_keywords` key; using defaults %s",
            list(DEFAULT_STOP_KEYWORDS),
        )
        return DEFAULT_STOP_KEYWORDS
    if not isinstance(keywords, list):
        log.warning("voice.yaml `stop_keywords` is not a list; using defaults")
        return DEFAULT_STOP_KEYWORDS
    return tuple(str(k) for k in keywords)


def matches_stop(transcript: str, keywords: tuple[str, ...]) -> str | None:
    """Return the first matching keyword, or None."""
    if not transcript:
        return None
    norm = transcript.strip()
    for kw in keywords:
        if kw and kw in norm:
            return kw
    return None
