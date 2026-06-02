# [total] PPT 삽입용 정보 — 전체 프로젝트 통합 뷰

> **프로젝트**: **omni-kit**
> **한 줄 소개**: AI Agent 기반 지능형 협동 로봇·온로봇 그리퍼 제어 플랫폼

---

## 1. 프로젝트 비전

> 티칭 펜던트 없이 **자연어 음성**으로 산업용 협동로봇팔을 제어한다.
> **LLM Agent**가 명령을 해석·계획·도구 호출하여 작업을 수행하고,
> **비전(RealSense D415)** 으로 객체를 인식·자동 파지하며,
> **웹 콘솔**이 펜던트를 대체한다.

| 카테고리 | 표현 |
|---|---|
| 정체성 | 음성 + 비전 + LLM tool-use + 산업용 로봇 제어의 **end-to-end 통합 플랫폼** |
| 차별점 | 하나의 코드베이스로 **여러 로봇팔(UR5 / TM30s / UR12e / Dobot…)** 흡수 가능한 추상화 |
| 운영 가치 | PolyScope 펜던트 의존성 제거, **현장 작업자도 자연어로 가르치고 실행**하는 협동 자동화 |

---

## 2. 8개 파트 한눈 매핑

| 파트 | 위치 | 핵심 책임 | 기술 |
|---|---|---|---|
| **web-front** | `web/frontend/`, `web/frontend-mobile/` | 데스크톱·모바일 운영 콘솔 | React 19 + Vite 6 + TS 5.9, three.js + urdf-loader, WebAuthn, STOMP |
| **web-backend** | `web/backend/` | 인증·권한·도메인 + MQTT/WS 허브 | Spring Boot 3.5.14 (Java 21), JPA, Redis, MQTT, WebSocket, WebAuthn |
| **web-infra** | `deploy/`, `docker-compose*.yml`, `nginx/`, `mosquitto/` | Blue/Green 무중단 배포 + 단일 EC2 운영 | NGINX, Jenkins, PostgreSQL16(+pgvector), Redis7, Mosquitto2 |
| **robot-infra** | `omni_kit/src/{interfaces,core,apps,web}` | ROS2 인터페이스·추상화·통합 launch·MQTT bridge | ROS2 Humble, colcon, `voice_robot_interfaces`(msg6/srv15/action3) |
| **vision** | `omni_kit/src/vision/{realsense_bringup,object_detector,pcl_object_detector}` | RGB-D 박스 디텍터 + hand-eye calibration | RealSense D415, OpenCV, PCL, ROS2 |
| **stt-llm-tts** | `omni_kit/src/voice/{audio_gateway,stt_node,llm_agent,tts_node}` | 음성 → LLM tool → 로봇 → TTS | faster-whisper, Claude Sonnet 4.5 via SSAFY GMS, edge-tts, Silero VAD |
| **robotics** | `omni_kit/src/robots/ur5/*` + `core/robot_arm_base` | UR5 + OnRobot 실 제어 (Pilz / RTDE / cartesian 3 트랙) | MoveIt2 Pilz, External Control URCap, ur_rtde, Modbus |
| **total** | 본 문서 | 전체 비전·통합 흐름·시연 시나리오 | — |

---

## 3. 시스템 아키텍처 (한 페이지)

