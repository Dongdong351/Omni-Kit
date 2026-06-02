#!/usr/bin/env python3
"""omnikit/+/cmd/+ + omnikit/+/evt/event 풀 payload watcher.

사용 (컨테이너 안):
  export MQTT_PASSWORD=<broker password>
  python3 /tmp/cmd_watch.py

backend가 발행하는 cmd payload 전체 + cmd 회신 evt를 indent JSON으로 출력.
frontend 매핑 디버그용 — 보내진 값과 web_bridge가 받은 값을 비교할 때.
"""
import os
import sys
import json
import time

import paho.mqtt.client as mqtt

BROKER, PORT = "k14s303.p.ssafy.io", 443
USER = "omnikit"
PW = os.environ.get("MQTT_PASSWORD", "")
if not PW:
    print("set MQTT_PASSWORD env var first (export MQTT_PASSWORD=...)", file=sys.stderr)
    sys.exit(1)


def on_connect(c, u, flags, rc):
    print(f"[{time.strftime('%H:%M:%S')}] connected rc={rc}", flush=True)
    c.subscribe("omnikit/+/cmd/+", qos=1)
    c.subscribe("omnikit/+/evt/event", qos=1)
    print("[sub] omnikit/+/cmd/+ , omnikit/+/evt/event", flush=True)


def on_msg(c, u, m):
    ts = time.strftime("%H:%M:%S")
    print(f"\n[{ts}] {m.topic}")
    try:
        print(json.dumps(json.loads(m.payload), indent=2, ensure_ascii=False))
    except Exception:
        print("(raw)", m.payload[:500])
    print("---", flush=True)


c = mqtt.Client(
    callback_api_version=mqtt.CallbackAPIVersion.VERSION1,
    client_id=f"cmd-watch-{int(time.time())}",
    transport="websockets",
)
c.ws_set_options(path="/mqtt")
c.tls_set()
c.username_pw_set(USER, PW)
c.on_connect = on_connect
c.on_message = on_msg
c.connect(BROKER, PORT)
c.loop_forever()
