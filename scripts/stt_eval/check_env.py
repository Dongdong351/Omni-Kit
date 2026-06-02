#!/usr/bin/env python3
"""faster-whisper environment check + latency bench for voice_robot stt_node.

What it verifies (in order):
  1. ctranslate2 CUDA device count > 0 (GPU visible to CTranslate2).
  2. large-v3-turbo model loads on requested device / compute_type.
  3. A short synthetic 1-second sine wav transcribes without crashing.

Latency bench mode (NEW):
  Pass `--trials N` (default 5) to run multiple transcribe calls per input.
  First call = "cold" (counted separately); remaining N-1 = "warm" (p50/p95
  + mean reported). Pass `--wavs DIR` (default scripts/stt_eval/samples/)
  to point at a directory of 16 kHz mono int16 wav files; each wav is
  measured independently. If the dir is missing or empty, the script falls
  back to the original 1-second sine.

Output: human-readable lines + a final summary line containing wall-clock
times for model load and inference. Exit code 0 = green, 1 = red.

Usage:
  python3 scripts/stt_eval/check_env.py                # cuda + float16 (original)
  python3 scripts/stt_eval/check_env.py --device cpu --compute_type int8
  python3 scripts/stt_eval/check_env.py --wav samples/hello.wav

  # Latency bench across the samples directory, 10 trials each:
  python3 scripts/stt_eval/check_env.py --device cpu --compute_type int8 \\
      --trials 10 --wavs scripts/stt_eval/samples

Notes (CUDA 13 / faster-whisper):
  CTranslate2 4.x is built against CUDA 12 / cuDNN 9. Driver 580.x exposes
  CUDA 13.0, but the userland libs the CT2 wheel actually links are bundled
  inside the python wheel — system CUDA version mostly does not matter. If
  cublas/cudnn fails to load, fall back to --compute_type int8 on cuda or
  drop to --device cpu and register the symptom as a new troubleshooting
  entry (T-07 candidate).
"""

from __future__ import annotations

import argparse
import math
import statistics
import struct
import sys
import tempfile
import time
import wave
from pathlib import Path
from typing import List, Tuple


def _green(msg: str) -> None:
    print(f"  [OK]  {msg}")


def _red(msg: str) -> None:
    print(f"  [FAIL] {msg}", file=sys.stderr)


def _info(msg: str) -> None:
    print(f"  [..]  {msg}")


def _make_sine_wav(path: Path, freq_hz: float = 440.0, dur_s: float = 1.0,
                   sample_rate: int = 16000) -> None:
    n = int(sample_rate * dur_s)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sample_rate)
        for i in range(n):
            sample = int(0.2 * 32767 * math.sin(2 * math.pi * freq_hz * i / sample_rate))
            w.writeframes(struct.pack("<h", sample))


def _wav_duration_s(path: Path) -> float:
    with wave.open(str(path), "rb") as w:
        n_frames = w.getnframes()
        rate = w.getframerate()
        return n_frames / float(rate) if rate else 0.0


def _percentile(values: List[float], pct: float) -> float:
    """Linear-interpolation percentile (matches numpy.percentile default)."""
    if not values:
        return 0.0
    if len(values) == 1:
        return values[0]
    s = sorted(values)
    k = (len(s) - 1) * (pct / 100.0)
    f = int(k)
    c = min(f + 1, len(s) - 1)
    if f == c:
        return s[f]
    return s[f] + (s[c] - s[f]) * (k - f)


