"""명령 소스 추상화 레이어.

KeyboardCommandSource  → 현재 사용
STTCommandSource       → 추후 교체 대상

슬롯 키 매핑:
  '1'~'4' → pick_1 ~ pick_4
  '5'~'8' → place_1 ~ place_4

명령 형식:
  - 두 자리 숫자 "<source><target>" : source 슬롯에서 잡아 target 슬롯에 놓기
      예) "15" = pick_1 → place_1   "53" = place_1 → pick_3   "82" = place_4 → pick_2
  - "m<slot>"       : 해당 슬롯 자세로 이동 후 정지 (측정·조정용)
                       예) "m1" = pick_1 자세로 이동, "m6" = place_2 자세로 이동
  - 'z' / 'Z'       : 현재 위치에서 +z offset 이동/복귀 테스트
  - 'q' / Ctrl-C    : 종료
"""

import tty
import termios
from abc import ABC, abstractmethod
from dataclasses import dataclass
from queue import Queue, Empty
from typing import Dict, Optional, Union

import rclpy
from rclpy.node import Node
from std_msgs.msg import String


# 1~8 키 → 픽플레이스 슬롯 이름. SlotCommand(<src><tgt> 두 자리)는 이것만 사용.
SLOT_KEY_MAP: Dict[str, str] = {
    "1": "pick_1",  "2": "pick_2",  "3": "pick_3",  "4": "pick_4",
    "5": "place_1", "6": "place_2", "7": "place_3", "8": "place_4",
}

# a/b/c 키 → 안전 테스트 슬롯 이름. m/j/r 명령에서만 사용 (픽플레이스 대상 아님).
TEST_KEY_MAP: Dict[str, str] = {
    "a": "test_a",
    "b": "test_b",
    "c": "test_c",
}


def _slot_from_key(ch: str) -> Optional[str]:
    """m/j/r 명령의 slot 키 — 1-8(SLOT_KEY_MAP) 또는 a/b/c(TEST_KEY_MAP)."""
    if ch in SLOT_KEY_MAP:
        return SLOT_KEY_MAP[ch]
    if ch in TEST_KEY_MAP:
        return TEST_KEY_MAP[ch]
    return None


@dataclass
class SlotCommand:
    """source 슬롯에서 잡아 target 슬롯에 놓는다."""
    source: str   # 예: "pick_1", "place_3"
    target: str

    # 이전 코드 호환용 alias
    @property
    def pick(self) -> str:
        return self.source

    @property
    def place(self) -> str:
        return self.target


@dataclass
class TestZOffsetCommand:
    """현재 위치에서 base frame z+ offset만큼 cartesian 이동 후 복귀."""


@dataclass
class MoveToSlotCommand:
    """해당 슬롯 자세로 직접 이동(joint motion) 후 정지. 측정·조정용."""
    slot: str   # 예: "pick_1", "place_3"


@dataclass
class BenchmarkCommand:
    """1→5, 2→6, 3→7, 4→8 자동 픽플레이스 + 사이클 시간 측정.
    ur5_waypoint_controller(MoveIt+passthrough)와 비교용."""


@dataclass
class RecordCommand:
    """현재 joint를 해당 슬롯에 저장 + yaml 갱신. 도구 교체 후 좌표 재측정용."""
    slot: str   # 예: "pick_1", "place_3"


@dataclass
class JogToSlotCommand:
    """안전 규칙 없이 단순 moveJ로 슬롯 joint 자세로 이동 (느린 속도, IK 우회).
    슬롯 좌표 검증·진단용. m<n>(above 거쳐 cartesian descent)와 다름."""
    slot: str


Command = Union[
    SlotCommand, TestZOffsetCommand, MoveToSlotCommand,
    BenchmarkCommand, RecordCommand, JogToSlotCommand,
]


class CommandSource(ABC):
    @abstractmethod
    def wait_for_command(self, logger) -> Optional[Command]:
        """명령을 기다린다. None=종료."""