```
┌────────────────────────────────────────────────────────────────────────┐
│ 사용자 (현장 작업자 · 매니저 · 관리자)                                 │
│  - 마이크 / 갤럭시 탭 / 데스크톱 브라우저 / 폰 브라우저                │
└──────────────────┬─────────────────────────────────────┬───────────────┘
                   │                                     │
   ┌───────────────▼──────────────┐         ┌────────────▼─────────────┐
   │ 음성 트랙 (로봇 PC)          │         │ 웹 트랙 (EC2)             │
   │ ─────────────────────────── │         │ ───────────────────────── │
   │ audio_gateway (Silero VAD)   │         │ NGINX (TLS, HSTS, CSP)    │
   │ ↓                            │         │ ├─ web/frontend (React)   │
   │ stt_node (faster-whisper)    │         │ ├─ web/frontend-mobile    │
   │ ↓                            │         │ ├─ spring-blue/green      │
   │ llm_agent (Claude 4.5 + tool)│         │ └─ ai-agent-blue/green    │
   │ ↓                  ↓         │         │      ↑                    │
   │ tts_node      web_bridge     │         │ PostgreSQL16 + pgvector   │
   │ (edge-tts)         │  MQTT   │         │ Redis 7                   │
   └────────────────────┼─────────┘         │ Mosquitto 2 (1883 / 9001) │
                        │                   └───────┬──────────────────┘
                        │ omnikit/{robot_id}/{cmd,evt}/*                │
                        └───────────────────────────┘
                                    │
   ┌────────────────────────────────▼─────────────────────────────────┐
   │ 로봇 도메인 (omni_kit ROS2 워크스페이스)                          │
   │ ──────────────────────────────────────────────────────────────── │
   │  voice_robot_interfaces  ←  단일 contract (msg / srv / action)   │
   │  core: robot_arm_base ABC, scenario_runner, safety_guard         │
   │  robots/ur5: ur5_ext_control (Pilz) · ur5_rtde_control           │
   │              ur5_waypoint_controller · onrobot_gripper_service    │
   │  vision: object_detector + realsense_bringup + pcl 디텍터        │
   │  apps/ur5_voice_app: 단일 통합 launch (phase1_mvp.launch.py)     │
   └──────────────────────┬───────────────────────────────────────────┘
                          │  RTDE / Modbus / External Control URCap
                ┌─────────▼──────────┐
                │ UR5 CB3 + 2FG7     │
                │ + RealSense D415   │
                └────────────────────┘
```

---

## 4. 데이터·제어 흐름 (사용자 발화 한 번의 풀 사이클)

```
1. 사용자 발화 ("A좌표에서 B좌표로 옮겨줘")
2. audio_gateway VAD endpoint detection → /audio/utterance
3. stt_node faster-whisper → /voice/transcript (Utterance.msg)
4. llm_agent
   ├─ stop_keyword 매칭? → 그러면 LLM 우회 + emergency_stop 직접
   ├─ confirm_keyword 매칭? → confirm_q로 라우팅
   └─ 그 외 → SSAFY GMS(Claude Sonnet 4.5) tool-use 호출
       ├─ confirm_with_user("...옮기는 거 맞을까요?")
       ├─ tts_node → 스피커 출력 + 화면 모달 동시 발사
       └─ 사용자 응답 ("응") 수신 후
           ├─ run_program(program_name="A_to_B")
           │    ↓
           │   tool_clients → ROS2 srv/action
           │    ↓
           │   ur5_ext_control(/ur5/run_program → /ur5/move_to_pose Pilz)
           │    ↓
           │   onrobot_gripper_service → OnRobot 2FG7 grip
           │    ↓
           │   UR5 실 모션 (1번 → 5번)
           ├─ /llm/conversation publish → web_bridge → MQTT evt/conversation
           │    ↓
           │   Spring Boot LlmConversationWsHandler → WS → 웹 챗 스티커
           └─ tts_node "작업 끝났어요." 발화
```

→ **음성 종료부터 모션 시작까지 ≤ 3 s** (AC-2 자동 로깅).

---

## 5. 통과 마커 (개발 단계 요약)

| 단계 | 일자 | 산출물 |
|---|---|---|
| **Phase 1 MVP** | 2026-04-30 ✅ | UR5 실기 + 마이크 + LLM + TTS 통합 시연 통과. 12 발화 시나리오 전부 정합 |
| **Phase 1.5-α** | 2026-05-01 ✅ | 시연 자동화: 6 Terminal → 1 launch. yaml-driven 4-tier launch 우선순위. LLM warm-up 1160 ms |
| **Phase 1.5-β** | 2026-05-02 ✅ | Docker 컨테이너화 — 동료 PC `git pull` 직후 즉시 진입. 환경 의존성 0 |
| **Phase 1.5+** | Day 13 부분 통과 | STT 트랙 CPU 포팅 + device 자동 감지 (GPU/CPU dual 진입) |
| **Phase 2** | 2026-05-08~12 ✅ | 시나리오 v3→v7 진화 + 트랙 A 통합 + Day 13 정적 페르소나(safe/fast) 분기 |
| **Phase 3** | 진행 | 비전 통합 (vision_picking + LLM tool 연계) |
| **Phase 4** | 2026-05-06 ✅ + 2026-05-14 ✅ | Dobot CR5V V4 SDK 진입 통과, standalone repo 분리 통과 |

