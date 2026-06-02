# `scripts/stt_eval/samples/` — STT 지연 측정용 한국어 wav 디렉토리

`scripts/stt_eval/check_env.py --trials N --wavs scripts/stt_eval/samples`
이 본 디렉토리의 `*.wav` 파일을 측정 대상으로 사용한다. 본인 직접 녹음한
시연 발화 wav 를 박는 자리 — wav 파일 자체는 commit 박지 않음 (대용량 +
개인 음성).

## 포맷 요구사항

- **Sample rate**: 16 kHz (16000 Hz)
- **Channels**: mono (1ch)
- **Sample width**: int16 PCM (sampwidth=2, signed 16-bit little-endian)
- **확장자**: `.wav`

다른 sample rate 의 wav 를 박으면 `WhisperModel.transcribe()` 내부에서 자동
resample 되지만, stt_node 실제 path (`stt_node.py:30` `SAMPLE_RATE_HZ`) 는
16 kHz lock 이므로 측정 정합 위해 처음부터 16k 로 굽는 게 정합.

녹음/변환 예 (host PulseAudio + `ffmpeg`):

```bash
# 마이크 5초 녹음 → 16k mono int16
parecord --rate=16000 --format=s16le --channels=1 --raw \
    > raw.pcm
# (Ctrl+C 후)
ffmpeg -f s16le -ar 16000 -ac 1 -i raw.pcm -c:a pcm_s16le 01_hello.wav
```

또는 기존 wav 변환:

```bash
ffmpeg -i input.wav -ar 16000 -ac 1 -c:a pcm_s16le 01_hello.wav
```

## 권장 시연 발화 set

`README.md` 의 12 시나리오 발화 (Phase 1 MVP 통과 set) 를 박는 게 정합.
파일명 prefix 로 `01_`, `02_`, ... 박으면 sort 순서가 보존된다.

| 파일명 (예시) | 발화 |
|---|---|
| `01_hello.wav` | "안녕" |
| `02_move_1_to_5.wav` | "1번에서 5번으로 옮겨줘" |
| `03_confirm_yes.wav` | "그렇게 해줘" |
| `04_invalid_slot.wav` | "9번 위치도 있어?" |
| `05_recall.wav` | "아까 어디로 옮겼지?" |
| `06_stop.wav` | "멈춰" |
| `07_natural_yes.wav` | "어 그렇게 하면 돼" |
| `08_cancel.wav` | "아 미안 다르게 해줘" |
| `09_freedrive_on.wav` | "프리드라이브 켜줘" |
| `10_save_waypoint.wav` | "지금 위치 1번으로 저장해" |
| `11_open_gripper.wav` | "그리퍼 열어" |
| `12_close_gripper.wav` | "그리퍼 닫아" |

## .gitignore

`scripts/stt_eval/samples/*.wav` 는 repo root `.gitignore` 에 등재되어
있다 — 본 디렉토리에 새 wav 박아도 자동으로 추적 제외.