class KeyboardCommandSource(CommandSource):
    """`/dev/tty`를 raw mode로 직접 읽어 명령을 받는다.
    ros2 launch처럼 stdin이 pipe인 환경에서도 동작.
    """

    QUIT_KEYS = {"q", "\x03"}   # q 또는 Ctrl-C
    TEST_Z_KEY = "z"
    MOVE_PREFIX = "m"
    BENCH_KEY = "b"
    RECORD_PREFIX = "r"
    JOG_PREFIX = "j"

    def wait_for_command(self, logger) -> Optional[Command]:
        logger.info(
            "입력: <source><target> = 픽플레이스(1-8)  |  "
            "m<slot> = 안전 이동(above 경유)  |  "
            "j<slot> = 단순 moveJ (느림, IK 우회)  |  "
            "r<slot> = 현재 좌표 기록  |  "
            "b = 벤치마크  |  z = Z 테스트  |  q = 종료   "
            "(슬롯: 1-4=pick, 5-8=place, a/b/c=안전 테스트 위치)"
        )

        with open("/dev/tty", "r") as tty_file:
            fd = tty_file.fileno()
            old_settings = termios.tcgetattr(fd)
            try:
                tty.setraw(fd)
                while True:
                    first_ch = tty_file.read(1).lower()
                    if first_ch in self.QUIT_KEYS:
                        logger.info("Quit command received.")
                        return None
                    if first_ch == self.TEST_Z_KEY:
                        logger.info("Z+ offset 테스트 명령 수신.")
                        return TestZOffsetCommand()
                    if first_ch == self.BENCH_KEY:
                        logger.info("Benchmark 명령 수신.")
                        return BenchmarkCommand()

                    # m<slot> — 슬롯으로 이동 후 정지
                    if first_ch == self.MOVE_PREFIX:
                        slot_ch = tty_file.read(1).lower()
                        if slot_ch in self.QUIT_KEYS:
                            logger.info("Quit command received.")
                            return None
                        slot_name = _slot_from_key(slot_ch)
                        if slot_name is None:
                            logger.warn(f"잘못된 슬롯 입력: m{slot_ch!r} (1-8 또는 a/b/c)")
                            continue
                        logger.info(f"슬롯 이동 명령 수신: {slot_name}")
                        return MoveToSlotCommand(slot=slot_name)

                    # r<slot> — 현재 joint를 해당 슬롯에 기록
                    if first_ch == self.RECORD_PREFIX:
                        slot_ch = tty_file.read(1).lower()
                        if slot_ch in self.QUIT_KEYS:
                            logger.info("Quit command received.")
                            return None
                        slot_name = _slot_from_key(slot_ch)
                        if slot_name is None:
                            logger.warn(f"잘못된 슬롯 입력: r{slot_ch!r} (1-8 또는 a/b/c)")
                            continue
                        logger.info(f"슬롯 기록 명령 수신: {slot_name}")
                        return RecordCommand(slot=slot_name)

                    # j<slot> — 슬롯 joint 자세로 단순 moveJ (IK 우회, 느린 속도)
                    if first_ch == self.JOG_PREFIX:
                        slot_ch = tty_file.read(1).lower()
                        if slot_ch in self.QUIT_KEYS:
                            logger.info("Quit command received.")
                            return None
                        slot_name = _slot_from_key(slot_ch)
                        if slot_name is None:
                            logger.warn(f"잘못된 슬롯 입력: j{slot_ch!r} (1-8 또는 a/b/c)")
                            continue
                        logger.info(f"단순 jog 명령 수신: {slot_name}")
                        return JogToSlotCommand(slot=slot_name)

                    # 두 자리 숫자 — source→target 픽플레이스
                    if first_ch not in SLOT_KEY_MAP:
                        logger.warn(f"잘못된 입력: {first_ch!r} (1-8, m, z, q)")
                        continue

                    tgt_ch = tty_file.read(1).lower()
                    if tgt_ch in self.QUIT_KEYS:
                        logger.info("Quit command received.")
                        return None
                    if tgt_ch not in SLOT_KEY_MAP:
                        logger.warn(f"잘못된 target 입력: {tgt_ch!r} (1-8)")
                        continue

                    if first_ch == tgt_ch:
                        logger.warn(f"source와 target이 같음: {first_ch!r}. 무시.")
                        continue

                    cmd = SlotCommand(
                        source=SLOT_KEY_MAP[first_ch],
                        target=SLOT_KEY_MAP[tgt_ch],
                    )
                    logger.info(f"명령 수신: {cmd.source} → {cmd.target}")
                    return cmd
            finally:
                termios.tcsetattr(fd, termios.TCSADRAIN, old_settings)


