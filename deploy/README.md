# Omni-Kit 배포 자산 (`deploy/`)

운영 EC2(단일 서버 + Docker Compose) 배포에 필요한 코드 자산.
실제 동작은 EC2에서 진행하며, 본 디렉토리의 자산이 EC2의 `/opt/omnikit/`로 동기화된다.

자세한 배경/설계는 `docs/인프라_운영_가이드.md` 참조.

---

## 디렉토리 구조

```
deploy/
├── compose/
│   ├── docker-compose.common.yml      # 공용 인프라 (nginx/postgres/redis/mqtt/jenkins)
│   ├── docker-compose.blue.yml        # spring-blue + ai-agent-blue
│   ├── docker-compose.green.yml       # 동일 구조의 green 세트
│   └── docker-compose.monitoring.yml  # prometheus + grafana (기본 활성 권장)
├── nginx/
│   ├── nginx.conf                  # main config (gzip, log_format, websocket map)
│   ├── conf.d/omnikit.conf         # 80→443 리다이렉트, TLS, /agent → ai-agent, 그 외 → spring
│   └── upstream/
│       ├── spring-active.conf      # 활성 서버 한 줄 (Blue/Green 전환 시 이 파일만 sed)
│       └── ai-agent-active.conf
├── env/                            # 모두 *.example. 운영에선 .env로 복사 후 채워서 EC2의 /opt/omnikit/env 에 둠 (git 제외)
├── scripts/
│   ├── setup-ec2.sh                # 최초 EC2 부트스트랩 (폴더/심볼릭/초기 색상)
│   ├── deploy.sh                   # Jenkins가 호출. 단일 서비스 Blue→Green 교체
│   ├── switch-active.sh            # NGINX upstream 교체 + reload
│   ├── healthcheck.sh              # docker healthcheck status가 healthy 될 때까지 대기
│   ├── rollback.sh                 # 활성 색상을 직전으로 되돌림
│   ├── backup-db.sh                # PostgreSQL pg_dump (cron 등록 권장)
│   └── cleanup-old-images.sh       # 미사용 이미지/컨테이너 정리
└── Jenkinsfile                     # GitLab push → Jenkins 파이프라인 (build/push/deploy/smoke)
```

루트에는 `.gitlab-ci.yml`(compose lint + dockerfile lint)가 있다.

---

## 배포 흐름 (요약)

```
GitLab push (main/develop)
        │
        ▼  webhook
   Jenkins (EC2 동거)
        │
        ├─ git checkout
        ├─ image_tag = YYYYMMDD-HHMMSS-<git_short>
        ├─ deploy/* → /opt/omnikit/* rsync (deploy 변경 시)
        ├─ docker login → docker build → docker push (변경된 서비스만)
        ├─ /opt/omnikit/scripts/deploy.sh <svc> <tag>
        │     ├─ 반대 색상 컨테이너 pull + up
        │     ├─ healthcheck.sh (docker health 대기)
        │     └─ switch-active.sh (NGINX upstream 교체 + reload)
        └─ smoke test (/health, /actuator/health, /agent/health)
              └─ 실패 시 post.failure 에서 rollback.sh 자동 호출
```

서비스(spring/ai-agent)별로 활성 색상이 독립이다. 한 번에 한 서비스만 전환되어도 안전.

> STT는 Tauri 클라이언트에 임베드되어 서버 컨테이너 없음 — 인프라_운영_가이드의 "로컬 STT 분리형" 시나리오. 서버 부담 감소.

---

## 첫 EC2 부트스트랩 절차

EC2에서 ubuntu 사용자 기준.

### 1. 사전 준비 (EC2에 SSH)
```bash
sudo apt update && sudo apt install -y docker.io docker-compose-plugin git rsync
sudo usermod -aG docker ubuntu      # 재로그인 필요
```

### 2. 저장소 클론 + 부트스트랩
```bash
sudo mkdir -p /opt/omnikit && sudo chown ubuntu:ubuntu /opt/omnikit
cd ~ && git clone https://lab.ssafy.com/s14-final/S14P31S303.git
cd S14P31S303
sudo bash deploy/scripts/setup-ec2.sh
```

