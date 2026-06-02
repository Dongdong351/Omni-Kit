#!/usr/bin/env bash
# restore_env.sh — 재부팅 후 web_mqtt_bridge 검증 환경 한 번에 복구.
#
# 호스트 docker daemon에서 ursim + voice_robot + mosquitto 띄우고 paho-mqtt까지
# 재설치. 모든 컨테이너 동작 확인 후 다음 단계(launch) 안내 출력.
#
# 사용:
#   ./scripts/restore_env.sh
#
# 멱등:
#   - 이미 떠있는 컨테이너는 건드리지 않음
#   - paho-mqtt도 이미 설치되어 있으면 skip
set -u

cd "$(dirname "$0")/.."

echo "=== [1/4] ursim ===================================================="
./scripts/start_ursim.sh || exit 1

echo ""
echo "=== [2/4] mosquitto + voice_robot (docker-compose) ================="
# docker-compose.yml에 mosquitto. docker-compose.voice.yml에 voice_robot.
if ! docker ps --filter "name=^omnikit-mosquitto$" --format '{{.Names}}' | grep -qx omnikit-mosquitto; then
  echo "[info] starting mosquitto"
  docker compose -f docker-compose.yml up -d mosquitto >/dev/null 2>&1
else
  echo "[info] mosquitto already running"
fi

if ! docker ps --filter "name=^voice_robot$" --format '{{.Names}}' | grep -qx voice_robot; then
  echo "[info] starting voice_robot"
  docker compose -f docker-compose.voice.yml up -d >/dev/null 2>&1
else
  echo "[info] voice_robot already running"
fi

echo ""
echo "=== [3/4] paho-mqtt (voice_robot 안) ==============================="
if docker exec voice_robot python3 -c "import paho.mqtt.client" 2>/dev/null; then
  echo "[ok] paho-mqtt already installed"
else
  echo "[info] installing paho-mqtt"
  docker exec voice_robot pip install --no-cache-dir "paho-mqtt>=2.0,<3" 2>&1 | tail -2
fi

echo ""
echo "=== [4/4] 컨테이너 상태 ============================================"
docker ps --format '  {{.Names}}\t{{.Status}}' | grep -E 'ursim|voice_robot|mosquitto'

echo ""
echo "=== ready ==========================================================="
echo "  VNC (PolyScope):  http://192.168.56.101:6080/vnc.html"
echo "  External Control program: 펜던트에서 ▶ Play 누르기"
echo ""
echo "  다음 단계 (각각 별 터미널):"
echo "    Term-A bringup:"
echo "      docker exec voice_robot bash -lc \\"
echo "        \"source /workspace/omni_kit/install/setup.bash && \\"
echo "         ros2 launch ur5_ext_control sim.launch.py launch_rviz:=false\""
echo ""
echo "    실로봇이면 robot_ip만 바꿈:"
echo "      docker exec voice_robot bash -lc \\"
echo "        \"source /workspace/omni_kit/install/setup.bash && \\"
echo "         ros2 launch ur5_ext_control bringup.launch.py robot_ip:=192.168.1.11 launch_rviz:=false\""
echo ""
echo "    Term-B web_bridge:"
echo "      docker exec voice_robot bash -lc \\"
echo "        \"source /workspace/omni_kit/install/setup.bash && \\"
echo "         ros2 launch web_bridge web_bridge.launch.py robot_id:=ur5_main\""
echo ""
echo "    Term-C mosquitto_sub (status 빼고 evt만):"
echo "      docker exec omnikit-mosquitto mosquitto_sub -h localhost \\"
echo "        -t 'omnikit/+/evt/event' \\"
echo "        -t 'omnikit/+/evt/freedrive' \\"
echo "        -t 'omnikit/+/evt/safety' -v"
echo ""
echo "  검증 시나리오: docs/mqtt_bridge/validation_scenarios.md"
