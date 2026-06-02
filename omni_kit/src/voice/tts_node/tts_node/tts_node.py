"""tts_node — edge-tts (Microsoft Edge online TTS) Korean speech synthesis.

Subscribes /tts/text (std_msgs/String). Each utterance:
  1. Korean-number normalization (Fix B): "1번" → "일 번" so 한자어 수사로
     발화. edge-tts가 디폴트로 고유어("한 번")로 읽어 시연 의미 헷갈림 방지.
  2. edge-tts Communicate(text, voice, rate, volume, pitch).stream()
     → mp3 bytes 누적 (메모리, 5~50KB 견적).
  3. ffmpeg subprocess: mp3 stdin → s16le PCM 24kHz mono stdout.
  4. numpy int16 → sounddevice.play() blocking 재생 (worker thread).
  5. /tts/spoken (std_msgs/String) publish — 발화한 원문 텍스트 echo. 다른
     노드(예: llm_agent confirm_with_user)가 TTS 발화 완료 시점을 알 수
     있도록 — 일반 publish는 발화 시작 신호가 아니라 enqueue 신호이므로
     timer를 그 시점에 시작하면 발화 끝나기 전에 timeout 발생.

Phase 1 시연 한정. 오프라인 ko_KR TTS는 Phase 1.5+ backlog (D-24 참조).

External-library safety pattern (ARCHITECTURE.md §6.5 spirit):
  - edge_tts API exception → ROS log error + skip 발화. silent 실패 금지.
  - ffmpeg 종료코드 검사. != 0이면 ROS log error + skip.
  - sounddevice 재생 실패 (디바이스 없음 등) → ROS log error + skip.
  - 한 발화 실패해도 worker thread는 살아있어 다음 발화 처리.

Voice 교체: launch 인자 또는 ROS2 파라미터로 즉시 교체.
  ros2 run tts_node tts_node --ros-args -p voice:=ko-KR-InJoonNeural
"""

from __future__ import annotations

import asyncio
import re
import subprocess
import threading
from queue import Queue
from typing import Optional

import numpy as np
import rclpy
import sounddevice as sd
from rclpy.node import Node
from std_msgs.msg import String


# Korean digit → 한자어 수사 매핑 (Fix B).
# 매핑은 단순. Phase 1.5+에서 KoNLPy·별 라이브러리 backlog.
_KOREAN_DIGIT_MAP = {
    "0": "공", "1": "일", "2": "이", "3": "삼", "4": "사",
    "5": "오", "6": "육", "7": "칠", "8": "팔", "9": "구",
}
_DIGIT_BUN_RE = re.compile(r"(\d+)\s*번")
_PCM_SAMPLE_RATE_HZ = 24000  # ffmpeg decode target (edge-tts mp3 → 24kHz mono)


def korean_number_normalize(text: str) -> str:
    """Convert "<digit>번" to "<한자어> 번" so edge-tts reads it as 한자어 수사.

    예: "1번에서 5번으로" → "일 번에서 오 번으로"
        "10번"           → "일공 번"   (단순 자릿수 분해 — 시연 충분)
    """
    def _repl(m: re.Match) -> str:
        digits = m.group(1)
        spelled = "".join(_KOREAN_DIGIT_MAP[d] for d in digits)
        return f"{spelled} 번"
    return _DIGIT_BUN_RE.sub(_repl, text)