### 3. 환경변수 채우기 (git에 올리지 않음)
```bash
cd /opt/omnikit/env
for f in ~/S14P31S303/deploy/env/*.example; do
  base=$(basename "$f" .example)
  cp "$f" "$base"
done
# 각 .env 의 CHANGE_ME 값을 실제 비밀번호로 교체
vim postgres.env spring.env redis.env jenkins.env monitoring.env mqtt.env
```

### 4. deploy 자산을 운영 위치로 복사
```bash
cd ~/S14P31S303
rsync -a deploy/compose/   /opt/omnikit/compose/
rsync -a deploy/nginx/     /opt/omnikit/nginx/
rsync -a deploy/scripts/   /opt/omnikit/scripts/
chmod +x /opt/omnikit/scripts/*.sh
```

### 5. TLS 인증서 발급 (Let's Encrypt, certbot)
```bash
sudo apt install -y certbot
sudo certbot certonly --standalone -d omnikit.example.com -d jenkins.omnikit.example.com -d grafana.omnikit.example.com
# /etc/letsencrypt/live/<domain>/{fullchain,privkey}.pem 을
sudo cp /etc/letsencrypt/live/omnikit.example.com/fullchain.pem /opt/omnikit/nginx/ssl/
sudo cp /etc/letsencrypt/live/omnikit.example.com/privkey.pem  /opt/omnikit/nginx/ssl/
```
갱신 시 자동 복사하려면 `/etc/letsencrypt/renewal-hooks/deploy/copy-omnikit.sh` 작성 + `nginx -s reload`.

### 6. MQTT 비밀번호 파일 생성 (가이드 §보안)
```bash
docker run --rm -v /opt/omnikit/data/mqtt/config:/mosquitto/config eclipse-mosquitto:2 \
  mosquitto_passwd -c -b /mosquitto/config/passwd omnikit <password>
```
`mosquitto.conf`는 setup-ec2.sh가 이미 `allow_anonymous false` + `password_file` 설정으로 생성.

### 7. 공용 인프라 + 모니터링 기동
```bash
cd /opt/omnikit/compose
docker compose -f docker-compose.common.yml -f docker-compose.monitoring.yml up -d
docker compose ps
```
배포전략 설계서 §1.3(실시간 모니터링 유지) 요건상 Prometheus/Grafana 는 평상시 활성을 기본으로 한다. RAM 부족 발견 시에만 비활성 검토.

### 8. Jenkins 초기 셋업 (브라우저)
- `https://jenkins.omnikit.example.com` 접속 (또는 EC2 IP:8081)
- 초기 admin password: `docker exec jenkins cat /var/jenkins_home/secrets/initialAdminPassword`
- 권장 플러그인 + 다음 추가 설치:
  - GitLab, GitLab API, Pipeline, Docker Pipeline, Credentials Binding, AnsiColor, Timestamper
- Credentials 등록:
  - `gitlab-registry` (Username/Password): SSAFY GitLab 계정 또는 deploy token
  - `gitlab-webhook` (Secret text): GitLab webhook secret
- Pipeline 잡 생성:
  - SCM: GitLab repo URL, 브랜치 `main`/`develop`
  - Script Path: `deploy/Jenkinsfile`
- GitLab 측 webhook 설정: `https://jenkins.omnikit.example.com/project/<job>` + secret

### 9. 첫 수동 빌드 (Jenkins UI)
- "Build Now" 클릭. Stage View 에서 build/push/deploy/smoke 통과 확인.
- 실패 시 Console Output 확인 후 `deploy/` 코드 수정 → push → 재빌드.

### 10. 이후
- main 브랜치 push 시 자동 빌드+배포.
- 백업은 cron에 `/opt/omnikit/scripts/backup-db.sh` 등록 (예: 매일 03:00).
- 디스크 정리는 cron에 `/opt/omnikit/scripts/cleanup-old-images.sh` 등록 (예: 매주 일요일).

