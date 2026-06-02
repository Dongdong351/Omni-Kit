"""
stt_node — faster-whisper Korean STT, /audio/utterance -> /voice/transcript.

Audio in:  std_msgs/UInt8MultiArray (raw PCM int16 little-endian, 16 kHz, mono).
Audio out: voice_robot_interfaces/Utterance on /voice/transcript.

The audio topic uses UInt8MultiArray as a temporary carrier (PROJECT_BRIEF
§21.7 priority 2, option B). Phase 2 candidate replacement: audio_common_msgs
or a project-specific msg in voice_robot_interfaces. Each message is treated
as one complete utterance — VAD/segmentation lives upstream in audio_gateway
(or, for now, the audio_stub_publisher).

External-library safety pattern (ARCHITECTURE.md §6.5 spirit, applied to STT):
  * never silent-fail. transcribe() exceptions or empty-segment results land
    in a clearly marked Utterance (text="", confidence=0) so downstream
    nodes can route them as failures.
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass

import numpy as np
import rclpy
from rclpy.node import Node
from std_msgs.msg import UInt8MultiArray
from voice_robot_interfaces.msg import Utterance


SAMPLE_RATE_HZ = 16000  # locked: stt_node assumes 16 kHz mono int16


def _env_bool(name: str, default: bool) -> bool:
    """Parse a boolean from env. Truthy: true/1/yes/on (case-insensitive)."""
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("true", "1", "yes", "on")


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _resolve_device(env_val: str) -> str:
    """Resolve STT device. Empty/'auto' → auto-detect via CUDA presence.

    Returns concrete 'cuda' or 'cpu' — never 'auto'. Safe against
    ctranslate2 import errors or get_cuda_device_count() raising.
    """
    if env_val and env_val != "auto":
        return env_val
    try:
        import ctranslate2
        return "cuda" if ctranslate2.get_cuda_device_count() > 0 else "cpu"
    except Exception:
        return "cpu"


def _resolve_compute_type(device: str, env_val: str) -> str:
    """Resolve compute_type. Empty/'auto' → pair with device."""
    if env_val and env_val != "auto":
        return env_val
    return "float16" if device == "cuda" else "int8"


# Default initial_prompt — prepended to Whisper context to prime domain
# vocabulary (시연 시나리오 1-3 발화 패턴 + 한영 혼합 표기). Reduces "비전" →
# "기존" 류 오인식 (도메인 단어 컨텍스트 부족). 영어 명사 mix는 한영 혼합
# 발화 (예: "vision으로 집어", "gripper 닫아") 인식률 보강.
_DEFAULT_INITIAL_PROMPT = (
    "로봇 음성 제어 시연. 도메인 키워드: 비전(vision), 블럭, 그리퍼(gripper), "
    "프리드라이브, 파지 좌표 A, 안착 좌표 B, 프로그램(program) X, 홈, 저장, "
    "실행, 반복. 모드 선택: 빠른 모드, 안정 모드."
)
# Default hotwords — space-separated key terms boosted by Whisper decoder
# beyond initial_prompt's general priming. Korean nouns + verbs only (영어
# fallback은 initial_prompt에 포함).
_DEFAULT_HOTWORDS = "비전 블럭 그리퍼 프리드라이브 파지 안착 프로그램 홈 저장 실행 반복"


@dataclass
class _LoadConfig:
    model: str
    device: str
    compute_type: str
    language: str
    beam_size: int
    vad_filter: bool
    cpu_threads: int
    condition_on_previous_text: bool
    without_timestamps: bool
    initial_prompt: str
    hotwords: str


class SttNode(Node):
    def __init__(self) -> None:
        super().__init__("stt_node")

        # --- parameters -----------------------------------------------------
        # Env vars (`STT_*`) override the code defaults below at declare time.
        # Launch-file `parameters=[{...}]` overrides happen AFTER declare and
        # win over env. Code defaults match the local GPU dev setup so a
        # plain `ros2 run stt_node stt_node` keeps working without any env.
        self.declare_parameter("model", os.environ.get("STT_MODEL", "large-v3-turbo"))

        # Device + compute_type auto-detect — env wins when set to a concrete
        # value; empty or "auto" triggers CUDA-availability probe. Declared
        # default is always the resolved concrete value, so
        # `ros2 param get /stt_node device` returns what's actually in use.
        _env_device = os.environ.get("STT_DEVICE", "")
        _env_compute = os.environ.get("STT_COMPUTE_TYPE", "")
        _resolved_device = _resolve_device(_env_device)
        _resolved_compute = _resolve_compute_type(_resolved_device, _env_compute)

        _device_origin = "env-override" if (_env_device and _env_device != "auto") else "auto-detect"
        _compute_origin = "env-override" if (_env_compute and _env_compute != "auto") else "auto-detect"
        try:
            import ctranslate2 as _ct2_for_log
            _cuda_count = _ct2_for_log.get_cuda_device_count()
        except Exception:
            _cuda_count = -1   # probe failed
        self.get_logger().info(
            f"STT device resolve: env_device='{_env_device}'/{_device_origin} "
            f"env_compute_type='{_env_compute}'/{_compute_origin} "
            f"cuda_device_count={_cuda_count} → "
            f"device={_resolved_device} compute_type={_resolved_compute}"
        )

        self.declare_parameter("device", _resolved_device)
        self.declare_parameter("compute_type", _resolved_compute)
        self.declare_parameter("language", os.environ.get("STT_LANGUAGE", "ko"))
        self.declare_parameter("beam_size", _env_int("STT_BEAM_SIZE", 5))
        self.declare_parameter("vad_filter", _env_bool("STT_VAD_FILTER", True))
        self.declare_parameter("cpu_threads", _env_int("STT_CPU_THREADS", 0))
        self.declare_parameter(
            "condition_on_previous_text",
            _env_bool("STT_CONDITION_ON_PREVIOUS_TEXT", True),
        )
        self.declare_parameter(
            "without_timestamps",
            _env_bool("STT_WITHOUT_TIMESTAMPS", False),
        )
        # 도메인 키워드 prime — STT 정확도 보강 (다른 개발자 시연 측 "비전" →
        # "기존" 오인식 피드백). language="ko" 유지 + initial_prompt에 영어
        # 명사 mix로 한영 혼합 발화 대응.
        self.declare_parameter(
            "initial_prompt",
            os.environ.get("STT_INITIAL_PROMPT", _DEFAULT_INITIAL_PROMPT),
        )
        self.declare_parameter(
            "hotwords",
            os.environ.get("STT_HOTWORDS", _DEFAULT_HOTWORDS),
        )
        self.declare_parameter("audio_topic", "/audio/utterance")
        self.declare_parameter("transcript_topic", "/voice/transcript")

        cfg = _LoadConfig(
            model=self.get_parameter("model").value,
            device=self.get_parameter("device").value,
            compute_type=self.get_parameter("compute_type").value,
            language=self.get_parameter("language").value,
            beam_size=int(self.get_parameter("beam_size").value),
            vad_filter=bool(self.get_parameter("vad_filter").value),
            cpu_threads=int(self.get_parameter("cpu_threads").value),
            condition_on_previous_text=bool(
                self.get_parameter("condition_on_previous_text").value
            ),
            without_timestamps=bool(
                self.get_parameter("without_timestamps").value
            ),
            initial_prompt=str(self.get_parameter("initial_prompt").value),
            hotwords=str(self.get_parameter("hotwords").value),
        )
        audio_topic = self.get_parameter("audio_topic").value
        transcript_topic = self.get_parameter("transcript_topic").value

        # --- model load (blocking, intentional) -----------------------------
        from faster_whisper import WhisperModel  # local import: heavy
        self.get_logger().info(
            f"loading faster-whisper: model={cfg.model} device={cfg.device} "
            f"compute_type={cfg.compute_type} cpu_threads={cfg.cpu_threads}"
        )
        # cpu_threads=0 means "use CT2 library default" — only pass the kwarg
        # when explicitly set (>0) so we don't override the library heuristic.
        model_kwargs: dict = {
            "device": cfg.device,
            "compute_type": cfg.compute_type,
        }
        if cfg.cpu_threads > 0:
            model_kwargs["cpu_threads"] = cfg.cpu_threads
        t0 = time.perf_counter()
        try:
            self._model = WhisperModel(cfg.model, **model_kwargs)
        except Exception as exc:  # pragma: no cover - env probe
            self.get_logger().fatal(f"WhisperModel load failed: {exc}")
            raise
        self.get_logger().info(
            f"model loaded in {time.perf_counter() - t0:.2f}s"
        )
        self._cfg = cfg

        # --- warm-up — burn CT2 kernel compile + memory allocation cost off
        # the first real utterance. 1 s of silence is enough to populate the
        # encoder's compute graph; beam_size=1 + vad_filter=False keeps it
        # cheap and side-effect-free. Failure here must not block startup.
        try:
            warmup_audio = np.zeros(SAMPLE_RATE_HZ, dtype=np.float32)
            t_warm = time.perf_counter()
            warm_segments, _ = self._model.transcribe(
                warmup_audio,
                language=cfg.language,
                beam_size=1,
                vad_filter=False,
            )
            # Exhaust the generator so the encoder actually runs.
            list(warm_segments)
            self.get_logger().info(
                f"warm-up complete in {time.perf_counter() - t_warm:.2f}s"
            )
        except Exception as exc:  # pragma: no cover - best-effort warm-up
            self.get_logger().warning(f"warm-up failed (continuing): {exc}")

        # --- pubsub ---------------------------------------------------------
        self._pub = self.create_publisher(Utterance, transcript_topic, 10)
        self._sub = self.create_subscription(
            UInt8MultiArray, audio_topic, self._on_audio, 10,
        )
        self.get_logger().info(
            f"subscribed: {audio_topic} ; publishing: {transcript_topic}"
        )

    # -------------------------------------------------------------------
    def _on_audio(self, msg: UInt8MultiArray) -> None:
        recv_ns = self.get_clock().now().nanoseconds
        n_bytes = len(msg.data)
        if n_bytes == 0 or n_bytes % 2 != 0:
            self.get_logger().warning(
                f"dropped audio frame: bytes={n_bytes} "
                f"(must be non-zero and even-length int16 PCM)"
            )
            self._publish_failure("empty_or_odd_audio")
            return

        pcm = np.frombuffer(bytes(msg.data), dtype=np.int16)
        audio_f32 = pcm.astype(np.float32) / 32768.0
        dur_s = audio_f32.size / SAMPLE_RATE_HZ
        self.get_logger().info(
            f"recv audio: bytes={n_bytes} samples={audio_f32.size} "
            f"approx_dur={dur_s:.2f}s @ {SAMPLE_RATE_HZ}Hz"
        )

        # transcribe — safety pattern: catch and route, never silent-fail.
        t0 = time.perf_counter()
        try:
            # initial_prompt / hotwords는 빈 문자열이면 미전달 — 도메인 prime
            # 끄고 싶을 때 ros2 param 측 빈 string set 가능.
            transcribe_kwargs: dict = {
                "language": self._cfg.language,
                "beam_size": self._cfg.beam_size,
                "vad_filter": self._cfg.vad_filter,
                "condition_on_previous_text": self._cfg.condition_on_previous_text,
                "without_timestamps": self._cfg.without_timestamps,
            }
            if self._cfg.initial_prompt:
                transcribe_kwargs["initial_prompt"] = self._cfg.initial_prompt
            if self._cfg.hotwords:
                transcribe_kwargs["hotwords"] = self._cfg.hotwords
            segments, info = self._model.transcribe(audio_f32, **transcribe_kwargs)
            text_parts = []
            confs = []
            for seg in segments:
                text_parts.append(seg.text)
                if seg.avg_logprob is not None:
                    confs.append(float(np.exp(seg.avg_logprob)))
            text = "".join(text_parts).strip()
        except Exception as exc:
            self.get_logger().error(f"transcribe failed: {exc}")
            self._publish_failure(f"transcribe_exc:{type(exc).__name__}")
            return
        infer_s = time.perf_counter() - t0

        confidence = float(sum(confs) / len(confs)) if confs else 0.0
        e2e_ms = (self.get_clock().now().nanoseconds - recv_ns) / 1e6
        self.get_logger().info(
            f"transcript: text={text!r} lang={info.language} "
            f"conf={confidence:.3f} infer={infer_s * 1000:.0f}ms "
            f"e2e_recv_to_pub={e2e_ms:.0f}ms"
        )

        out = Utterance()
        out.text = text
        out.language = info.language or self._cfg.language
        out.confidence = float(confidence)
        out.stamp = self.get_clock().now().to_msg()
        self._pub.publish(out)

    # -------------------------------------------------------------------
    def _publish_failure(self, reason: str) -> None:
        out = Utterance()
        out.text = ""
        out.language = self._cfg.language
        out.confidence = 0.0
        out.stamp = self.get_clock().now().to_msg()
        self._pub.publish(out)
        self.get_logger().warning(f"published failure transcript: {reason}")


def main(args=None) -> None:
    rclpy.init(args=args)
    node = SttNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()
