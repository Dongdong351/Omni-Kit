"""
Sustained-listening mic capture with Silero VAD endpoint detection.

Publishes utterances as UInt8MultiArray on /audio/utterance (stt_node API
compatible).

Capture: parecord(1) reads PulseAudio default source — D-07 wired headset
mic; avoids BLE HFP downsampling. Chunked stdout stream at 16 kHz s16le
mono raw.

VAD: Silero VAD model bundled with faster-whisper (no extra pip dep).
LSTM h/c state + 64-sample context are carried across chunks via the
ONNX session directly for accurate per-chunk speech probability in a
streaming setting (SileroVADModel.__call__ resets state on each invocation,
so we bypass it).

State machine per chunk (32 ms @ 512 samples):
  IDLE              — speech_run accumulates while prob ≥ threshold.
                      Pre-roll deque retains recent chunks so utterance
                      start is not truncated on transition.
  SPEAKING          — utterance buffer grows. prob < threshold transitions
                      to SILENCE_TRAILING. Hitting max_utterance_duration
                      force-finalizes.
  SILENCE_TRAILING  — silence_run accumulates. Reaching min_silence_duration
                      finalizes and publishes. prob ≥ threshold reverts to
                      SPEAKING (false silence recovery).
"""

from __future__ import annotations

import os
import signal
import subprocess
import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Deque, Optional

import numpy as np
import rclpy
from rclpy.node import Node
from std_msgs.msg import UInt8MultiArray


SAMPLE_RATE_HZ = 16000
INT16_BYTES = 2
VAD_FRAME_SAMPLES = 512        # Silero VAD requires 512 samples @ 16 kHz
VAD_CONTEXT_SAMPLES = 64       # SileroVADModel internal context window
VAD_HIDDEN_DIM = 128
PARECORD_LATENCY_MSEC = 50
PARECORD_PROCESS_TIME_MSEC = 20


def _build_parecord_cmd(sample_rate: int, source: str | None) -> list[str]:
    cmd = [
        "parecord",
        f"--rate={sample_rate}",
        "--format=s16le",
        "--channels=1",
        "--raw",
        f"--latency-msec={PARECORD_LATENCY_MSEC}",
        f"--process-time-msec={PARECORD_PROCESS_TIME_MSEC}",
    ]
    if source:
        cmd.append(f"--device={source}")
    return cmd


def _send_process_group_signal(proc: subprocess.Popen, sig: int) -> None:
    if proc.poll() is not None:
        return
    try:
        os.killpg(proc.pid, sig)
    except ProcessLookupError:
        return
    except Exception:
        if sig == signal.SIGTERM:
            proc.terminate()
        elif sig == signal.SIGKILL:
            proc.kill()


def _terminate_parecord_process(
    proc: subprocess.Popen,
    timeout_s: float = 2.0,
) -> None:
    _send_process_group_signal(proc, signal.SIGTERM)
    try:
        proc.wait(timeout=timeout_s)
    except subprocess.TimeoutExpired:
        _send_process_group_signal(proc, signal.SIGKILL)
        proc.wait(timeout=1.0)


class SileroVADStreamer:
    """
    Stream Silero VAD probabilities across fixed-size audio chunks.

    The public SileroVADModel.__call__ resets h/c on every invocation —
    fine for batch transcribe, wrong for chunked streaming. We hold the
    session and shuttle h/c/context manually.
    """

    def __init__(self) -> None:
        from faster_whisper import vad as fwv

        self._model = fwv.get_vad_model()
        self._h = np.zeros((1, 1, VAD_HIDDEN_DIM), dtype=np.float32)
        self._c = np.zeros((1, 1, VAD_HIDDEN_DIM), dtype=np.float32)
        self._context = np.zeros((1, VAD_CONTEXT_SAMPLES), dtype=np.float32)

    def speech_prob(self, chunk: np.ndarray) -> float:
        if chunk.ndim != 1 or chunk.shape[0] != VAD_FRAME_SAMPLES:
            raise ValueError(
                f"VAD chunk must be 1D ({VAD_FRAME_SAMPLES},) float32, "
                f"got shape={chunk.shape}"
            )
        if chunk.dtype != np.float32:
            chunk = chunk.astype(np.float32)
        input_arr = np.concatenate(
            [self._context, chunk.reshape(1, -1)], axis=1
        )  # (1, 576)
        output, hn, cn = self._model.session.run(
            None, {"input": input_arr, "h": self._h, "c": self._c}
        )
        self._h = hn
        self._c = cn
        self._context = chunk[-VAD_CONTEXT_SAMPLES:].reshape(1, -1).astype(np.float32)
        return float(np.asarray(output).flatten()[0])


@dataclass(frozen=True)
class GatewayConfig:
    sample_rate: int
    chunk_samples: int
    speech_threshold: float
    min_speech_duration_ms: int
    min_silence_duration_ms: int
    max_utterance_duration_s: float
    audio_source: str
    output_topic: str
    parecord_restart_max: int
    pre_roll_chunks: int


