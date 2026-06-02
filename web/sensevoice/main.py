"""
Whisper Large-v3-turbo FastAPI 서빙 (faster-whisper / CTranslate2 기반).

- 모델: Whisper Large-v3-turbo (faster-whisper, HuggingFace 자동 다운로드)
- 추론 엔진: faster-whisper (CTranslate2 백엔드, torch 무관)
- 환경: EC2 CPU only — device="cpu", compute_type="int8"
  (로봇 PC 측 stt_node는 device="cuda", compute_type="float16"으로 동일 모델 사용)
- 언어: 한국어 우선
- 동시 요청 1개 제한 (CPU spike 방지 + E-Stop 응답성 보호)
- 모델 캐시: /models 볼륨 (재기동 시 재다운로드 회피)
- nginx 라우팅: /stt/* (운영) — resolver + 변수로 lazy DNS 해상 (chicken-and-egg 회피)

이전 SenseVoice Small 대비 정확도 향상 + 한국어 처리력 강화.
CPU에서 10초 오디오 추론 ~5~12초 (cpus 2 제한 시 ~8~16초). MAX_CONCURRENT=1로 큐 보호.
"""

import asyncio
import logging
import os
import tempfile
from pathlib import Path
from typing import Optional

import numpy as np
import soundfile as sf
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import JSONResponse

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("whisper-stt")

# ─────────────────────────────────────────────────────────────────
# 환경 변수
# ─────────────────────────────────────────────────────────────────
MODEL_NAME = os.getenv("WHISPER_MODEL", "large-v3-turbo")
MODEL_DIR = os.getenv("WHISPER_MODEL_DIR", "/models")
DEVICE = os.getenv("WHISPER_DEVICE", "cpu")
COMPUTE_TYPE = os.getenv("WHISPER_COMPUTE_TYPE", "int8")
DEFAULT_LANGUAGE = os.getenv("WHISPER_LANGUAGE", "ko")
NUM_THREADS = int(os.getenv("WHISPER_NUM_THREADS", "2"))
BEAM_SIZE = int(os.getenv("WHISPER_BEAM_SIZE", "5"))
VAD_FILTER = os.getenv("WHISPER_VAD_FILTER", "true").lower() == "true"
MAX_CONCURRENT = int(os.getenv("WHISPER_MAX_CONCURRENT", "1"))

_semaphore = asyncio.Semaphore(MAX_CONCURRENT)
app = FastAPI(title="Omni-Kit Whisper STT", version="0.3.0")
_model = None  # lazy 로드


def _load_model():
    """첫 호출 시 1회 로드. HuggingFace에서 자동 다운로드 → CTranslate2 변환본 캐싱."""
    global _model
    if _model is not None:
        return _model

    try:
        from faster_whisper import WhisperModel  # heavy import: lazy

        Path(MODEL_DIR).mkdir(parents=True, exist_ok=True)
        log.info(
            f"loading faster-whisper: model={MODEL_NAME} device={DEVICE} "
            f"compute_type={COMPUTE_TYPE} cpu_threads={NUM_THREADS} cache={MODEL_DIR}"
        )

        _model = WhisperModel(
            MODEL_NAME,
            device=DEVICE,
            compute_type=COMPUTE_TYPE,
            cpu_threads=NUM_THREADS,
            download_root=MODEL_DIR,
        )
        log.info("model loaded")
        return _model
    except Exception as exc:
        log.exception("model load failed")
        raise HTTPException(status_code=503, detail=f"Model load failed: {exc}") from exc


# ─────────────────────────────────────────────────────────────────
# 엔드포인트
# ─────────────────────────────────────────────────────────────────
@app.get("/health")
def health():
    return {"status": "ok", "model_loaded": _model is not None}


@app.get("/ready")
def ready():
    """모델 강제 로드 (첫 호출 시 다운로드 + 로드)."""
    _load_model()
    return {
        "status": "ready",
        "model": MODEL_NAME,
        "device": DEVICE,
        "compute_type": COMPUTE_TYPE,
        "language": DEFAULT_LANGUAGE,
    }


@app.post("/transcribe")
async def transcribe(
    audio: UploadFile = File(..., description="WAV/FLAC 오디오 (16kHz mono 권장)"),
    language: Optional[str] = Form(default=None, description="ko/en/ja/zh/auto. 기본: ko"),
):
    """오디오 → 텍스트.

    응답: {"text": "...", "language": "ko"}
    """
    lang = language or DEFAULT_LANGUAGE

    suffix = Path(audio.filename or "audio.wav").suffix or ".wav"
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        tmp.write(await audio.read())
        tmp_path = tmp.name

    try:
        async with _semaphore:
            model = _load_model()
            log.info(f"transcribe: file={audio.filename} lang={lang}")

            text = await asyncio.to_thread(_run_transcribe, model, tmp_path, lang)

        return JSONResponse({"text": text, "language": lang})
    finally:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass


def _run_transcribe(model, audio_path: str, lang: str) -> str:
    """faster-whisper 동기 추론 (asyncio.to_thread 안에서 호출)."""
    samples, sample_rate = sf.read(audio_path, dtype="float32")
    if samples.ndim > 1:
        samples = samples.mean(axis=1)

    segments, _info = model.transcribe(
        samples,
        language=lang if lang and lang != "auto" else None,
        beam_size=BEAM_SIZE,
        vad_filter=VAD_FILTER,
    )
    text_parts = [seg.text for seg in segments]
    return " ".join(part.strip() for part in text_parts if part).strip()
