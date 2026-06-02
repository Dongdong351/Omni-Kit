#!/usr/bin/env bash
# EC2 최초 부트스트랩.
# 실행: sudo bash deploy/scripts/setup-ec2.sh
# 인프라_운영_가이드.md §3.14 기준.

set -euo pipefail

OMNIKIT_HOME="${OMNIKIT_HOME:-/opt/omnikit}"
OWNER_USER="${OWNER_USER:-ubuntu}"
OWNER_GROUP="${OWNER_GROUP:-ubuntu}"

# 1. 폴더 구조
sudo mkdir -p "${OMNIKIT_HOME}"/{compose,nginx/conf.d,nginx/upstream,nginx/ssl,frontend/blue,frontend/green,apps/spring/releases,apps/ai-agent/releases,env,scripts,data/postgres,data/postgres-init,data/redis,data/mqtt/config,data/mqtt/data,data/mqtt/log,data/prometheus,data/grafana,data/jenkins,prometheus,logs/nginx,logs/spring,logs/ai-agent,logs/deploy,logs/jenkins,backups/postgres,backups/nginx,backups/env}

# 2. 소유권
sudo chown -R "${OWNER_USER}:${OWNER_GROUP}" "${OMNIKIT_HOME}"

# 3. 프론트 current 심볼릭 (초기 blue 가리킴)
ln -sfn "${OMNIKIT_HOME}/frontend/blue" "${OMNIKIT_HOME}/frontend/current"

# 4. 활성 색상 초기값 (서비스별로 독립 운영)
echo blue | sudo tee "${OMNIKIT_HOME}/apps/spring/current-color"   >/dev/null
echo blue | sudo tee "${OMNIKIT_HOME}/apps/ai-agent/current-color" >/dev/null

# 5. mosquitto 기본 설정 (운영은 익명 비허용 + password file 권장)
if [[ ! -f "${OMNIKIT_HOME}/data/mqtt/config/mosquitto.conf" ]]; then
  cat <<'EOF' | sudo tee "${OMNIKIT_HOME}/data/mqtt/config/mosquitto.conf" >/dev/null
listener 1883
allow_anonymous false
password_file /mosquitto/config/passwd
persistence true
persistence_location /mosquitto/data/
log_dest stdout
EOF
  echo "[!] /opt/omnikit/data/mqtt/config/passwd 를 mosquitto_passwd 로 생성하세요:"
  echo "    docker run --rm -v ${OMNIKIT_HOME}/data/mqtt/config:/mosquitto/config eclipse-mosquitto:2 mosquitto_passwd -c -b /mosquitto/config/passwd <user> <pass>"
fi

# 6. Prometheus 최소 설정 (이후 scrape target 추가)
if [[ ! -f "${OMNIKIT_HOME}/prometheus/prometheus.yml" ]]; then
  cat <<'EOF' | sudo tee "${OMNIKIT_HOME}/prometheus/prometheus.yml" >/dev/null
global:
  scrape_interval: 15s

scrape_configs:
  - job_name: 'prometheus'
    static_configs:
      - targets: ['localhost:9090']
EOF
fi

echo
echo "[OK] ${OMNIKIT_HOME} 부트스트랩 완료."
echo
echo "다음 단계:"
echo "  1. ${OMNIKIT_HOME}/env 에 *.env 파일들을 deploy/env/*.example 복사 후 채우기"
echo "  2. ${OMNIKIT_HOME}/nginx, ${OMNIKIT_HOME}/compose, ${OMNIKIT_HOME}/scripts 에 deploy/ 자산 동기화"
echo "  3. Let's Encrypt 인증서 발급 후 ${OMNIKIT_HOME}/nginx/ssl/{fullchain,privkey}.pem 배치"
echo "  4. cd ${OMNIKIT_HOME}/compose && docker compose -f docker-compose.common.yml up -d"
