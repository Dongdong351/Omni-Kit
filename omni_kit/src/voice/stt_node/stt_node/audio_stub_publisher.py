"""
audio_stub_publisher — stand-in for audio_gateway during Session 5 (b).

Two input modes:
  --wav <path>     read a wav file (any sample rate / channels — converted to
                   16 kHz mono int16) and publish a single utterance.
  --mic            capture from PulseAudio via parecord(1). Press Enter to
                   start, Enter again to stop. The recorded buffer is
                   published as one utterance.

Output topic: /audio/utterance (std_msgs/UInt8MultiArray, raw int16 PCM).

Why parecord and not sounddevice: sounddevice needs the system PortAudio
shared lib (libportaudio2). parecord ships with the OS, picks up the
PulseAudio default source — including the wired headset mic (D-07: BLE
mic is HFP-downsampled and forbidden).
"""

from __future__ import annotations

import argparse
import os
import signal
import subprocess
import sys
import threading
import time
import wave
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import rclpy
from rclpy.node import Node
from std_msgs.msg import UInt8MultiArray


SAMPLE_RATE_HZ = 16000
PARECORD_LATENCY_MSEC = 50
PARECORD_PROCESS_TIME_MSEC = 20


@dataclass(frozen=True)
class ParecordCapture:
    pcm: np.ndarray
    elapsed_s: float
    returncode: int | None
    stderr: str


def _decode_stderr(stderr: bytes | None) -> str:
    if not stderr:
        return ""
    return stderr.decode("utf-8", errors="replace").strip()


def _read_process_stderr(proc: subprocess.Popen) -> str:
    if proc.stderr is None:
        return ""
    return _decode_stderr(proc.stderr.read())


def _build_parecord_cmd(source: str | None) -> list[str]:
    cmd = [
        "parecord",
        f"--rate={SAMPLE_RATE_HZ}",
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


def _terminate_parecord(proc: subprocess.Popen, timeout_s: float = 2.0) -> None:
    _send_process_group_signal(proc, signal.SIGTERM)
    try:
        proc.wait(timeout=timeout_s)
    except subprocess.TimeoutExpired:
        _send_process_group_signal(proc, signal.SIGKILL)
        proc.wait(timeout=1.0)


def _wav_to_int16_mono_16k(wav_path: Path) -> np.ndarray:
    import soundfile as sf  # local import: optional dep
    audio, sr = sf.read(str(wav_path), dtype="float32", always_2d=False)
    if audio.ndim == 2:  # stereo -> mono
        audio = audio.mean(axis=1)
    if sr != SAMPLE_RATE_HZ:
        # naive resample via numpy interp; fine for stub testing.
        ratio = SAMPLE_RATE_HZ / float(sr)
        n_out = int(round(audio.shape[0] * ratio))
        x_old = np.linspace(0.0, 1.0, num=audio.shape[0], endpoint=False)
        x_new = np.linspace(0.0, 1.0, num=n_out, endpoint=False)
        audio = np.interp(x_new, x_old, audio).astype(np.float32)
    pcm = np.clip(audio, -1.0, 1.0)
    pcm = (pcm * 32767.0).astype(np.int16)
    return pcm


def _record_with_parecord_capture(
    source: str | None,
    duration_s: float | None,
) -> ParecordCapture:
    """
    Capture mic audio.

    If `duration_s` is set, record for that many seconds (non-interactive).
    Otherwise wait for Enter to start, Enter again to stop (interactive).
    """
    cmd = _build_parecord_cmd(source)

    if duration_s is not None:
        print(f"[stub] recording {duration_s:.1f}s NOW ...", flush=True)
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            start_new_session=True,
        )
        started_at = time.monotonic()
        try:
            out, err = proc.communicate(timeout=duration_s)
        except subprocess.TimeoutExpired:
            _send_process_group_signal(proc, signal.SIGTERM)
            try:
                out, err = proc.communicate(timeout=2)
            except subprocess.TimeoutExpired:
                _send_process_group_signal(proc, signal.SIGKILL)
                out, err = proc.communicate()
        pcm = np.frombuffer(out, dtype=np.int16)
        elapsed_s = time.monotonic() - started_at
        print(f"[stub] captured {pcm.size} samples ({pcm.size / SAMPLE_RATE_HZ:.2f}s)")
        return ParecordCapture(
            pcm=pcm,
            elapsed_s=elapsed_s,
            returncode=proc.returncode,
            stderr=_decode_stderr(err),
        )

    print("[stub] press Enter to START recording ...", end="", flush=True)
    sys.stdin.readline()

    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        start_new_session=True,
    )
    started_at = time.monotonic()
    print("[stub] recording — press Enter to STOP ...", end="", flush=True)

    buf = bytearray()

    def _reader():
        assert proc.stdout is not None
        while True:
            chunk = proc.stdout.read(4096)
            if not chunk:
                break
            buf.extend(chunk)

    t = threading.Thread(target=_reader, daemon=True)
    t.start()

    sys.stdin.readline()
    _terminate_parecord(proc)
    t.join(timeout=1)

    pcm = np.frombuffer(bytes(buf), dtype=np.int16)
    elapsed_s = time.monotonic() - started_at
    print(f"[stub] captured {pcm.size} samples ({pcm.size / SAMPLE_RATE_HZ:.2f}s)")
    return ParecordCapture(
        pcm=pcm,
        elapsed_s=elapsed_s,
        returncode=proc.returncode,
        stderr=_read_process_stderr(proc),
    )


