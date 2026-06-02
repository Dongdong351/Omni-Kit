"""GMS gateway client wrapper for the llm_agent node.

The SSAFY GMS proxy speaks the Anthropic Messages API. We do NOT call
api.anthropic.com directly — this session's per-conversation context
locks us to:

  base_url   https://gms.ssafy.io/gmsapi/api.anthropic.com
  api_key    env var GMS_KEY (single source — no ANTHROPIC_API_KEY fallback,
             that was an explicit user instruction)
  model      claude-sonnet-4-5-20250929

A trailing-/v1 quirk has been observed in some Anthropic SDK versions
when the base URL already contains the proxy prefix. If the first call
hits 404 we transparently retry once with /v1 appended.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from anthropic import Anthropic, APIStatusError, NotFoundError


DEFAULT_BASE_URL = "https://gms.ssafy.io/gmsapi/api.anthropic.com"
DEFAULT_MODEL = "claude-sonnet-4-5-20250929"

log = logging.getLogger(__name__)


def load_dotenv_if_present(extra_paths: Iterable[Path] = ()) -> None:
    """Load the project root .env (and any caller-supplied paths) once.

    Silent no-op when python-dotenv is not installed — env vars set in the
    shell still take precedence in that case.
    """
    try:
        from dotenv import load_dotenv  # type: ignore
    except ImportError:
        log.warning("python-dotenv not installed; skipping .env autoload")
        return
    candidates = [Path(__file__).resolve().parents[5] / ".env", *extra_paths]
    for p in candidates:
        if p.is_file():
            load_dotenv(p, override=False)
            log.info("loaded env file: %s", p)


@dataclass
class GmsConfig:
    api_key: str
    base_url: str
    model: str


def _read_config() -> GmsConfig:
    api_key = os.environ.get("GMS_KEY")
    if not api_key:
        raise RuntimeError(
            "GMS_KEY is not set. Put it in the project root .env "
            "(`GMS_KEY=<your key>`) or export it in the shell. "
            "ANTHROPIC_API_KEY is intentionally NOT used as a fallback."
        )
    base_url = os.environ.get("GMS_BASE_URL", DEFAULT_BASE_URL)
    model = os.environ.get("GMS_MODEL", DEFAULT_MODEL)
    return GmsConfig(api_key=api_key, base_url=base_url, model=model)


class GmsClient:
    """Thin wrapper around `anthropic.Anthropic`.

    Same surface as the SDK plus:
      * .messages_create(...)  — calls Messages API with /v1 fallback.
      * .model                 — the configured default model.
    """

    def __init__(self, cfg: GmsConfig | None = None) -> None:
        load_dotenv_if_present()
        self._cfg = cfg or _read_config()
        self._client = Anthropic(api_key=self._cfg.api_key, base_url=self._cfg.base_url)
        self._fallback_client: Anthropic | None = None
        self._tried_v1 = False

    # ------------------------------------------------------------------
    @property
    def model(self) -> str:
        return self._cfg.model

    @property
    def base_url(self) -> str:
        return self._cfg.base_url

    # ------------------------------------------------------------------
    def messages_create(self, **kwargs):
        kwargs.setdefault("model", self._cfg.model)
        try:
            return self._client.messages.create(**kwargs)
        except (NotFoundError, APIStatusError) as exc:
            status = getattr(exc, "status_code", None)
            if status != 404 or self._tried_v1:
                raise
            v1_url = self._cfg.base_url.rstrip("/") + "/v1"
            log.warning(
                "GMS messages.create returned 404 at %s — retrying once with %s",
                self._cfg.base_url, v1_url,
            )
            self._fallback_client = Anthropic(api_key=self._cfg.api_key, base_url=v1_url)
            self._tried_v1 = True
            self._client = self._fallback_client
            return self._client.messages.create(**kwargs)


def smoke_test() -> int:
    """Standalone smoke entry — sends '안녕' and prints the response."""
    logging.basicConfig(level=logging.INFO, format="[%(levelname)s] %(name)s: %(message)s")
    try:
        client = GmsClient()
    except RuntimeError as exc:
        print(f"[FAIL] config: {exc}")
        return 1
    print(f"[OK]  GMS client ready: base_url={client.base_url} model={client.model}")
    try:
        resp = client.messages_create(
            max_tokens=64,
            system="간결하게 한국어로 한 문장만 답해.",
            messages=[{"role": "user", "content": "안녕"}],
        )
    except Exception as exc:
        print(f"[FAIL] messages.create: {type(exc).__name__}: {exc}")
        return 1
    text = "".join(
        block.text for block in resp.content if getattr(block, "type", None) == "text"
    )
    print(f"[OK]  reply: {text!r}")
    print(f"      stop_reason={resp.stop_reason} ; usage={resp.usage}")
    return 0


if __name__ == "__main__":
    raise SystemExit(smoke_test())