---

## Blue/Green 수동 운영

### 현재 활성 색상 확인
```bash
cat /opt/omnikit/apps/spring/current-color
cat /opt/omnikit/apps/ai-agent/current-color
```

### 수동 배포 (Jenkins 없이)
```bash
export REGISTRY=lab.ssafy.com:5050/s14-final/S14P31S303
/opt/omnikit/scripts/deploy.sh spring   20260422-153000-a1b2c3d
/opt/omnikit/scripts/deploy.sh ai-agent 20260422-153000-a1b2c3d
```

### 롤백
```bash
/opt/omnikit/scripts/rollback.sh spring
```
이전 색상 컨테이너가 살아있어야 함. cleanup-old-images.sh 직후엔 롤백 불가.

---

## 16GB EC2 메모리 가이드 (단일 EC2 16GB, 추가 EC2 불가)

`docs/배포전략_설계서.md`는 Spring 단일 기준 ~8~9GB / 16GB 를 가정. 우리는 Spring + AI Agent를 각각 Blue/Green으로 운영하고 STT는 Tauri 클라이언트에 임베드(서버 컨테이너 없음). **EC2 추가가 불가능**하므로 16GB 안에서 모두 수용한다.

### 적용된 컨테이너 메모리 한도

`mem_limit`는 hard cap (초과 시 OOM kill), `mem_reservation`은 soft floor.

| 컨테이너 | reservation | limit | 적용된 절제 |
|---|---|---|---|
| nginx | 64m | 256m | — |
| postgres | 1g | 2g | `shared_buffers=512MB, work_mem=8MB, max_connections=100` |
| redis | 256m | 768m | `--maxmemory 512mb --maxmemory-policy allkeys-lru` |
| mqtt | 64m | 256m | — |
| jenkins | 768m | 2g | `JAVA_OPTS=-Xmx1500m` |
| spring-{color} | 1g | 2g | `JAVA_TOOL_OPTIONS=-XX:MaxRAMPercentage=75` (cgroup 인지 → 자동 heap ≈1.5GB) |
| ai-agent-{color} | 256m | 768m | — (FastAPI + Gemini API 호출 중심) |
| **prometheus** (활성) | 512m | 1.5g | retention 14d / 5GB |
| **grafana** (활성) | 192m | 512m | — |
| **합계 (단일 색상 + 모니터링)** | **~4.1g** | **~10g** | + OS/Docker 2.5g |

### 시나리오별 RAM (모니터링 활성 기본)

`deploy.sh` 가 **한 번에 한 서비스만 색상 전환**되도록 설계되어 있어 "모든 서비스가 동시에 두 벌" 시나리오는 발생하지 않는다.

| 상황 | limit (이론 최대) | 여유 |
|---|---|---|
| 평상시 (단일 색상 + 모니터링) | ~12.5g | 3.5g |
| 배포 중 (spring 두 벌) | ~14.5g | 1.5g |
| 배포 중 + Jenkins 빌드 피크 | ~15.5g | 0.5g — **임계 직전** |

배포 + 빌드 피크가 동시에 발생하면 0.5GB 여유라 빠듯하지만, Jenkins 빌드는 보통 push 직후 시작되고 deploy.sh 의 healthcheck 대기(60s)와 겹치는 시점이 짧아 실제 동시 피크는 제한적.

### 배포전략 설계서 §1 무중단 요건과의 매핑

- E-Stop 상시 가용: `/api/...` (spring) 색상 전환 시 NGINX upstream만 reload → 기존 연결 유지 ✅
- 레시피 반복 실행: 동일 ✅
- 실시간 모니터링: WebSocket(`/api/...` 의 ws 업그레이드)도 기존 연결 유지 ✅
- 운영 메트릭/대시보드: Prometheus + Grafana 기본 활성 → 작업자 모니터링 채널 확보 ✅

### RAM 부족 발견 시 우선순위 (EC2 추가 없이)

