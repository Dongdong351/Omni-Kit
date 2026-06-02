#!/usr/bin/env python3
"""omnikit/{serial}/evt/status payload에서 joint 6축 + TCP 좌표만 한 줄로.

사용 (컨테이너 안):
  export MQTT_PASSWORD=<broker password>
  python3 /tmp/joint_watch.py [robot_id]

robot_id default = 2019350996. 10Hz로 흘러내림 (cmd 결과 시각 확인용).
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

ROBOT_ID = sys.argv[1] if len(sys.argv) > 1 else "2019350996"


def on_connect(c, u, flags, rc):
    topic = f"omnikit/{ROBOT_ID}/evt/status"
    print(f"[{time.strftime('%H:%M:%S')}] connected rc={rc}, sub {topic}", flush=True)
    c.subscribe(topic, qos=0)


def on_msg(c, u, m):
    try:
        d = json.loads(m.payload).get("payload", {})
        j = d.get("currentJointAngles", {})
        ts = time.strftime("%H:%M:%S")
        line = (
            "[%s] j1=%+7.2f j2=%+7.2f j3=%+7.2f j4=%+7.2f j5=%+7.2f j6=%+7.2f  "
            "TCP=(%+8.2f,%+8.2f,%+8.2f)  rot=(%+7.2f,%+7.2f,%+7.2f)  motion=%s"
        ) % (
            ts,
            j.get("j1", 0), j.get("j2", 0), j.get("j3", 0),
            j.get("j4", 0), j.get("j5", 0), j.get("j6", 0),
            d.get("currentPosX", 0), d.get("currentPosY", 0), d.get("currentPosZ", 0),
            d.get("currentRotX", 0), d.get("currentRotY", 0), d.get("currentRotZ", 0),
            d.get("motionState", ""),
        )
        print(line, flush=True)
    except Exception:
        pass


c = mqtt.Client(
    callback_api_version=mqtt.CallbackAPIVersion.VERSION1,
    client_id=f"joint-watch-{int(time.time())}",
    transport="websockets",
)
c.ws_set_options(path="/mqtt")
c.tls_set()
c.username_pw_set(USER, PW)
c.on_connect = on_connect
c.on_message = on_msg
c.connect(BROKER, PORT)
c.loop_forever()