def _record_with_parecord(source: str | None, duration_s: float | None) -> np.ndarray:
    return _record_with_parecord_capture(source, duration_s).pcm


def _save_wav_int16(pcm: np.ndarray, path: Path) -> None:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SAMPLE_RATE_HZ)
        w.writeframes(pcm.tobytes())


class AudioStubPublisher(Node):
    def __init__(self, topic: str) -> None:
        super().__init__("audio_stub_publisher")
        self._pub = self.create_publisher(UInt8MultiArray, topic, 10)
        self.get_logger().info(f"publishing on {topic}")

    def publish_pcm(
        self,
        pcm: np.ndarray,
        *,
        wait_for_subs: int = 1,
        sub_wait_timeout_s: float = 5.0,
        post_publish_spin_s: float = 1.5,
    ) -> None:
        """
        Publish a single utterance after matching subscribers.

        Wait for at least `wait_for_subs` matched subscriptions first.

        Without this gate, a fresh launch loses the first audio frame:
        DDS discovery typically takes 1-3s to match stt_node, but the
        --once stub publishes immediately and tears down ~0.5s later, so
        the publication races discovery and stt_node never receives.
        """
        if pcm.dtype != np.int16:
            raise ValueError(f"expected int16 pcm, got {pcm.dtype}")
        import time
        start = time.monotonic()
        while self._pub.get_subscription_count() < wait_for_subs:
            if time.monotonic() - start > sub_wait_timeout_s:
                self.get_logger().warning(
                    f"only {self._pub.get_subscription_count()} subscriber(s) "
                    f"after {sub_wait_timeout_s:.1f}s — publishing anyway "
                    f"(audio may be lost — is stt_node running?)"
                )
                break
            rclpy.spin_once(self, timeout_sec=0.2)
        sub_count = self._pub.get_subscription_count()

        msg = UInt8MultiArray()
        msg.data = pcm.tobytes()
        self._pub.publish(msg)
        self.get_logger().info(
            f"published {len(msg.data)} bytes "
            f"({pcm.size / SAMPLE_RATE_HZ:.2f}s @ {SAMPLE_RATE_HZ}Hz) "
            f"to {sub_count} subscriber(s)"
        )
        # Reliable QoS still needs the middleware to actually flush the
        # message before the publisher is destroyed.
        deadline = time.monotonic() + post_publish_spin_s
        while time.monotonic() < deadline:
            rclpy.spin_once(self, timeout_sec=0.1)


def main(args=None) -> None:
    parser = argparse.ArgumentParser()
    src = parser.add_mutually_exclusive_group(required=True)
    src.add_argument("--wav", type=Path, help="path to a wav file")
    src.add_argument("--mic", action="store_true",
                     help="capture from PulseAudio via parecord")
    parser.add_argument("--source", default=None,
                        help="parecord PulseAudio source (default = system default)")
    parser.add_argument("--duration", type=float, default=None,
                        help="(--mic only) record fixed N seconds non-interactively")
    parser.add_argument("--save", type=Path, default=None,
                        help="optional: also save captured audio to this wav path")
    parser.add_argument("--topic", default="/audio/utterance")
    cli, ros_argv = parser.parse_known_args(args=args)

    rclpy.init(args=ros_argv)
    node = AudioStubPublisher(cli.topic)
    try:
        if cli.wav:
            pcm = _wav_to_int16_mono_16k(cli.wav)
            capture = None
        else:
            capture = _record_with_parecord_capture(cli.source, cli.duration)
            pcm = capture.pcm
            if cli.save:
                _save_wav_int16(pcm, cli.save)
                node.get_logger().info(f"saved capture: {cli.save}")
        if pcm.size == 0:
            if capture is None:
                node.get_logger().error("loaded 0 samples — nothing published")
            else:
                node.get_logger().error(
                    "captured 0 samples — nothing published "
                    f"(elapsed={capture.elapsed_s:.2f}s, "
                    f"parecord_returncode={capture.returncode})"
                )
                if capture.stderr:
                    node.get_logger().error(f"parecord stderr: {capture.stderr}")
            raise SystemExit(2)
        else:
            # publish_pcm() now waits for subscribers and post-publish flush
            # internally — no extra spin needed here.
            node.publish_pcm(pcm)
    finally:
        node.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()