1. **Jenkins 빌드 시점만 활성** — 평상시 `docker compose stop jenkins`. push 트리거 받기 전 `start`. **1.5~2GB 절약** (가장 큰 효과)
2. **Prometheus retention 7d / 2GB** — `--storage.tsdb.retention.time=7d --storage.tsdb.retention.size=2GB` 로 다운. ~0.5GB 절약
3. **PostgreSQL `shared_buffers` 절제** — 512MB → 256MB. 캐시 hit ratio 떨어지지만 가능
4. **Spring `-Xmx` 추가 제한** — 1g → 768m (heap 부족 시 GC 부담 증가)
5. **모니터링 비활성** — 마지막 수단 (배포전략 설계서 §1.3 모니터링 요건과 충돌하므로 권장 안 함)

### 모니터링 명령
```bash
docker stats --no-stream            # 컨테이너별 실시간 RAM
free -h                             # 호스트 전체
journalctl -k | grep -i 'killed process'   # OOM kill 발생 여부
```

---

## 로컬 개발 (Hot reload 유지)

`docs/기능명세서/로컬_인프라_계획.md`가 **앱 컨테이너화는 hot reload 차단으로 비권장**이라 명시했다. 운영(EC2) 컨테이너화와 별개로, **로컬 개발 시에는 앱을 IDE에서 직접 실행**하는 게 빠르다.

`backend/src/main/resources/application.yml`은 모든 호스트/시크릿값이 `${ENV:기본값}` 형태로, 기본값이 `localhost`다. 환경변수 없이 `./gradlew bootRun` 으로 띄우면 로컬 docker compose의 postgres/redis/mqtt 에 그대로 붙는다.

권장 로컬 흐름:
```bash
# 인프라 3종만 도커
docker compose -f docker-compose.yml up -d postgres redis mosquitto

# 백엔드는 IDE에서 (hot reload, Spring DevTools 자동 재시작)
cd backend && ./gradlew bootRun

# AI Agent 서버도 IDE에서 (uvicorn --reload)
cd ai-agent && uvicorn main:app --reload --port 8001
# STT는 Tauri 클라이언트에 임베드되어 서버 처리 없음
```

통합 검증이 필요할 때만 `docker compose up -d --build` 로 모든 컨테이너 통째로 띄움.

---

## 운영 원칙 (요약)

- `/opt/omnikit/data` 는 Blue/Green 전환 대상 아님 → 절대 삭제 금지
- `/opt/omnikit/env` 는 git에 올리지 않음 (`.env.example`만 git 관리)
- 운영 compose에서 이미지 태그 `latest` 금지 — 항상 immutable 태그
- 한 서비스만 변경 시 그 서비스만 색상 전환 (다른 서비스의 색상은 유지)
- MQTT 명령 소비자는 Blue/Green 동시 활성화 금지 (가이드 §2.4)

---

## 알려진 한계 / 추후 개선

- **롤링 배포 모드 미구현** — 설계서 §4 의 대안. RAM 부족이 실제 발견되면 `deploy.sh` 에 `--mode rolling` 추가 (단일 컨테이너 교체, 수십 초 단절 발생). 1차 MVP에선 ai-agent가 Recipe 매핑 위주로 가벼워 블루그린만으로 충분
- **Prometheus scrape target 미정의** — Spring Boot Actuator(`/actuator/prometheus`), NGINX exporter, node_exporter 등 추가 필요 (`/opt/omnikit/prometheus/prometheus.yml`)
- **Grafana 대시보드 provisioning 미설정** — 첫 활성 후 UI에서 수동으로 datasource 등록
- **Jenkins Configuration as Code (JCasC) 미적용** — 현재는 UI 셋업
- **DB 마이그레이션 도구 미정** (Flyway/Liquibase 등) — 현재는 `schema_postgres.sql` 1회 init 만 가능
- **Frontend Blue/Green 스크립트** (`deploy-frontend.sh`) 는 Frontend 도입 시 추가 필요
- **MQTT 명령 소비자** 가 추후 백엔드에서 분리되면 Blue/Green 동시 활성 금지 정책 별도 적용 필요
