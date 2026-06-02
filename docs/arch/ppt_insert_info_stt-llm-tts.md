# [stt-llm-tts] PPT 삽입용 정보

> **프로젝트**: omni-kit — AI Agent 기반 지능형 협동 로봇·온로봇 그리퍼 제어 플랫폼
> **파트 범위**: 음성 트랙 4-노드(`audio_gateway`, `stt_node`, `llm_agent`, `tts_node`) + SSAFY GMS 게이트웨이 + LLM tool use 라우팅 (`omni_kit/src/voice/`, `web/sensevoice/`)

---

## 1. 한 줄 요약

마이크 음성 → 한국어 STT → **Claude Sonnet 4.5 LLM tool-use** → ROS2 srv/action 호출 → TTS 응답이라는 end-to-end **자연어 로봇 제어 파이프라인**.
"멈춰" 같은 안전 키워드는 LLM을 우회해 직접 정지를 발사하고, multi-turn 컨텍스트로 "그렇게 해줘"/"아 다르게 해줘" 같은 자연 응답을 confirm/cancel로 매핑한다.

---

## 2. 파이프라인 한눈에

```
🎤 마이크
  │  PulseAudio default source (parecord 16 kHz s16le mono)
  ▼
[audio_gateway_node]  ◀── Silero VAD endpoint detection (32 ms / 512 samples)
  │  /audio/utterance  (UInt8MultiArray, 단일 utterance)
  ▼
[stt_node]            ◀── faster-whisper large-v3-turbo (CT2 4.7.1, GPU CUDA12)
  │  /voice/transcript (Utterance.msg)
  ▼
[llm_agent_node]      ◀── stop_keyword 매칭 시 LLM 우회 → emergency_stop 직접 발사
  │                   ◀── confirm_keyword (yes/no 자연 응답 매핑)
  │                   ◀── system_prompt v2 (interaction_mode safe/fast)
  │  SSAFY GMS  (https://gms.ssafy.io/gmsapi/api.anthropic.com)
  │  model = claude-sonnet-4-5-20250929
  │  tool_use loop (Anthropic Messages multi-turn)
  ▼
[tool_clients]  →  ROS2 srv/action (ur5_ext_control / set_gripper / move_to_pose)
                                                              │
                                                              ▼
                                                          [UR5 + OnRobot]
  │
  └─ ConversationMessage 발화: /llm/conversation (user / assistant)
                                ▼
                          web_bridge → MQTT evt/conversation → 웹 챗 UI

[tts_node]      ◀── /tts/text (LLM 응답 텍스트)
  │  edge-tts(ko_KR-*) → mp3 → ffmpeg → s16le 24 kHz → sounddevice
  │  /tts/spoken — 발화 완료 시점 신호 (confirm timer 정합용)
  ▼
🔊 스피커
```

---

## 3. 4-노드 상세

### 3.1 `audio_gateway_node`

- **캡처**: `parecord` PulseAudio default source (BLE HFP 다운샘플 회피 — 유선 헤드셋 mic).
- **VAD**: Silero VAD ONNX (faster-whisper 내장) — LSTM h/c state + 64-sample context를 청크 간 직접 캐리해 streaming 정확도 확보.
- **상태머신** (32 ms 단위): `IDLE → SPEAKING → SILENCE_TRAILING → IDLE`
  - Pre-roll deque로 발화 시작 절단 방지.
  - 최대 발화 지속 시간 도달 시 강제 finalize.
- 출력: `/audio/utterance` (`UInt8MultiArray`, 16 kHz int16 mono).
- 추가: `/audio/set_listening` 서비스로 listening 게이트 토글 (spacebar 핫키).

### 3.2 `stt_node`

- **모델**: faster-whisper `large-v3-turbo` (CTranslate2 4.7.1, CUDA 12 cuBLAS + cuDNN).
- **환경 분기**: `STT_DEVICE=auto` → `ctranslate2.get_cuda_device_count()`로 GPU/CPU 자동.
  - GPU: 0.25 ~ 0.38 s / 한 발화 (RTF 0.04~0.15).
  - CPU(EC2 t2.xlarge 대상): ~6 s / 한 발화, int8 compute.