---

## 6. 핵심 시연 시나리오 v9 (`Final_Scenario.md` 요약)

### 6.1 사전 셋업
- 2×2 Right Zig + Left Zig, 검정 블럭 3개 배치.
- 발표 앞부분: A → B 픽플레이스 사전 티칭·시연 영상 재생.
- AI Agent wake-up + **"빠른 모드"** 선택.

### 6.2 시연 단계

| # | 사용자 | AI Agent |
|---|---|---|
| 1 | (시연 환경) vision detection publish 시작 | — |
| 2 | "A좌표에서 B좌표로 옮겨줘." | `run_program("A_to_B")` 실행 → 홈 복귀 → "작업 끝났어요." |
| 3 | (정상 범위 바깥 블럭 1개 추가) | — |
| 4 | — | **자율 감지·발화**: "정상 범위 바깥에 블럭 보여요. 작업영역 밖으로 치울까요, 빈 슬롯에 정리할까요?" + RGB-D 모니터 popup |
| 5 | "정상 범위 바깥 블럭을 1번 블럭 위에 올려줘." | `select_vision_block("outside")` + `run_program("stack_outside_on_1")` |
| 6 | "1번 블럭을 4번 위치로 옮기는 프로그램 만들어줘." | — |
| 7 | — | confirm_with_options: 4번 블럭 치우기 vs 쌓아올리기 |
| 8 | "쌓아올려줘." | "프로그램 이름?" |
| 9-10 | "stack_1to4로 저장해줘." | `save_program` |
| 11-13 | "1번 반복해줘." | `confirm_with_user` + `run_program` |
| 14 | "1번 블럭 위치를 좌표 O, 기존 좌표 X를 좌표 P로 저장." | `save_waypoint × 2` (vision:block_1 / X) |
| 15 | "좌표 O→P pick&place를 vision_program으로 저장해줘." | `save_program("vision_program", source=O, target=P)` |
| 16 | "vision_program을 1번 실행해줘." | `confirm_with_user + run_program` |
| 17 | "수고했어. 이번 세션에 어떤 일을 했지?" | **세션 요약 발화** (4 작업 정리) |

→ **음성 + 비전 + LLM 자율 발화 + program 동적 작성 + 세션 메모리**가 한 흐름에 묶이는 데모.

---

## 7. 다층 안전망 (전 영역 종합)

| 레이어 | 메커니즘 | 트리거 | 효과 |
|---|---|---|---|
| L1 | 펜던트 물리 E-Stop | 사람 | 즉시 정지 |
| L2 | PolyScope 안전 한계 (속도/힘/관절) | 프레임워크 | 자동 protective stop |
| L3 | `safety_guard_node` workspace bound | 명령 검증 | reject |
| L4 | LLM 시스템 프롬프트 안전 규칙 | 추론 | refuse + 설명 |
| L5 | `Confirm.srv` 듀얼 채널 (TTS + 모달) | 위험 명령 전 | 사용자 승인 |
| L6 | 음성 "멈춰" → graceful stop | STT 매칭 | LLM 우회 직접 |
| L7 | driver 안전 패턴 (반환값 검사 / SafetyMode 확인 / 거짓 success 금지) | 실 driver 호출 | silent 실패 차단 |
| L8 | Backend advisory lock (robotId) + idempotency | 중복 명령 | 자원 경합 차단 |
| L9 | 단일 세션(WS 4401 SUPERSEDED) + device 화이트리스트 | 보안 | 세션 takeover |

---

## 8. 성능·성공 기준 (Phase 1 MVP)

