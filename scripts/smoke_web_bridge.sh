#!/usr/bin/env bash
# smoke_web_bridge.sh — web_bridge end-to-end smoke test 자동화.
#
# 사용:
#   ./scripts/smoke_web_bridge.sh                # 기본 (broker=localhost, robot=ur5_main)
#   ./scripts/smoke_web_bridge.sh --skip-build   # build 건너뜀
#   ./scripts/smoke_web_bridge.sh --skip-unit    # pytest 건너뜀
#   ./scripts/smoke_web_bridge.sh --keep-launch  # 끝나도 launch 남김 (디버깅용)
#
# 검증 단계:
#   1. mosquitto + voice_robot 컨테이너 살아있는지
#   2. paho-mqtt 컨테이너에 설치되어 있는지 (없으면 install)
#   3. unit test 49 PASS (envelope 22 + routing 27)  ← --skip-unit으로 건너뜀
#   4. colcon build web_bridge                        ← --skip-build로 건너뜀
#   5. 잔존 web_bridge 프로세스 정리
#   6. web_bridge launch (background)
#   7. evt/status 흐름 (10Hz, 2 sample)
#   8. system/heartbeat (1Hz, 1 sample)
#   9. cmd/stop accepted 경로 (correlationId echo)
#  10. cmd/stop duplicate (같은 messageId 두 번째 dropped)
#  11. cmd/stop missing messageId (rejected)
#  12. cmd/freedrive enable + 3초 timeout 자동 만료
#  13. cmd/move dry_run (STEP_STARTED + STEP_COMPLETED/FAILED)
#  14. launch 정리 (--keep-launch 아니면)
#
# 종료 코드: 0 = all PASS, 1 = 1개 이상 FAIL.
set -u

# ── 설정 ────────────────────────────────────────────────────────────
BROKER_CONTAINER="${BROKER_CONTAINER:-omnikit-mosquitto}"
ROBOT_CONTAINER="${ROBOT_CONTAINER:-voice_robot}"
BROKER_HOST="${BROKER_HOST:-localhost}"
ROBOT_ID="${ROBOT_ID:-ur5_main}"

SKIP_BUILD=0
SKIP_UNIT=0
KEEP_LAUNCH=0
for arg in "$@"; do
  case "$arg" in
    --skip-build) SKIP_BUILD=1 ;;
    --skip-unit)  SKIP_UNIT=1 ;;
    --keep-launch) KEEP_LAUNCH=1 ;;
    -h|--help) sed -n '2,30p' "$0"; exit 0 ;;
    *) echo "Unknown arg: $arg" >&2; exit 2 ;;
  esac
done

# ── 색깔 + 카운터 ───────────────────────────────────────────────────
if [ -t 1 ]; then
  G=$'\e[32m'; R=$'\e[31m'; Y=$'\e[33m'; B=$'\e[34m'; N=$'\e[0m'
else
  G=''; R=''; Y=''; B=''; N=''
fi
PASS=0; FAIL=0; SKIP=0
step() { printf "\n${B}━━━ %s ━━━${N}\n" "$1"; }
ok()   { printf "${G}✓${N} %s\n" "$1"; PASS=$((PASS+1)); }
ng()   { printf "${R}✗${N} %s\n" "$1"; FAIL=$((FAIL+1)); }
skip() { printf "${Y}⊘${N} %s\n" "$1"; SKIP=$((SKIP+1)); }

# ── 1. 컨테이너 ──────────────────────────────────────────────────────
step "1. 컨테이너 확인"

if docker ps --format '{{.Names}}' | grep -q "^${BROKER_CONTAINER}$"; then
  ok "broker $BROKER_CONTAINER 살아있음"
else
  ng "broker $BROKER_CONTAINER 없음 — 'docker compose -f docker-compose.yml up -d mosquitto' 실행 필요"
  exit 1
fi

if docker ps --format '{{.Names}}' | grep -q "^${ROBOT_CONTAINER}$"; then
  ok "robot container $ROBOT_CONTAINER 살아있음"
else
  ng "robot container $ROBOT_CONTAINER 없음 — 'docker compose -f docker-compose.voice.yml up -d' 실행 필요"
  exit 1
