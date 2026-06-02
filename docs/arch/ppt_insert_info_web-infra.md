# [web-infra] PPT 삽입용 정보

> **프로젝트**: omni-kit — AI Agent 기반 지능형 협동 로봇·온로봇 그리퍼 제어 플랫폼
> **파트 범위**: 단일 EC2 + Docker Compose 운영, Blue/Green 무중단 배포, NGINX·MQTT broker·PostgreSQL·Redis·Jenkins CI/CD

---

## 1. 한 줄 요약

**단일 EC2 위에 Docker Compose로 띄운 Blue/Green 무중단 배포 파이프라인**.
NGINX upstream `*-active.conf` 파일 한 줄만 바꾸고 reload하는 방식으로 0초 다운타임 전환을 달성하고, Jenkins가 develop 푸시를 받으면 변경 영역만 골라 이미지 태그(`YYYYMMDD-HHMMSS-<sha>`)를 immutable 빌드한다.

---

## 2. 전체 토폴로지

```
                ┌──────────────────────────────────────────┐
                │  Internet (HTTPS only, HSTS 31536000)    │
                └──────────────────────────┬───────────────┘
                                           ▼
                                    ┌─────────────┐
                                    │  NGINX      │ ─── /health, certbot acme
                                    │  TLS 1.2/3  │
                                    └──────┬──────┘
       ┌───────────────────┬───────────────┼──────────────┬─────────────────┐
       ▼                   ▼               ▼              ▼                 ▼
  /api/* spring     /api/agent/*       /              /ws/*             /mqtt
  spring_active     ai_agent_active   frontend(SPA)   spring(WSS)       mosquitto(WSS)
       │                   │               │              │                 │
   spring-blue        ai-agent-blue        │         spring-blue            │
   spring-green       ai-agent-green       │         spring-green           │
       │                   │               │              │                 │
       └─────────── omnikit-net (docker bridge) ──────────┘                 │
                              │                                              │
              ┌──────────────┬┴───────────────┬───────────────┐              │
              ▼              ▼                ▼               ▼              ▼
        PostgreSQL16    Redis 7          Mosquitto 2      Prometheus    Robot PCs
        (pgvector)      (Lettuce)        1883 / 9001(WS)   /Grafana    (omni_kit ROS2)
```

---

## 3. 컨테이너 인벤토리

### 3.1 공용 인프라 (Blue/Green 전환 대상 외) — `deploy/compose/docker-compose.common.yml`

| 컨테이너 | 이미지 | 자원 |
|---|---|---|
| `nginx` | `nginx:1.27-alpine` | 256m / 64m |
| `postgres` | `pgvector/pgvector:pg16` (shared_buffers=512MB) | 2g / 1g |
| `redis` | `redis:7-alpine` (maxmemory 512mb, allkeys-lru, requirepass) | 768m / 256m |
| `mqtt` (mosquitto) | `eclipse-mosquitto:2` (1883 TCP + 9001 WS) | — |
| `prometheus` / `grafana` | 모니터링 | — |
| `jenkins` | CI 호스트 dockerd 공유 | — |

### 3.2 Blue/Green 애플리케이션 — `docker-compose.blue.yml` / `docker-compose.green.yml`

| 컨테이너 | 색 구분 | 환경 |
|---|---|---|
| `spring-blue`, `spring-green` | `APP_COLOR=blue/green`, `MaxRAMPercentage=75`, G1GC | 2g / 1g |
| `ai-agent-blue`, `ai-agent-green` | FastAPI + Gemini API | 768m / 256m |

각 컨테이너는 `current-color` 파일을 RO 마운트해 **활성 색만 MQTT 연결** (동일 client ID 중복 접속·session takeover 폭풍 차단).

---

## 4. Blue/Green 무중단 전환

### 4.1 절차

1. Jenkins가 새 이미지 빌드 → 비활성 색(`*-green`) `docker compose up -d`.
2. 컨테이너 헬스체크 12회 통과 (`/actuator/health` `UP`) → 활성 후보 승격.
3. `/etc/nginx/upstream/spring-active.conf` 한 줄을 `spring-blue` ↔ `spring-green`으로 교체.
4. `nginx -s reload` → 신규 커넥션은 새 색으로, 기존 keep-alive는 자연 종료.
5. `/opt/omnikit/apps/spring/current-color` 파일 갱신 → MQTT 어댑터가 새 색에서만 broker 연결.
6. 실패 시 `frontend-rollback.sh` / `deploy.sh rollback` → 즉시 이전 색 복원.

### 4.2 NGINX 단면

- TLS 1.2/1.3 + Let's Encrypt(certbot deploy hook이 `/opt/omnikit/nginx/ssl` 갱신).
- HSTS · X-Frame-Options · X-Content-Type-Options · Referrer-Policy 일괄 설정.
- **CSP**: `script-src 'self' 'wasm-unsafe-eval'` — whisper.cpp WebAssembly STT 옵션 대비.
- `connect-src 'self' wss://$host` — WebSocket·MQTT WSS만 허용.
- `frame-ancestors 'none'` — clickjacking 방어.

---

## 5. CI/CD — Jenkins 파이프라인 (`deploy/Jenkinsfile`)