| AC | 기준 | 측정 |
|---|---|---|
| AC-1 | 시나리오 4단계(이동→파지→이동→놓기) **3회 연속 성공** | 시연 영상 |
| AC-2 | End-to-end latency (음성 종료 → 모션 시작) **≤ 3 s** | 자동 로깅 |
| AC-3 | 한국어 30문장 인식률 **≥ 90%** | STT 평가 스크립트 |
| AC-4 | 모호 표현 → 명확화 질문 **100% 트리거** | 수동 테스트 |
| AC-5 | 시연 중 **충돌·protective stop 0회** | 영상 + 로그 |
| AC-6 | "멈춰" → graceful stop **≤ 1.5 s** | 자동 로깅 |
| AC-7 | URSim·실기 **둘 다** 동일 코드로 동작 | 시연 |

---

## 9. 인증·운영 단면

### 9.1 사용자 역할
- **admin** — 사이트 전체 권한, 첫 admin device 자동 승인.
- **manager** — 본인 그룹 범위, device APPROVED 필수.
- **operator (worker)** — 본인 작업, 모바일 화면 전용.

### 9.2 인증 다층
- Password (BCrypt 12) + TOTP + WebAuthn (Yubico, FIDO2 패스키).
- JWT access 15분 / refresh 30일 sliding.
- 단기 5분 5회 / 장기 24h 30회 잠금.

### 9.3 운영 — 단일 EC2 + Blue/Green
- 0초 다운타임 — NGINX upstream 한 줄 + reload.
- Jenkins `last-pipeline-sha` 마커로 변경 영역만 빌드 + 실패 시 자동 누락분 복구.
- 운영 broker: `k14s303.p.ssafy.io`.

---

## 10. 팀·역할

| 역할 | 담당 |
|---|---|
| 음성 4 노드 (audio_gateway, stt, llm_agent, tts) + 코어 통합 | 정지용 (ssafy) |
| UR5 driver + core 협력 (`ur5_arm_driver`, `ur5_gripper_driver`) | 손동완 |
| Vision R&D (`realsense_bringup`, `object_detector`) | 김경한 |
| 웹 프런트 (모바일 포함) | 웹 개발자 1 |
| 웹 백엔드 (Spring Boot, MQTT bridge) | 웹 개발자 2 |

---

## 11. 발표·시연에서 강조할 7가지 메시지

1. **"펜던트 없는 협동 자동화"** — 자연어 한 문장으로 픽플레이스가 끝나고, 신규 프로그램이 즉석 저장된다.
2. **자율 감지 → 자율 발화** — 비전이 정상 범위 바깥 블럭을 잡으면 AI Agent가 먼저 묻는다 ("치울까요, 정리할까요?").
3. **결정성 + 안전 9 레이어** — Pilz PTP/LIN의 경로 결정성 + 펜던트~LLM~음성 stop까지 9중 방어망.
4. **단일 출처 contract** — `voice_robot_interfaces` 하나로 음성·웹·비전·로봇 driver 전부 같은 srv/msg/action을 공유.
5. **확장성** — 새 로봇은 `robots/<name>/` + `apps/<name>_voice_app/` 두 디렉토리만 추가하면 흡수.
6. **운영 안정성** — Blue/Green 0초 다운타임, SIMULATED ↔ REAL 동일 코드, mock-first 시연 안전망.
7. **end-to-end 한 화면에** — 웹 콘솔에서 3D URDF 뷰 + LLM 챗 스티커 + jog · waypoint · 실행이력이 한 뷰로 묶임.

---

## 12. 미해결·확장 후보

- **3차 MVP — AI Agent RAG**: pgvector `embeddings` + `agent_suggestions` 라이프사이클 (PENDING→ACCEPTED→generatedJobId 연결).
- **vision FoundationPose POC** — 별도 Jazzy 컨테이너에서 novel object 6D pose.
- **TM30s / UR12e / Dobot 본격 흡수** — `RobotArm` ABC 구현체 추가.
- **오프라인 ko_KR TTS(Piper) 도입** — 네트워크 의존성 제거.
- **운영 mosquitto** — anonymous 폐기, password_file + ACL.
- **컨테이너 레지스트리 도입** — 단일 EC2 한계를 넘어 다중화 대비.
