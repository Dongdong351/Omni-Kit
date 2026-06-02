#!/usr/bin/env python3
"""llm_smoke — fire a single Korean command at the GMS gateway and pretty-print
which tool the model picked.

Usage:
  python3 scripts/stt_eval/llm_smoke.py "1번 위치로 이동해"
  python3 scripts/stt_eval/llm_smoke.py "내려놔" "파지해"   # multiple, sequential

This intentionally does NOT spin up a ROS2 node — that lives in the
llm_agent node itself (priority 4-c). This script verifies steps 4-a + 4-b
in isolation: GMS connectivity + tool schema selection.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

# Allow running before the package is colcon-installed.
PKG = Path(__file__).resolve().parents[2] / "omni_kit/src/voice/llm_agent"
sys.path.insert(0, str(PKG))

from llm_agent.gms_client import GmsClient  # noqa: E402
from llm_agent.system_prompt import build_system_prompt  # noqa: E402
from llm_agent.tool_schemas import all_tools  # noqa: E402


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 1

    client = GmsClient()
    tools = all_tools()
    sys_prompt = build_system_prompt(
        waypoints=["1번", "2번"],
        pose="unknown (mock)",
        scenario="none",
    )
    print(f"== llm_smoke ==  model={client.model}  tools={len(tools)}\n")

    for utt in argv[1:]:
        print(f"--- user: {utt!r}")
        resp = client.messages_create(
            max_tokens=256,
            system=sys_prompt,
            tools=tools,
            messages=[{"role": "user", "content": utt}],
        )
        print(f"    stop_reason={resp.stop_reason}")
        for block in resp.content:
            t = getattr(block, "type", None)
            if t == "text":
                print(f"    text: {block.text!r}")
            elif t == "tool_use":
                print(f"    tool_use: {block.name}({json.dumps(block.input, ensure_ascii=False)})")
            else:
                print(f"    other ({t}): {block!r}")
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
