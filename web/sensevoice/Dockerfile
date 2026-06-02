# syntax=docker/dockerfile:1.7
FROM python:3.11-slim

WORKDIR /app

# 오디오 처리 + soundfile 의존성
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
        curl \
        libsndfile1 \
        ffmpeg \
 && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# 모델 캐시 디렉토리 — volume 으로 마운트 권장 (재시작 시 모델 재다운 회피)
RUN mkdir -p /models
ENV WHISPER_MODEL=large-v3-turbo
ENV WHISPER_MODEL_DIR=/models
ENV WHISPER_DEVICE=cpu
ENV WHISPER_COMPUTE_TYPE=int8
ENV WHISPER_LANGUAGE=ko
ENV WHISPER_NUM_THREADS=2
ENV WHISPER_BEAM_SIZE=5
ENV WHISPER_VAD_FILTER=true
ENV WHISPER_MAX_CONCURRENT=1

EXPOSE 8002

# 첫 부팅 시 모델 다운로드는 lazy (첫 /transcribe 또는 /ready 호출 시).
# uvicorn 단일 worker (모델 메모리 중복 회피).
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8002", "--workers", "1"]