def _parse_command_text(text: str, logger) -> Optional[Command]:
    """공통 파서: KeyboardCommandSource와 RosTopicCommandSource가 동일 포맷을 쓰도록.

    인식 포맷 (소문자 가정):
      "<src><tgt>"  : SlotCommand (1-8 두 자리)
      "m<slot>"     : MoveToSlotCommand
      "z"           : TestZOffsetCommand
      그 외          : None (호출자가 무시 또는 종료 처리)
    """
    text = text.strip().lower()
    if text == "z":
        return TestZOffsetCommand()
    if text == "b":
        return BenchmarkCommand()
    if len(text) == 2 and text[0] == "m":
        slot_name = _slot_from_key(text[1])
        if slot_name:
            return MoveToSlotCommand(slot=slot_name)
    if len(text) == 2 and text[0] == "r":
        slot_name = _slot_from_key(text[1])
        if slot_name:
            return RecordCommand(slot=slot_name)
    if len(text) == 2 and text[0] == "j":
        slot_name = _slot_from_key(text[1])
        if slot_name:
            return JogToSlotCommand(slot=slot_name)
    if len(text) == 2 and text[0] in SLOT_KEY_MAP and text[1] in SLOT_KEY_MAP:
        if text[0] == text[1]:
            logger.warn(f"source==target: {text!r}. 무시.")
            return None
        return SlotCommand(
            source=SLOT_KEY_MAP[text[0]],
            target=SLOT_KEY_MAP[text[1]],
        )
    logger.warn(f"파싱 실패: {text!r}")
    return None


class RosTopicCommandSource(CommandSource):
    """`/ur5_command` (`std_msgs/String`) 토픽 구독.

    문자열 포맷은 KeyboardCommandSource와 동일:
      "15", "53", "m1", "m6", "z", "q"

    STT / GUI / 스크립트 등 외부 노드가 발행만 하면 slot_runner가 처리.
    """

    QUIT_VALUES = {"q", "quit", "exit"}

    def __init__(self, node: Node, topic: str = "/ur5_command"):
        self._node = node
        self._queue: Queue = Queue()
        self._topic = topic
        node.create_subscription(String, topic, self._on_msg, 10)

    def _on_msg(self, msg: String):
        self._queue.put(msg.data)

    def wait_for_command(self, logger) -> Optional[Command]:
        logger.info(f"명령 토픽 대기 중: {self._topic}")
        while rclpy.ok():
            # 토픽 콜백을 처리하기 위해 spin_once 필요 (slot_runner는 main에서 blocking 동작)
            rclpy.spin_once(self._node, timeout_sec=0.1)
            try:
                text = self._queue.get_nowait()
            except Empty:
                continue

            text_norm = text.strip().lower()
            if text_norm in self.QUIT_VALUES:
                logger.info(f"종료 명령 수신: {text!r}")
                return None

            cmd = _parse_command_text(text_norm, logger)
            if cmd is not None:
                # 명령별 로그
                if isinstance(cmd, SlotCommand):
                    logger.info(f"명령 수신: {cmd.source} → {cmd.target}")
                elif isinstance(cmd, MoveToSlotCommand):
                    logger.info(f"슬롯 이동 명령 수신: {cmd.slot}")
                elif isinstance(cmd, TestZOffsetCommand):
                    logger.info("Z+ offset 테스트 명령 수신.")
                elif isinstance(cmd, BenchmarkCommand):
                    logger.info("Benchmark 명령 수신.")
                elif isinstance(cmd, RecordCommand):
                    logger.info(f"슬롯 기록 명령 수신: {cmd.slot}")
                elif isinstance(cmd, JogToSlotCommand):
                    logger.info(f"단순 jog 명령 수신: {cmd.slot}")
                return cmd
            # cmd is None — 파싱 실패. 무시하고 다음 메시지 대기.
        return None