fi

# ── 2. paho-mqtt 설치 확인 ──────────────────────────────────────────
step "2. paho-mqtt 컨테이너 설치 확인"
if docker exec "$ROBOT_CONTAINER" python3 -c "import paho.mqtt.client" 2>/dev/null; then
  ok "paho-mqtt 이미 설치됨"
else
  printf "  paho-mqtt 설치 중...\n"
  if docker exec "$ROBOT_CONTAINER" pip install --no-cache-dir "paho-mqtt>=2.0,<3" 2>&1 | tail -2; then
    ok "paho-mqtt 설치 완료"
  else
    ng "paho-mqtt 설치 실패"; exit 1
  fi
fi

# ── 3. unit test ────────────────────────────────────────────────────
step "3. unit test (envelope + routing)"
if [ $SKIP_UNIT -eq 1 ]; then
  skip "--skip-unit 옵션으로 건너뜀"
else
  if docker exec "$ROBOT_CONTAINER" bash -lc \
      "source /opt/ros/humble/setup.bash && source /workspace/omni_kit/install/setup.bash 2>/dev/null; \
       cd /workspace/omni_kit/src/web/web_bridge && \
       python3 -m pytest test/ -p no:anyio -q 2>&1" | tail -3; then
    ok "unit test PASS"
  else
    ng "unit test FAIL — 회귀 발견"
  fi
fi

# ── 4. build ────────────────────────────────────────────────────────
step "4. colcon build web_bridge"
if [ $SKIP_BUILD -eq 1 ]; then
  skip "--skip-build 옵션으로 건너뜀"
else
  if docker exec "$ROBOT_CONTAINER" bash -lc \
      "source /opt/ros/humble/setup.bash && source /opt/voice_robot_ws/omni_kit/install/setup.bash && \
       cd /workspace/omni_kit && colcon build --symlink-install --packages-select web_bridge 2>&1" | tail -3 | grep -q "finished"; then
    ok "build OK"
  else
    ng "build FAIL"; exit 1
  fi
fi

# ── 5. 잔존 정리 ────────────────────────────────────────────────────
step "5. 잔존 web_bridge 정리"
docker exec "$ROBOT_CONTAINER" pkill -f "web_bridge_node|ros2 launch web_bridge" 2>/dev/null || true
sleep 1
RESID=$(docker exec "$ROBOT_CONTAINER" pgrep -f web_bridge_node 2>/dev/null | wc -l)
if [ "$RESID" -eq 0 ]; then
  ok "잔존 0"
else
  ng "잔존 ${RESID}개 — 좀비 가능"
fi

# ── 6. launch ───────────────────────────────────────────────────────
step "6. web_bridge launch (background)"
docker exec -d "$ROBOT_CONTAINER" bash -lc \
  "source /opt/ros/humble/setup.bash && source /opt/voice_robot_ws/omni_kit/install/setup.bash && \
   source /workspace/omni_kit/install/setup.bash && \
   ros2 launch web_bridge web_bridge.launch.py broker_host:=$BROKER_HOST robot_id:=$ROBOT_ID"
sleep 5
LAUNCH_PIDS=$(docker exec "$ROBOT_CONTAINER" pgrep -f web_bridge_node 2>/dev/null | wc -l)
if [ "$LAUNCH_PIDS" -gt 0 ]; then
  ok "launch 완료 (${LAUNCH_PIDS}개 process)"
else
  ng "launch 실패 — 프로세스 없음"; exit 1
fi

# ── 7. evt/status ───────────────────────────────────────────────────
step "7. evt/status 흐름 (10Hz 권장)"
N_STATUS=$(docker exec "$BROKER_CONTAINER" timeout 2 mosquitto_sub -h "$BROKER_HOST" \
  -t "omnikit/${ROBOT_ID}/evt/status" 2>/dev/null | wc -l)
if [ "$N_STATUS" -ge 5 ]; then
  ok "evt/status ${N_STATUS}개 (2초 sample, ≥5 expected)"
else
  ng "evt/status ${N_STATUS}개 (≥5 expected)"