def _measure_wav(model, wav_path: Path, language: str, trials: int) -> Tuple[float, List[float]]:
    """Run `trials` transcribes on one wav. Return (cold_s, [warm_s, ...])."""
    cold_s = 0.0
    warm_times: List[float] = []
    for i in range(trials):
        t0 = time.perf_counter()
        segments, _info = model.transcribe(
            str(wav_path),
            language=language,
            beam_size=5,
            vad_filter=True,
        )
        # Force the generator to fully execute.
        list(segments)
        elapsed = time.perf_counter() - t0
        if i == 0:
            cold_s = elapsed
        else:
            warm_times.append(elapsed)
    return cold_s, warm_times


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--model", default="large-v3-turbo")
    parser.add_argument("--device", default="cuda", choices=["cuda", "cpu", "auto"])
    parser.add_argument("--compute_type", default="float16",
                        help="cuda: float16/int8_float16/int8 ; cpu: int8/float32")
    parser.add_argument("--wav", default=None,
                        help="optional wav file (16 kHz mono recommended). "
                             "If omitted, a 1-second 440 Hz sine is generated.")
    parser.add_argument("--language", default="ko")
    parser.add_argument("--trials", type=int, default=5,
                        help="transcribes per input (first=cold, rest=warm). "
                             "Default 5; pass 1 to skip warm stats (original behavior).")
    parser.add_argument("--wavs", default="scripts/stt_eval/samples",
                        help="directory of 16 kHz mono int16 wav files. "
                             "When non-empty, --wav and the sine fallback are ignored.")
    args = parser.parse_args()

    print(f"== faster-whisper env check ==")
    print(f"   model={args.model} device={args.device} compute_type={args.compute_type} trials={args.trials}")

    # 1. CTranslate2 visibility.
    try:
        import ctranslate2  # type: ignore
        cuda_count = ctranslate2.get_cuda_device_count()
        _green(f"ctranslate2 {ctranslate2.__version__} loaded; cuda_device_count={cuda_count}")
        if args.device == "cuda" and cuda_count == 0:
            _red("device=cuda but ctranslate2 sees 0 CUDA devices — fall back to --device cpu")
            return 1
    except Exception as exc:  # pragma: no cover - environment probe
        _red(f"ctranslate2 import failed: {exc}")
        return 1

    # 2. faster-whisper model load.
    try:
        from faster_whisper import WhisperModel  # type: ignore
        import faster_whisper  # type: ignore
        _info(f"faster_whisper {faster_whisper.__version__}, loading model ...")
        t0 = time.perf_counter()
        model = WhisperModel(
            args.model,
            device=args.device,
            compute_type=args.compute_type,
        )
        load_s = time.perf_counter() - t0
        _green(f"model loaded in {load_s:.2f}s")
    except Exception as exc:
        _red(f"WhisperModel load failed: {exc}")
        return 1

    # 3. Resolve input wav list.
    cleanup_path: Path | None = None
    wavs: List[Path] = []
    wavs_dir = Path(args.wavs) if args.wavs else None
    if wavs_dir is not None and wavs_dir.is_dir():
        wavs = sorted(p for p in wavs_dir.glob("*.wav") if p.is_file())
    if not wavs:
        # Backward-compat fallback path: explicit --wav, or synthesise a sine.
        if args.wav:
            wav_path = Path(args.wav)
            if not wav_path.exists():
                _red(f"--wav not found: {wav_path}")
                return 1
            wavs = [wav_path]
        else:
            tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
            cleanup_path = Path(tmp.name)
            tmp.close()
            _make_sine_wav(cleanup_path)
            _info(f"using synthetic 1s sine wav: {cleanup_path}")
            wavs = [cleanup_path]
    else:
        _info(f"using {len(wavs)} wav(s) from {wavs_dir}")

    # 4. Run trials.
    infer_s = 0.0  # populated for the legacy summary line
    rows: List[Tuple[str, float, float, float, float, float, float]] = []
    try:
        for wav_path in wavs:
            dur_s = _wav_duration_s(wav_path)
            cold_s, warm_times = _measure_wav(model, wav_path, args.language, args.trials)
            warm_p50 = _percentile(warm_times, 50.0)
            warm_p95 = _percentile(warm_times, 95.0)
            warm_mean = statistics.fmean(warm_times) if warm_times else 0.0
            rtf = (warm_mean / dur_s) if (warm_mean and dur_s) else 0.0
            rows.append((wav_path.name, dur_s, cold_s, warm_p50, warm_p95, warm_mean, rtf))
            infer_s = cold_s  # last cold time kept for legacy summary

        # Per-wav table.
        if rows:
            print()
            print(f"   {'wav':<32}  {'dur_s':>6}  {'cold_s':>7}  {'p50_s':>6}  {'p95_s':>6}  {'mean_s':>7}  {'RTF':>5}")
            print(f"   {'-' * 32}  {'-' * 6}  {'-' * 7}  {'-' * 6}  {'-' * 6}  {'-' * 7}  {'-' * 5}")
            for name, dur, cold, p50, p95, mean, rtf in rows:
                print(
                    f"   {name[:32]:<32}  {dur:>6.2f}  {cold:>7.3f}  "
                    f"{p50:>6.3f}  {p95:>6.3f}  {mean:>7.3f}  {rtf:>5.2f}"
                )
        _green(f"inference ok across {len(wavs)} wav(s), trials={args.trials}")
    except Exception as exc:
        _red(f"transcribe failed: {exc}")
        return 1
    finally:
        if cleanup_path is not None:
            try:
                cleanup_path.unlink()
            except OSError:
                pass

    print(f"== summary: load={load_s:.2f}s infer={infer_s:.2f}s "
          f"device={args.device} compute_type={args.compute_type} ==")
    return 0


if __name__ == "__main__":
    sys.exit(main())