- 외부 라이브러리 안전 패턴: transcribe 예외 / 빈 segment → `text=""`, `confidence=0` 명시 출력. silent fail 금지.
- 출력: `/voice/transcript` (`voice_robot_interfaces/Utterance`).

### 3.3 `llm_agent_node` — 가장 두툼한 모듈

- **백엔드**: SSAFY GMS 게이트웨이(anthropic SDK base_url override) + Claude Sonnet 4.5 (`claude-sonnet-4-5-20250929`).
- **safety bypass**: LLM 호출 전에 `voice.yaml`의 `stop_keywords`와 매칭 → 즉시 `emergency_stop` 직접 호출 + LLM에 사후 통보.
- **worker-thread pattern (P3)**: rclpy executor는 큐에 push만, worker thread가 LLM round-trip 수행. `confirm_pending` 상태에서는 다음 발화를 confirm_q로 라우팅 → spin loop 미차단.
- **multi-turn tool loop**: Anthropic 표준 `stop_reason='tool_use'` → tool 실행 → tool_result 메시지 재투입 (cap `max_tool_turns`).
- **persona wake-up keyword**: 첫 발화에서 `빠른/fast/시연/demo` → fast persona, `안정/안전/현장/stable` → stable persona, LLM 거치지 않고 결정성 보장.
- **자연 응답 매핑**: `confirm_keyword.py`가 "그렇게 해줘"/"어 그렇게 하면 돼" → yes, "아 미안 다르게 해줘" → no.
- **vision abnormal alert**: 비전 산출물 이상 시 별도 발화 트리거.
- **출력**:
  - `/tts/text` — TTS 발화 텍스트 publish.
  - `/llm/conversation` — `ConversationMessage` (role + turn_id) → web_bridge → 웹 챗 스티커.

### 3.4 `tts_node`

- **엔진**: edge-tts (Microsoft Edge online TTS, ko_KR voice).
- **숫자 정규화** (Fix B): `"1번"` → `"일 번"` (한자어 수사 강제) — 시연 의미 헷갈림 방지.
- 파이프: mp3 stream → ffmpeg(s16le 24 kHz mono) → numpy → `sounddevice.play` blocking 재생 (worker thread).
- 안전 패턴: edge_tts / ffmpeg / sounddevice 어느 한 단계라도 실패 시 ROS log error + skip, worker thread는 생존.
- 부가 토픽: `/tts/spoken` — 발화 완료 시점 echo (confirm timer 정합).

---

## 4. LLM Tool 카탈로그 (`tool_schemas.py`, 총 22개)

| 분류 | tool 이름 |
|---|---|
| 모션 | `move_to_waypoint`, `pick_and_place`, `move_to_pose`, `relative_move` |
| Waypoint | `save_waypoint`, `save_waypoint_from_joints`, `list_waypoints`, `set_waypoint_alias` |
| 그리퍼 | `set_gripper` |
| Freedrive | `set_freedrive` |
| 시나리오 | `define_subjob`, `compose_program`, `save_program`, `run_program`, `list_programs` |
| 비전 | `correct_grasp_with_vision`, `select_vision_block` |
| 대화 | `confirm_with_user`, `ask_clarification`, `speak` |
| 안전 | `emergency_stop`, `recover` |

→ 각 tool은 ROS2 srv/action에 1:1 미러. `RealToolClient` (실 호출) / `MockToolClient` (`LLM_AGENT_MOCK_DRIVER=true`로 시연용 mock) 두 구현체 제공 → 시연 안전망.

---

## 5. 안전·자연어 정합 규칙

| 규칙 | 설명 |
|---|---|
| **stop bypass** | "멈춰", "stop", "정지" → LLM 우회 직접 `emergency_stop` |
| **confirm 듀얼 채널** | TTS 음성 prompt + 화면 모달 동시 발사, 먼저 들어온 응답으로 commit, 5 s timeout |
| **충돌 우선순위** | confirm/cancel 키워드 둘 다 포함 시 cancel 우선 |
| **자연 응답 매핑** | "그렇게 해줘" → yes, "아 미안 다르게 해줘" → no |
| **persona keyword wake-up** | 첫 발화에서 fast/stable persona 결정성 보장 |
| **8 슬롯 외 명확화** | "9번 위치도 있어?" → ask_clarification 자동 발동 |

