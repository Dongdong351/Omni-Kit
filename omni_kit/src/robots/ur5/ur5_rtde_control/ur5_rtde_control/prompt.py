"""키보드 입력 + 출력 포맷터.

`/dev/tty`를 직접 열어서 입력 받음. ros2 launch가 stdin을 자식 프로세스에
forward하지 않아도 키보드 입력이 동작.

- prompt_key:   raw 1글자 즉시 반응 (Enter 불필요)
- confirm:      raw 1글자 (y/n + Enter 둘 다 허용)
- prompt_str/int/float/floats: line input (Enter 필요)
"""

import math
import os
import sys
import termios
import tty
from typing import Optional


_tty_in = None
_tty_out = None


def _ensure_tty() -> tuple:
    """/dev/tty를 입력/출력 모두 직접 사용. ros2 launch 환경 회피용."""
    global _tty_in, _tty_out
    if _tty_in is None:
        _tty_in = open("/dev/tty", "r")
    if _tty_out is None:
        try:
            _tty_out = open("/dev/tty", "w")
        except OSError:
            _tty_out = sys.stdout
    return _tty_in, _tty_out


def _write(text: str) -> None:
    _, out = _ensure_tty()
    out.write(text)
    out.flush()


def say(text: str = "") -> None:
    """사용자 인터랙션 출력을 /dev/tty로 직접 — ros2 launch buffer 우회.

    print()를 쓰면 launch가 stdout을 capture해서 비동기로 화면에 보여주는데,
    /dev/tty 출력(prompt 등)과 timing이 어긋나 입력 순서가 뒤섞여 보임.
    """
    _write(text + "\n")


def _read_raw_char() -> str:
    """/dev/tty를 raw mode로 잠깐 전환해서 1글자 read 후 복원."""
    inp, _ = _ensure_tty()
    fd = inp.fileno()
    old = termios.tcgetattr(fd)
    try:
        tty.setraw(fd)
        ch = inp.read(1)
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)
    return ch


def _read_line() -> str:
    inp, _ = _ensure_tty()
    return inp.readline().rstrip("\n")


def prompt_key(label: str, valid: str) -> Optional[str]:
    """raw 1글자 즉시 입력. valid에 없으면 None."""
    _write(f"{label}: ")
    ch = _read_raw_char()
    if ch in ("\x03", "\x04"):   # Ctrl-C, Ctrl-D
        raise KeyboardInterrupt
    ch_lower = ch.lower()
    _write(ch_lower + "\n")
    if ch_lower not in valid:
        _write(f"  invalid key: {ch!r} (expected one of {sorted(valid)})\n")
        return None
    return ch_lower


def prompt_str(label: str) -> str:
    _write(f"{label}> ")
    return _read_line().strip()


def prompt_int(label: str, default: Optional[int] = None) -> Optional[int]:
    text = prompt_str(
        f"{label} (default={default if default is not None else '(required)'})"
    )
    if not text:
        return default
    try:
        return int(text)
    except ValueError as exc:
        _write(f"  {label}: parse error: {exc}\n")
        return None


def prompt_float(label: str, default: Optional[float] = None) -> Optional[float]:
    text = prompt_str(
        f"{label} (default={default if default is not None else '(required)'})"
    )
    if not text:
        return default
    try:
        return float(text)
    except ValueError as exc:
        _write(f"  {label}: parse error: {exc}\n")
        return None


def prompt_floats(
    label: str,
    n: int,
    default: Optional[list[float]] = None,
) -> Optional[list[float]]:
    default_str = (
        " ".join(f"{v:.4f}" for v in default) if default is not None else "(no default)"
    )
    text = prompt_str(f"{label} ({n} floats, default=[{default_str}])")
    if not text:
        if default is None:
            _write(f"  {label}: input required\n")
            return None
        return list(default)
    parts = text.split()
    if len(parts) != n:
        _write(f"  {label}: expected {n} floats, got {len(parts)}\n")
        return None
    try:
        return [float(p) for p in parts]
    except ValueError as exc:
        _write(f"  {label}: parse error: {exc}\n")
        return None


def confirm(msg: str = "execute?", default: bool = False) -> bool:
    suffix = "[Y/n]" if default else "[y/N]"
    _write(f"{msg} {suffix} ")
    ch = _read_raw_char()
    if ch in ("\x03", "\x04"):
        raise KeyboardInterrupt
    _write(ch + "\n")
    if ch in ("\r", "\n", " "):
        return default
    return ch.lower() in ("y",)


def format_joint(q: list[float]) -> str:
    rad = " ".join(f"{v:+.4f}" for v in q)
    deg = " ".join(f"{math.degrees(v):+7.2f}" for v in q)
    return f"  joint rad: [{rad}]\n  joint deg: [{deg}]"


def format_tcp(tcp: list[float]) -> str:
    x, y, z, rx, ry, rz = tcp
    return (
        f"  pos (mm): [{x * 1000:+8.2f}, {y * 1000:+8.2f}, {z * 1000:+8.2f}]\n"
        f"  rot (deg): [{math.degrees(rx):+7.2f}, {math.degrees(ry):+7.2f}, {math.degrees(rz):+7.2f}]"
    )