class AudioGatewayNode(Node):

    STATE_IDLE = "IDLE"
    STATE_SPEAKING = "SPEAKING"
    STATE_SILENCE_TRAILING = "SILENCE_TRAILING"

    def __init__(self) -> None:
        super().__init__("audio_gateway")

        self.declare_parameter("sample_rate", SAMPLE_RATE_HZ)
        self.declare_parameter("chunk_samples", VAD_FRAME_SAMPLES)
        self.declare_parameter("speech_threshold", 0.5)
        self.declare_parameter("min_speech_duration_ms", 250)
        self.declare_parameter("min_silence_duration_ms", 800)
        self.declare_parameter("max_utterance_duration_s", 15.0)
        self.declare_parameter("audio_source", "@DEFAULT_SOURCE@")
        self.declare_parameter("output_topic", "/audio/utterance")
        self.declare_parameter("parecord_restart_max", 3)

        sr = int(self.get_parameter("sample_rate").value)
        chunk = int(self.get_parameter("chunk_samples").value)
        if sr != SAMPLE_RATE_HZ:
            raise RuntimeError(
                f"sample_rate must be {SAMPLE_RATE_HZ} (Silero VAD constraint); got {sr}"
            )
        if chunk != VAD_FRAME_SAMPLES:
            raise RuntimeError(
                f"chunk_samples must be {VAD_FRAME_SAMPLES} (Silero VAD frame); got {chunk}"
            )

        chunk_ms = (chunk * 1000) // sr  # 32 ms
        pre_roll_ms = max(
            int(self.get_parameter("min_speech_duration_ms").value),
            16 * chunk_ms,  # ≥512 ms so utterance start has natural lead-in
        )
        pre_roll_chunks = max(1, pre_roll_ms // chunk_ms)

        self._cfg = GatewayConfig(
            sample_rate=sr,
            chunk_samples=chunk,
            speech_threshold=float(self.get_parameter("speech_threshold").value),
            min_speech_duration_ms=int(
                self.get_parameter("min_speech_duration_ms").value
            ),
            min_silence_duration_ms=int(
                self.get_parameter("min_silence_duration_ms").value
            ),
            max_utterance_duration_s=float(
                self.get_parameter("max_utterance_duration_s").value
            ),
            audio_source=str(self.get_parameter("audio_source").value),
            output_topic=str(self.get_parameter("output_topic").value),
            parecord_restart_max=int(
                self.get_parameter("parecord_restart_max").value
            ),
            pre_roll_chunks=pre_roll_chunks,
        )
        self._chunk_bytes = chunk * INT16_BYTES
        self._chunk_ms = chunk_ms

        self.get_logger().info("loading Silero VAD model (faster_whisper bundled) ...")
        try:
            self._vad = SileroVADStreamer()
        except Exception as exc:
            self.get_logger().fatal(f"VAD model load failed: {exc!r}")
            raise
        self.get_logger().info("VAD model loaded")

        self._pub = self.create_publisher(
            UInt8MultiArray, self._cfg.output_topic, 10
        )

        self._stop = threading.Event()
        self._proc: Optional[subprocess.Popen] = None
        self._thread = threading.Thread(
            target=self._run_loop, name="audio_gateway_stream", daemon=True
        )
        self._thread.start()

        self.get_logger().info(
            f"audio_gateway started — source={self._cfg.audio_source} "
            f"topic={self._cfg.output_topic} "
            f"threshold={self._cfg.speech_threshold} "
            f"min_speech={self._cfg.min_speech_duration_ms}ms "
            f"min_silence={self._cfg.min_silence_duration_ms}ms "
            f"max_utterance={self._cfg.max_utterance_duration_s}s "
            f"chunk={chunk_ms}ms pre_roll={pre_roll_chunks * chunk_ms}ms"
        )

    def _spawn_parecord(self) -> subprocess.Popen:
        cmd = _build_parecord_cmd(self._cfg.sample_rate, self._cfg.audio_source)
        return subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            bufsize=0,
            start_new_session=True,
        )

    def _terminate_parecord(self) -> None:
        proc = self._proc
        self._proc = None
        if proc is None:
            return
        try:
            _terminate_parecord_process(proc)
        except Exception:
            pass

    def _run_loop(self) -> None:
        retry = 0
        while not self._stop.is_set():
            try:
                self._proc = self._spawn_parecord()
                self.get_logger().info(f"parecord spawned (pid={self._proc.pid})")
                retry = 0  # reset on successful spawn
                self._stream_loop()
            except Exception as exc:
                self.get_logger().error(f"stream loop error: {exc!r}")
            finally:
                self._terminate_parecord()

            if self._stop.is_set():
                break

            retry += 1
            if retry > self._cfg.parecord_restart_max:
                self.get_logger().fatal(
                    f"parecord restart exceeded max="
                    f"{self._cfg.parecord_restart_max} — giving up. "
                    f"Check PulseAudio source: {self._cfg.audio_source}"
                )
                return
            self.get_logger().warning(
                f"parecord exited; restarting in 5s "
                f"(attempt {retry}/{self._cfg.parecord_restart_max})"
            )
            self._stop.wait(timeout=5.0)

    def _stream_loop(self) -> None:
        proc = self._proc
        if proc is None or proc.stdout is None:
            return

        state = self.STATE_IDLE
        utterance_buf = bytearray()
        pre_roll: Deque[bytes] = deque(maxlen=self._cfg.pre_roll_chunks)
        speech_run_ms = 0
        silence_run_ms = 0
        speaking_started_at = 0.0
        last_prob_log_at = 0.0

        threshold = self._cfg.speech_threshold
        chunk_ms = self._chunk_ms
        min_speech_ms = self._cfg.min_speech_duration_ms
        min_silence_ms = self._cfg.min_silence_duration_ms
        max_utterance_s = self._cfg.max_utterance_duration_s
        chunk_bytes = self._chunk_bytes

        while not self._stop.is_set():
            raw = proc.stdout.read(chunk_bytes)
            if not raw or len(raw) < chunk_bytes:
                self.get_logger().warning(
                    f"parecord stdout short read "
                    f"({len(raw) if raw else 0}/{chunk_bytes} bytes) — exiting stream loop"
                )
                return

            samples = (
                np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
            )
            try:
                prob = self._vad.speech_prob(samples)
            except Exception as exc:
                self.get_logger().error(f"VAD inference failed: {exc!r}")
                return

            now = time.monotonic()
            if now - last_prob_log_at >= 1.0:
                last_prob_log_at = now
                self.get_logger().debug(
                    f"state={state} prob={prob:.3f} buf={len(utterance_buf)}B"
                )

            if state == self.STATE_IDLE:
                pre_roll.append(raw)
                if prob >= threshold:
                    speech_run_ms += chunk_ms
                    if speech_run_ms >= min_speech_ms:
                        utterance_buf.extend(b"".join(pre_roll))
                        speaking_started_at = now
                        state = self.STATE_SPEAKING
                        speech_run_ms = 0
                        silence_run_ms = 0
                        self.get_logger().info(
                            f"IDLE → SPEAKING (pre_roll={len(pre_roll)} chunks, "
                            f"buf={len(utterance_buf)}B)"
                        )
                else:
                    speech_run_ms = 0

            elif state == self.STATE_SPEAKING:
                utterance_buf.extend(raw)
                if prob < threshold:
                    state = self.STATE_SILENCE_TRAILING
                    silence_run_ms = chunk_ms
                    self.get_logger().debug("SPEAKING → SILENCE_TRAILING")
                else:
                    silence_run_ms = 0
                if now - speaking_started_at >= max_utterance_s:
                    self.get_logger().warning(
                        f"max_utterance_duration {max_utterance_s}s reached "
                        f"— force finalize"
                    )
                    self._finalize_and_publish(utterance_buf, speaking_started_at)
                    utterance_buf = bytearray()
                    pre_roll.clear()
                    state = self.STATE_IDLE
                    speech_run_ms = 0
                    silence_run_ms = 0

            elif state == self.STATE_SILENCE_TRAILING:
                utterance_buf.extend(raw)
                if prob >= threshold:
                    state = self.STATE_SPEAKING
                    silence_run_ms = 0
                    self.get_logger().debug(
                        "SILENCE_TRAILING → SPEAKING (false silence recovery)"
                    )
                else:
                    silence_run_ms += chunk_ms
                    if silence_run_ms >= min_silence_ms:
                        self._finalize_and_publish(
                            utterance_buf, speaking_started_at
                        )
                        utterance_buf = bytearray()
                        pre_roll.clear()
                        state = self.STATE_IDLE
                        speech_run_ms = 0
                        silence_run_ms = 0
                if now - speaking_started_at >= max_utterance_s:
                    self.get_logger().warning(
                        f"max_utterance_duration {max_utterance_s}s reached "
                        f"— force finalize"
                    )
                    self._finalize_and_publish(utterance_buf, speaking_started_at)
                    utterance_buf = bytearray()
                    pre_roll.clear()
                    state = self.STATE_IDLE
                    speech_run_ms = 0
                    silence_run_ms = 0

    def _finalize_and_publish(self, buf: bytearray, started_at: float) -> None:
        dur_s = len(buf) / (self._cfg.sample_rate * INT16_BYTES)
        elapsed_s = time.monotonic() - started_at
        msg = UInt8MultiArray()
        msg.data = bytes(buf)
        sub_count = self._pub.get_subscription_count()
        self._pub.publish(msg)
        self.get_logger().info(
            f"published utterance: {len(buf)}B "
            f"({dur_s:.2f}s audio, {elapsed_s:.2f}s wall) "
            f"→ {sub_count} sub(s)"
        )

    def destroy_node(self):
        self._stop.set()
        self._terminate_parecord()
        if self._thread.is_alive():
            self._thread.join(timeout=5.0)
        return super().destroy_node()


def main(args=None) -> None:
    rclpy.init(args=args)
    node = AudioGatewayNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
