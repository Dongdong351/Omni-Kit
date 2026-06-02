#!/usr/bin/env bash
# start_ursim.sh — URSim CB3 컨테이너 띄우기
#
# 호스트의 docker daemon에 직접 띄움 (voice_robot 컨테이너 안에서는 docker binary
# 없어서 실행 불가). 컨테이너 IP 192.168.56.101 고정, `ursim_net` 브리지 네트워크
# 사용. ext_control sim.launch.py의 robot_ip 기본값과 일치.
#
# 사용:
#   ./scripts/start_ursim.sh                # 띄움. 이미 떠있으면 no-op
#   URSIM_NAME=ursim2 ./scripts/start_ursim.sh    # 별도 이름으로
#   docker stop ursim                       # 정지 (--rm이라 자동 제거됨)
#
# 환경:
#   - 호스트에 docker + ursim_net 네트워크. 없으면 자동 생성
#   - voice_robot이 호스트 network이라 192.168.56.101 routable (docker-compose.voice.yml)
#
# 검증:
#   curl -s -o /dev/null -w '%{http_code}\n' http://192.168.56.101:6080/vnc.html  → 200
#   PolyScope VNC: http://192.168.56.101:6080/vnc.html
#   ext_control 동작 위해선 PolyScope에서 External Control program 실행 필요 (펜던트 ▶)
set -u

NAME="${URSIM_NAME:-ursim}"
NET="${URSIM_NET:-ursim_net}"
IP="${URSIM_IP:-192.168.56.101}"
SUBNET="${URSIM_SUBNET:-192.168.56.0/24}"
IMAGE="${URSIM_IMAGE:-universalrobots/ursim_cb3:3.14.3}"

# ── 이미 살아있으면 종료 ─────────────────────────────────────────────
if docker ps --filter "name=^${NAME}$" --format '{{.Names}}' | grep -qx "${NAME}"; then
  echo "[info] ursim already running:"
  docker ps --filter "name=^${NAME}$" --format '  {{.Names}}\t{{.Status}}\t{{.Ports}}'
  echo "[info] VNC: http://${IP}:6080/vnc.html"
  exit 0
fi

# ── 종료된 stale 컨테이너 있으면 제거 ───────────────────────────────
if docker ps -a --filter "name=^${NAME}$" --format '{{.Names}}' | grep -qx "${NAME}"; then
  echo "[info] removing stale container '${NAME}'"
  docker rm -f "${NAME}" >/dev/null
fi

# ── 네트워크 없으면 생성 ─────────────────────────────────────────────
if ! docker network inspect "${NET}" >/dev/null 2>&1; then
  echo "[info] creating network '${NET}' (subnet ${SUBNET})"
  docker network create --subnet "${SUBNET}" "${NET}" >/dev/null
fi

# ── ursim 컨테이너 실행 ─────────────────────────────────────────────
echo "[info] starting ${IMAGE} as '${NAME}' @ ${IP}"
docker run --rm -d \
  --name "${NAME}" \
  --net "${NET}" --ip "${IP}" \
  -p 30001-30004:30001-30004 -p 29999:29999 \
  "${IMAGE}" >/dev/null

# ── 부팅 대기 (PolyScope JVM 시작까지 ~20~30초) ─────────────────────
echo "[info] waiting for PolyScope (30001 RTDE 포트 open)..."
for i in $(seq 1 30); do
  if docker exec voice_robot bash -lc \
       "python3 -c \"import socket; s=socket.socket(); s.settimeout(1.0); s.connect(('${IP}', 30001)); s.close()\"" \
       2>/dev/null; then
    echo "[ok] ursim reachable at ${IP}:30001 after ${i}s"
    echo ""
    echo "  VNC:        http://${IP}:6080/vnc.html"
    echo "  PolyScope:  펜던트에서 External Control program 실행 (▶ Play)"
    echo "  ext_control sim.launch.py: 자동 connect (이미 띄워둔 launch는 retry 중이면 곧 연결)"
    exit 0
  fi
  sleep 1
done

echo "[warn] 30s 동안 PolyScope 응답 없음. docker logs ursim 확인" >&2
docker ps --filter "name=^${NAME}$" --format '  {{.Names}}\t{{.Status}}' >&2
exit 1