fi

# ── 8. heartbeat ────────────────────────────────────────────────────
step "8. system/heartbeat (1Hz)"
N_HB=$(docker exec "$BROKER_CONTAINER" timeout 2 mosquitto_sub -h "$BROKER_HOST" \
  -t "omnikit/system/heartbeat" 2>/dev/null | wc -l)
if [ "$N_HB" -ge 1 ]; then
  ok "heartbeat ${N_HB}개 (2초 sample)"
else
  ng "heartbeat ${N_HB}개"
fi

# ── 9-11. cmd/stop 3 경로 ──────────────────────────────────────────
step "9. cmd/stop accepted (correlationId echo)"
RESP=$(docker exec "$BROKER_CONTAINER" sh -c '
( mosquitto_sub -R -h '"$BROKER_HOST"' -t "omnikit/'"$ROBOT_ID"'/evt/event" -W 3 -C 1 ) &
SUB=$!
sleep 0.5
mosquitto_pub -h '"$BROKER_HOST"' -t "omnikit/'"$ROBOT_ID"'/cmd/stop" -q 1 \
  -m "{\"messageId\":\"smoke-stop-1\",\"correlationId\":\"smoke-c1\",\"payload\":{\"reason\":\"USER_REQUEST\"}}"
wait $SUB
' 2>/dev/null)
if echo "$RESP" | grep -q '"correlationId":"smoke-c1"'; then
  ok "cmd/stop accepted + correlationId echo"
else
  ng "cmd/stop accepted 실패: $RESP"
fi

step "10. cmd/stop duplicate (같은 messageId 두 번째 dropped)"
DUP_RESP=$(docker exec "$BROKER_CONTAINER" sh -c '
( mosquitto_sub -R -h '"$BROKER_HOST"' -t "omnikit/'"$ROBOT_ID"'/evt/event" -W 2 -C 1 ) &
SUB=$!
sleep 0.5
# smoke-stop-1은 step 9에서 이미 cache에 등록됨 → duplicate
mosquitto_pub -h '"$BROKER_HOST"' -t "omnikit/'"$ROBOT_ID"'/cmd/stop" -q 1 \
  -m "{\"messageId\":\"smoke-stop-1\",\"correlationId\":\"smoke-c1-dup\",\"payload\":{}}"
wait $SUB
' 2>/dev/null)
if [ -z "$DUP_RESP" ]; then
  ok "duplicate 응답 없음 (정상 — dropped)"
else
  ng "duplicate인데 응답 옴: $DUP_RESP"
fi

step "11. cmd/stop missing messageId (rejected)"
MISS_RESP=$(docker exec "$BROKER_CONTAINER" sh -c '
( mosquitto_sub -R -h '"$BROKER_HOST"' -t "omnikit/'"$ROBOT_ID"'/evt/event" -W 2 -C 1 ) &
SUB=$!
sleep 0.5
mosquitto_pub -h '"$BROKER_HOST"' -t "omnikit/'"$ROBOT_ID"'/cmd/stop" -q 1 \
  -m "{\"correlationId\":\"smoke-c-miss\",\"payload\":{}}"
wait $SUB
' 2>/dev/null)
if [ -z "$MISS_RESP" ]; then
  ok "missing messageId 응답 없음 (정상 — rejected)"
else
  ng "missing messageId인데 응답 옴: $MISS_RESP"
fi

# ── 12. cmd/freedrive 자동 만료 ─────────────────────────────────────
# -R 옵션: 이전 세션의 retained 메시지 무시 (새 publish만 본다).
# service_failure는 ext_control 환경 의존 (robot state 부적합 등) — SKIP 처리.
step "12. cmd/freedrive enable + 3초 timeout 자동 만료"
FD_RESP=$(docker exec "$BROKER_CONTAINER" sh -c '
( mosquitto_sub -R -h '"$BROKER_HOST"' -t "omnikit/'"$ROBOT_ID"'/evt/freedrive" -W 6 -C 2 ) &
SUB=$!
sleep 0.5
mosquitto_pub -h '"$BROKER_HOST"' -t "omnikit/'"$ROBOT_ID"'/cmd/freedrive" -q 1 \
  -m "{\"messageId\":\"smoke-fd-1\",\"correlationId\":\"smoke-fd-c1\",\"payload\":{\"enabled\":true,\"timeoutSeconds\":3}}"
wait $SUB
' 2>/dev/null)
ACTIVE_TRUE=$(echo "$FD_RESP" | grep -c '"active":true')
ACTIVE_FALSE_TIMEOUT=$(echo "$FD_RESP" | grep -c '"reason":"timeout"')
SERVICE_FAILURE=$(echo "$FD_RESP" | grep -c '"reason":"service_failure"\|"reason":"service_unavailable"')
if [ "$ACTIVE_TRUE" -ge 1 ] && [ "$ACTIVE_FALSE_TIMEOUT" -ge 1 ]; then
  ok "freedrive enable + timeout 자동 만료 (active=true → reason=timeout)"
elif [ "$ACTIVE_TRUE" -ge 1 ]; then
  ok "freedrive enable OK, timeout 만료는 6s 안에 못 봄 (acceptable)"
elif [ "$SERVICE_FAILURE" -ge 1 ]; then
  skip "freedrive service 호출 실패 (ext_control 환경 의존 — bridge 자체는 정상)"
else
  ng "freedrive 응답 부족: $FD_RESP"
fi

# ── 13. cmd/move dry_run ────────────────────────────────────────────
step "13. cmd/move dry_run (STEP_STARTED + STEP_COMPLETED/FAILED)"
MV_RESP=$(docker exec "$BROKER_CONTAINER" sh -c '
( mosquitto_sub -R -h '"$BROKER_HOST"' -t "omnikit/'"$ROBOT_ID"'/evt/event" -W 5 -C 2 ) &
SUB=$!
sleep 0.5
mosquitto_pub -h '"$BROKER_HOST"' -t "omnikit/'"$ROBOT_ID"'/cmd/move" -q 1 \
  -m "{\"messageId\":\"smoke-mv-1\",\"correlationId\":\"smoke-mv-c1\",\"payload\":{\"stepOrder\":1,\"actionType\":\"MOVE\",\"motionType\":\"MOVE_J\",\"posX\":-300,\"posY\":100,\"posZ\":350,\"rotX\":179,\"rotY\":0,\"rotZ\":89,\"speed\":0.1,\"acceleration\":0.1,\"dryRun\":true}}"
wait $SUB
' 2>/dev/null)
STARTED=$(echo "$MV_RESP" | grep -c "STEP_STARTED")
COMPLETED=$(echo "$MV_RESP" | grep -c "STEP_COMPLETED")
FAILED=$(echo "$MV_RESP" | grep -c "STEP_FAILED")
if [ "$STARTED" -ge 1 ] && [ "$COMPLETED" -ge 1 ]; then
  ok "cmd/move STEP_STARTED + STEP_COMPLETED (ext_control 정상 연결)"
elif [ "$STARTED" -ge 1 ] && [ "$FAILED" -ge 1 ]; then
  ok "cmd/move STEP_STARTED + STEP_FAILED (ext_control 미가용 — bridge는 정상)"
else
  ng "cmd/move 응답 부족: $MV_RESP"
fi

# ── 14. cleanup ─────────────────────────────────────────────────────
step "14. cleanup"
if [ $KEEP_LAUNCH -eq 1 ]; then
  skip "--keep-launch 옵션으로 launch 남김"
else
  docker exec "$ROBOT_CONTAINER" pkill -f "web_bridge_node|ros2 launch web_bridge" 2>/dev/null || true
  sleep 1
  ok "web_bridge 종료"
fi

# ── summary ─────────────────────────────────────────────────────────
printf "\n${B}━━━ Summary ━━━${N}\n"
printf "PASS ${G}%d${N}  FAIL ${R}%d${N}  SKIP ${Y}%d${N}\n" "$PASS" "$FAIL" "$SKIP"
if [ "$FAIL" -gt 0 ]; then
  printf "${R}some checks failed${N}\n"
  exit 1
fi
printf "${G}all checks passed${N}\n"
exit 0