| 단계 | 핵심 동작 |
|---|---|
| Develop only | `develop` 브랜치 push만 실 배포. multibranch가 잡은 다른 브랜치는 컴파일만. |
| Checkout | git short SHA + timestamp 결합한 immutable `IMAGE_TAG` 생성. |
| Detect Changes | `last-pipeline-sha` 마커(EC2 파일) ↔ HEAD diff로 spring / ai-agent / frontend / sensevoice / deploy 5영역 중 변경 영역만 골라 빌드. 실패 시 마커 미전진 → 다음 빌드가 누락분 재감지. |
| Build | host dockerd 직접 사용(registry 미사용 — push/pull 왕복 불필요). |
| Deploy | 비활성 색에 `docker compose up -d` + healthcheck. |
| Switch | `switch-active.sh`로 NGINX upstream 파일 교체 + reload + current-color 파일 갱신. |
| Smoke / Rollback | 실패 자동 롤백, 마커 미전진. |

부속 스크립트(`deploy/scripts/`): `deploy.sh`, `frontend-deploy.sh`, `frontend-rollback.sh`, `switch-active.sh`, `rollback.sh`, `backup-db.sh`, `cleanup-old-images.sh`, `healthcheck.sh`, `setup-ec2.sh`.

---

## 6. 데이터 인프라

| 컴포넌트 | 구성 핵심 |
|---|---|
| PostgreSQL 16 | `pgvector` 확장(임베딩 RAG 대비) · shared_buffers 512MB · work_mem 8MB · max_connections 100 · `omni-kit.sql` 단일 출처 자동 init. |
| Redis 7 | maxmemory 512MB + `allkeys-lru` · AOF append-only · requirepass 필수. JWT blacklist · idempotency sliding window · MFA challenge TTL 5분 보관. |
| Mosquitto 2 | 1883(TCP) + 9001(WebSocket) 듀얼 listener. `acl.conf`로 토픽 권한 통제. 로컬은 anonymous, 운영은 password_file + ACL. |

---

## 7. 로봇 PC 컨테이너 (`Dockerfile`, `docker-compose.voice*.yml`)

- Base: `nvidia/cuda:12.6.3-cudnn-runtime-ubuntu22.04` (GPU 기본) — CPU 변형은 `--build-arg BASE_IMAGE=ubuntu:22.04` 단일 line 으로 분기.
- 4 layer 구성: apt(ROS2 Humble + portaudio + Pilz) → pip(`omni_kit/requirements.txt`) → vcs import 외부 ROS2 + rosdep + `post_vcs_import.sh` 패치 → colcon build 외부 패키지만 image 굽기. 자체 패키지는 host bind-mount로 라이브 개발 정합.
- Locale `ko_KR.UTF-8` 강제 (한국어 STT 토크나이즈 안정성).
- `docker-compose.voice.yml` (GPU baseline, `STT_DEVICE=auto` → CUDA 검출 시 cuda) + `docker-compose.voice.cpu.yml` (CPU, int8 compute) — 동일 image / 코드 / yaml profile로 환경 분기 자동.
- 통합 launch: `vsclean && ros2 launch ur5_voice_app phase1_mvp.launch.py` 한 줄.

---

## 8. 환경변수·시크릿 관리

- 루트 `.env.example` → `.env` 복제 후 `GMS_KEY`(SSAFY 게이트웨이 키)·`GEMINI_API_KEY`·`POSTGRES_PASSWORD`·`JWT_SECRET`·`REDIS_PASSWORD` 채움.
- 운영 EC2는 `/opt/omnikit/env/{common.env,spring.env,ai-agent.env,postgres.env,redis.env}` 분할 → compose `env_file:`로 주입.
- Docker compose는 동일 디렉토리 `.env`를 자동 로드. `.env`는 .gitignore.

---

## 9. 운영 자동화·모니터링

- `prometheus`·`grafana` 컨테이너(`docker-compose.monitoring.yml`).
- Spring Boot Actuator `/actuator/health` 헬스 + `wget grep '"status":"UP"'` healthcheck 12회 재시도.
- mosquitto healthcheck: `mosquitto_sub -t '$SYS/#' -C 1 -W 3`.
- Postgres healthcheck: `pg_isready`.
- Jenkins build retention 30개 + 30분 타임아웃.

---

## 10. 시연·발표에서 보여줄 포인트

1. **0초 다운타임 전환** — NGINX upstream 한 줄 교체 + reload, MQTT는 색 파일로 단일 인스턴스 보장.
2. **변경 영역만 빌드** — Jenkins `last-pipeline-sha` 마커로 빌드 실패 시 누락 영역이 다음 빌드에서 자동 복구.
3. **CSP `wasm-unsafe-eval`** — 향후 브라우저 STT 도입 대비를 인프라 단에서 미리 열어둠.
4. **단일 EC2 + Docker Compose**로 풀스택(웹 + AI + 로봇 bridge) 운영 — MVP 비용 최소화.
5. **PostgreSQL + pgvector**로 AI Agent RAG 3차 MVP까지 인프라 변경 없이 흡수 가능.

---

## 11. 향후 개선 후보

- 컨테이너 레지스트리 도입(이미지 immutable + EC2 다중화 대비).
- mosquitto 운영용 ACL + password_file 강제.
- Grafana 대시보드 템플릿 정리(로봇 status·MQTT 큐·Spring 메모리).
- Vault/SSM Parameter Store로 시크릿 외부화.