---

## 6. SSAFY GMS 게이트웨이 통합

- `gms_client.py` — Anthropic SDK `Anthropic(base_url=...)`로 GMS 프록시 직접 사용.
- 환경변수 단일 출처: `GMS_KEY` (no `ANTHROPIC_API_KEY` fallback — 사용자 명시 정책).
- 모델 잠금: `claude-sonnet-4-5-20250929`.
- trailing-/v1 quirk 자동 보정 — 404 1회 시 `/v1` append 후 retry.

---

## 7. 평가·검증 도구

- `scripts/stt_eval/check_env.py` — CUDA / cuBLAS / faster-whisper 환경 sanity check.
- `scripts/stt_eval/llm_smoke.py` — GMS 키 검증 + 기본 LLM round-trip.
- `scripts/stt_eval/samples/` — 시연 30 문장 평가셋 (AC-3 ≥ 90% 인식률 기준).
- `scripts/mic_toggle.sh` — spacebar 핫키 listening 토글 (mic 게이트).
- `web/sensevoice/` — 별도 FastAPI STT 컨테이너(Small ONNX, sherpa-onnx, CPU) — 모바일·관리자·원격 진입용 대안 백엔드. 로봇 PC는 faster-whisper, 웹은 sensevoice로 분리.

---

## 8. 시연 시나리오 (README 발췌)

```
사용자: "안녕"
로봇:   "안녕하세요. UR5 로봇 팔 준비 되었습니다."
사용자: "1번에서 5번으로 옮겨줘"
로봇:   "1번 위치에서 5번 위치로 옮기는 거 맞을까요?"
사용자: "그렇게 해줘"
로봇:   (UR5 픽-플레이스 진행) "1번에서 5번으로 옮겼습니다."
사용자: "9번 위치도 있어?"
로봇:   "1번부터 8번 위치까지만 사용할 수 있어요."
사용자: "아까 어디로 옮겼지?"
로봇:   "1번에서 5번으로 옮겼습니다."
사용자: "멈춰"
로봇:   (즉시 정지)
```

---

## 9. 성능 지표 (Phase 1 MVP 기준)

| 지표 | 값 / 기준 |
|---|---|
| End-to-end latency (음성 종료 → 모션 시작) | **≤ 3 s** (AC-2 자동 로깅) |
| 한국어 30문장 인식률 | **≥ 90%** (AC-3) |
| 모호 표현 → ask_clarification 트리거 | **100%** (AC-4) |
| "멈춰" → 모션 정지 (graceful) | **≤ 1.5 s** (AC-6) |
| LLM warm-up | **~1160 ms** |
| 시연 12 발화 시나리오 | **전부 정합 통과** |

---

## 10. 시연·발표에서 보여줄 포인트

1. **22개 LLM tool**이 ROS2 srv/action에 1:1 미러 — 자연어 → 구조화된 로봇 행위로 결정적 변환.
2. **stop keyword LLM 우회** — 안전이 절대 LLM 추론에 의존하지 않음.
3. **자연 응답 매핑** — "그렇게 해줘", "아 미안 다르게 해줘" 같은 한국어 회화가 confirm/cancel로 자동 변환.
4. **persona wake-up keyword** — 첫 발화 한 단어로 시연 페르소나(fast/stable) 결정성 보장.
5. **SSAFY GMS 단일 게이트웨이** — 외부 API key 노출 없이 Claude Sonnet 4.5 사용.
6. **mock-first 시연 안전망** — vision · 일부 srv 미연결 환경에서도 LLM 흐름이 끝까지 진행.
7. **이중 STT 백엔드** — 로봇 PC는 faster-whisper GPU, 웹은 sensevoice CPU.

---

## 11. 향후 개선 후보

- 오프라인 ko_KR TTS(Piper) 도입으로 네트워크 의존성 제거.
- Whisper 30 s padding window 한계 우회 — sensevoice 백엔드 하이브리드 검토(D-28).
- wake-word 흐름(D-26) — 상시 청취 + 웨이크워드.
- LLM tool call latency 분포 모니터링 대시보드(Grafana).