class TtsNode(Node):
    def __init__(self) -> None:
        super().__init__("tts_node")

        self.declare_parameter("text_topic", "/tts/text")
        self.declare_parameter("spoken_topic", "/tts/spoken")
        # Default voice: ko-KR-SunHiNeural (Female).
        # Hyunsu Multilingual은 "일 번"이 "이 번"으로 들려 1번/2번 구분 함정 → 회피.
        # SunHi는 "일" 발음 명료 + 합성 ~0.93s (Hyunsu ~2.84s 대비 3배 빠름, AC-2 마진 ↑).
        # 다국어 voice는 Phase 1.5+ ko+en 다국어 시연 시점에 별도 검토.
        self.declare_parameter("voice", "ko-KR-SunHiNeural")
        self.declare_parameter("rate", "+0%")
        self.declare_parameter("volume", "+0%")
        self.declare_parameter("pitch", "+0Hz")
        self.declare_parameter("normalize_korean_numbers", True)

        text_topic = self.get_parameter("text_topic").value
        spoken_topic = self.get_parameter("spoken_topic").value
        self._voice = self.get_parameter("voice").value
        self._rate = self.get_parameter("rate").value
        self._volume = self.get_parameter("volume").value
        self._pitch = self.get_parameter("pitch").value
        self._normalize = bool(self.get_parameter("normalize_korean_numbers").value)

        # Lazy-import so package install error surfaces here, not at module load.
        try:
            import edge_tts  # noqa: F401
        except ImportError as exc:
            self.get_logger().fatal(
                f"edge-tts not installed: {exc}. "
                f"Run: python3 -m pip install --user edge-tts"
            )
            raise

        # Verify ffmpeg presence — fail-fast.
        try:
            subprocess.run(
                ["ffmpeg", "-version"], check=True,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
        except (FileNotFoundError, subprocess.CalledProcessError) as exc:
            self.get_logger().fatal(
                f"ffmpeg not available: {exc}. apt install ffmpeg required."
            )
            raise

        # Default sounddevice device — ALSA default → PulseAudio redirect 흐름 정합.
        # 직전 fix (sd.default.device='pulse')는 PortAudio device list에서 'pulse'
        # 매칭 박지 마 박힌 함정 (ValueError: No output device matching 'pulse') —
        # PortAudio backend가 PulseAudio hostapi 박지 마 박힌 흐름 + libasound2-plugins
        # + /etc/asound.conf 미박힘 흐름.
        # Dockerfile에 libasound2-plugins (ALSA type pulse plugin) + /etc/asound.conf
        # (pcm.!default type pulse + fallback sysdefault) 박힌 흐름 = ALSA default
        # device가 PulseAudio 자동 redirect 박는 흐름 = 'default' 명시 정합.
        # host 환경 PulseAudio default 박힌 흐름 = 무관 (PulseAudio 박지 마 박힌
        # 헤드리스 환경은 sysdefault fallback — best-effort).
        try:
            sd.default.device = "default"
        except Exception as exc:
            self.get_logger().warn(
                f"sounddevice default 'default' 박지 마: "
                f"{type(exc).__name__}: {exc} — ALSA fallback 박을 거 "
                f"(sample rate 함정 가능)"
            )

        self.get_logger().info(
            f"tts_node ready: voice={self._voice} rate={self._rate} "
            f"volume={self._volume} pitch={self._pitch} "
            f"normalize_korean_numbers={self._normalize}"
        )

        # Worker queue + thread (직렬 재생, 한 발화 끝날 때까지 다음 발화 대기).
        self._queue: Queue[Optional[str]] = Queue()
        self._stop_event = threading.Event()
        self._worker = threading.Thread(target=self._worker_loop, daemon=True)
        self._worker.start()

        self._sub = self.create_subscription(
            String, text_topic, self._on_text, 10,
        )
        self._spoken_pub = self.create_publisher(String, spoken_topic, 10)
        self.get_logger().info(
            f"subscribed: {text_topic} ; publishing: {spoken_topic}"
        )

        # Fail-fast on duplicate-instance graph state — two tts_nodes would
        # both consume each /tts/text message, queueing the same utterance
        # twice (dual-playback 함정).
        _fail_on_duplicate_node(self)

    # ------------------------------------------------------------------
    def _on_text(self, msg: String) -> None:
        text = (msg.data or "").strip()
        if not text:
            self.get_logger().info("ignored empty /tts/text")
            return
        self.get_logger().info(f"queued: {text!r} (qsize={self._queue.qsize()})")
        self._queue.put(text)

    # ------------------------------------------------------------------
    def _worker_loop(self) -> None:
        while not self._stop_event.is_set():
            text = self._queue.get()
            if text is None:
                return
            try:
                self._synthesize_and_play(text)
            except Exception as exc:  # never let the worker die
                self.get_logger().error(
                    f"tts pipeline crashed for {text!r}: "
                    f"{type(exc).__name__}: {exc}"
                )

    # ------------------------------------------------------------------
    def _synthesize_and_play(self, text: str) -> None:
        spoken = korean_number_normalize(text) if self._normalize else text
        if spoken != text:
            self.get_logger().info(f"  normalized: {spoken!r}")

        t0 = self.get_clock().now().nanoseconds

        # 1. edge-tts → mp3 bytes
        try:
            mp3 = asyncio.run(self._fetch_mp3(spoken))
        except Exception as exc:
            self.get_logger().error(
                f"edge-tts fetch failed: {type(exc).__name__}: {exc} "
                f"(network down? voice {self._voice!r} invalid?)"
            )
            return
        if not mp3:
            self.get_logger().error("edge-tts returned empty audio")
            return
        fetch_ms = (self.get_clock().now().nanoseconds - t0) / 1e6

        # 2. ffmpeg decode mp3 → s16le PCM 24kHz mono
        try:
            pcm = self._decode_mp3(mp3)
        except RuntimeError as exc:
            self.get_logger().error(f"ffmpeg decode failed: {exc}")
            return
        decode_ms = (self.get_clock().now().nanoseconds - t0) / 1e6 - fetch_ms

        # 3. sounddevice play (blocking — keeps utterances serialized)
        dur_s = pcm.size / _PCM_SAMPLE_RATE_HZ
        try:
            sd.play(pcm, samplerate=_PCM_SAMPLE_RATE_HZ, blocking=True)
        except Exception as exc:
            self.get_logger().error(
                f"sounddevice playback failed: {type(exc).__name__}: {exc}"
            )
            return

        total_ms = (self.get_clock().now().nanoseconds - t0) / 1e6
        self.get_logger().info(
            f"spoken: mp3={len(mp3)}B pcm={pcm.size}samp ({dur_s:.2f}s) "
            f"fetch={fetch_ms:.0f}ms decode={decode_ms:.0f}ms total={total_ms:.0f}ms"
        )
        # echo the original (un-normalized) text so subscribers can match
        # against the prompt they sent (P5 fix — confirm_with_user starts its
        # response timeout only after this signal arrives).
        self._spoken_pub.publish(String(data=text))

    # ------------------------------------------------------------------
    async def _fetch_mp3(self, text: str) -> bytes:
        import edge_tts
        comm = edge_tts.Communicate(
            text=text, voice=self._voice,
            rate=self._rate, volume=self._volume, pitch=self._pitch,
        )
        chunks: list[bytes] = []
        async for chunk in comm.stream():
            if chunk["type"] == "audio":
                chunks.append(chunk["data"])
        return b"".join(chunks)

    # ------------------------------------------------------------------
    @staticmethod
    def _decode_mp3(mp3: bytes) -> np.ndarray:
        proc = subprocess.run(
            [
                "ffmpeg", "-loglevel", "error",
                "-i", "pipe:0",
                "-f", "s16le", "-acodec", "pcm_s16le",
                "-ar", str(_PCM_SAMPLE_RATE_HZ), "-ac", "1",
                "pipe:1",
            ],
            input=mp3, capture_output=True, check=False,
        )
        if proc.returncode != 0:
            stderr = proc.stderr.decode("utf-8", errors="replace")[-400:]
            raise RuntimeError(f"ffmpeg rc={proc.returncode}: {stderr}")
        if not proc.stdout:
            raise RuntimeError("ffmpeg produced empty PCM")
        return np.frombuffer(proc.stdout, dtype=np.int16)

    # ------------------------------------------------------------------
    def shutdown(self) -> None:
        self._stop_event.set()
        self._queue.put(None)
        self._worker.join(timeout=2.0)


def _fail_on_duplicate_node(node: Node, settle_s: float = 0.5) -> None:
    """Raise if another node with this exact name is already on the DDS graph.

    Two tts_nodes would each consume every /tts/text message, queueing the
    same utterance twice and producing dual playback.
    """
    import time
    time.sleep(settle_s)  # let DDS discovery settle
    self_name = node.get_name()
    names = [n for n, _ns in node.get_node_names_and_namespaces()]
    count = sum(1 for n in names if n == self_name)
    if count > 1:
        msg = (
            f"DUPLICATE NODE — another {self_name!r} is already on the graph "
            f"(count={count}). Two instances would play every utterance twice. "
            f"Cleanup: pkill -9 -f 'voice_stack|llm_agent_node|tts_node' ; "
            f"ros2 daemon stop ; rm -f /dev/shm/fastrtps_* ; ros2 daemon start"
        )
        node.get_logger().fatal(msg)
        raise RuntimeError(f"duplicate node detected: {self_name}")


def main(args=None) -> None:
    rclpy.init(args=args)
    node = TtsNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.shutdown()
        node.destroy_node()
        if rclpy.ok():  # avoid double-shutdown RCLError on SIGINT
            rclpy.shutdown()


if __name__ == "__main__":
    main()
