#!/usr/bin/env python3
"""8 슬롯 (pick 4 + place 4) Pick&Place 노드 — ur_rtde 기반.

ur5_waypoint_controller와 동일한 흐름:
  HOME → PICK_READY → [입력 대기]
    │  명령: <src><tgt> (두 자리), m<slot>, b(benchmark), z, q
    ▼
  PICK_READY → pick_i_above   (joint motion, ur_rtde moveJ)
    → pick_i               (cartesian descent, ur_rtde moveL)
    → gripper close (gripper_enable=True 시)
    → pick_i_above         (cartesian ascent)
    → place_j_above        (joint motion)
    → place_j              (cartesian descent)
    → gripper open
    → place_j_above        (cartesian ascent)
    → PICK_READY           (joint motion)

차이점:
  - MoveIt 의존 제거 (cartesian_motion.py 없음)
  - RTDEControlInterface가 IK/FK/cartesian/joint 모두 처리
  - 자체 control script가 cubic 보간 + 가속/감속 처리 → 떨림 방지 트릭 불필요
  - gripper_enable=False면 그리퍼 호출 skip (벤치마크 시 모션만 비교)
  - 'b' 키로 1→5,2→6,3→7,4→8 자동 시퀀스 + 사이클 시간 측정

의존:
  - ur_rtde 1.6.3 (rtde_control, rtde_receive, dashboard_client) — pip
  - onrobot_driver (그리퍼 — gripper_enable=True 시)
  ※ ur_robot_driver / ur_moveit_config 불필요!
"""

import math
import time
from time import monotonic

import rclpy
from rclpy.node import Node

from onrobot_msgs.msg import FGCommand

from ament_index_python.packages import get_package_share_directory

from .command_source import (
    KeyboardCommandSource, RosTopicCommandSource,
    SlotCommand, TestZOffsetCommand, MoveToSlotCommand,
    BenchmarkCommand, RecordCommand, JogToSlotCommand,
)
from .slot_loader import (
    JOINT_NAMES, load_slots, save_slots, Slot, SlotConfig,
)
from .rtde_motion import (
    RtdeMotionClient, pose_with_z_offset, pose_distance,
)


def _deg(*degrees):
    return [math.radians(d) for d in degrees]


HOME       = _deg(0.00, -90.00,   0.00, -90.00,   0.00, 0.00)
PICK_READY = _deg(0.00, -90.00,  90.00, -90.00, -90.00, 0.00)


# ── 모션 파라미터 (rad/s, m/s, m/s², rad/s²) ─────────────────────────
INITIAL_JOINT_SPEED = math.radians(25.0)   # HOME / PICK_READY 도달용 (느림)
MAX_JOINT_SPEED     = math.radians(45.0)   # 일반 큰 이동
JOINT_ACCEL         = math.radians(80.0)
JOG_JOINT_SPEED     = math.radians(10.0)   # j<slot> 기본 (launch 인자로 override 가능)
JOG_JOINT_ACCEL     = math.radians(20.0)


class SlotRunner(Node):
    def __init__(self):
        super().__init__("slot_runner")

        # ---- 파라미터 ----
        self.declare_parameter("robot_ip", "192.168.1.11")
        self.declare_parameter("slots_yaml", str(_default_slots_path()))

        # 그리퍼
        self.declare_parameter("gripper_enable",         True)
        self.declare_parameter("gripper_open_diameter",  38.5)
        self.declare_parameter("gripper_close_diameter", 28.2)
        self.declare_parameter("gripper_force",          20.0)
        self.declare_parameter("gripper_wait",            2.0)

        # 명령 소스
        self.declare_parameter("command_source", "keyboard")
        self.declare_parameter("command_topic",  "/ur5_command")

        # 모션 속도 (ur5_waypoint_controller와 동일 default — 비교 공정성)
        self.declare_parameter("transit_velocity_m_s",  0.20)   # 큰 이동 cartesian
        self.declare_parameter("approach_velocity_m_s", 0.05)   # descent/ascent
        self.declare_parameter("tcp_accel_m_s2",        0.5)
        self.declare_parameter("joint_speed_rad_s",     MAX_JOINT_SPEED)
        self.declare_parameter("joint_accel_rad_s2",    JOINT_ACCEL)
        self.declare_parameter("jog_joint_speed_rad_s", JOG_JOINT_SPEED)
        self.declare_parameter("jog_joint_accel_rad_s2", JOG_JOINT_ACCEL)

        self._robot_ip       = self.get_parameter("robot_ip").get_parameter_value().string_value
        self._slots_yaml     = self.get_parameter("slots_yaml").get_parameter_value().string_value
        self._gripper_enable = self.get_parameter("gripper_enable").get_parameter_value().bool_value
        self._gripper_open_d  = self.get_parameter("gripper_open_diameter").get_parameter_value().double_value
        self._gripper_close_d = self.get_parameter("gripper_close_diameter").get_parameter_value().double_value
        self._gripper_force   = self.get_parameter("gripper_force").get_parameter_value().double_value
        self._gripper_wait    = self.get_parameter("gripper_wait").get_parameter_value().double_value
        self._transit_v       = self.get_parameter("transit_velocity_m_s").get_parameter_value().double_value
        self._approach_v      = self.get_parameter("approach_velocity_m_s").get_parameter_value().double_value
        self._tcp_accel       = self.get_parameter("tcp_accel_m_s2").get_parameter_value().double_value
        self._joint_speed     = self.get_parameter("joint_speed_rad_s").get_parameter_value().double_value
        self._joint_accel     = self.get_parameter("joint_accel_rad_s2").get_parameter_value().double_value
        self._jog_speed       = self.get_parameter("jog_joint_speed_rad_s").get_parameter_value().double_value
        self._jog_accel       = self.get_parameter("jog_joint_accel_rad_s2").get_parameter_value().double_value

        # ---- 슬롯 로드 ----
        self.get_logger().info(f"Loading slots: {self._slots_yaml}")
        self._slots: SlotConfig = load_slots(self._slots_yaml)
        self.get_logger().info(
            f"  pick={list(self._slots.pick_slots.keys())}, "
            f"place={list(self._slots.place_slots.keys())}, "
            f"approach_offset={self._slots.approach_offset_m*1000:.0f}mm"
        )

        # ---- ur_rtde 연결 ----
        self._rtde = RtdeMotionClient(self._robot_ip, logger=self.get_logger())
        self._rtde.connect()

        # ---- 그리퍼 ----
        if self._gripper_enable:
            self._gripper_pub = self.create_publisher(FGCommand, "/fg_command", 10)
            self.get_logger().info("Gripper publisher ready (/fg_command).")
        else:
            self._gripper_pub = None
            self.get_logger().warn("⚠ gripper_enable=False — 그리퍼 호출 skip (벤치마크용).")

        self._last_position: list[float] | None = None

    # ── lifecycle ────────────────────────────────────────────────────
    def shutdown(self):
        self._rtde.disconnect()

    # ── motion primitives ──────────────────────────────────────────────
    def move_single(self, target: list[float], label: str = "",
                    max_velocity: float = None) -> bool:
        """단일 joint config로 이동 (ur_rtde moveJ).

        max_velocity 인자 의미는 ur5_waypoint_controller와 동일 (rad/s).
        ur_rtde가 자체 control script에서 가속/감속 cubic 보간 처리.
        """
        speed = max_velocity if max_velocity is not None else self._joint_speed
        self.get_logger().info(f"[{label}] moveJ (v={math.degrees(speed):.0f}°/s)")
        if not self._rtde.ensure_program_running():
            self.get_logger().error(f"[{label}] control program 복구 실패")
            return False
        if not self._rtde.move_joint(target, speed, self._joint_accel):
            self.get_logger().error(f"[{label}] moveJ 실패")
            return False
        self._last_position = list(target)
        return True

    def move_cartesian(self, target_pose: list[float], label: str = "",
                       velocity: float = None) -> bool:
        """현재 위치 → target_pose cartesian 직선 (ur_rtde moveL).

        velocity (m/s): None이면 transit_velocity_m_s 사용.
        ur_rtde의 moveL은 자체 control script에서 직선 보간 + 가속/감속 처리.
        """
        v = self._transit_v if velocity is None else velocity
        if self._last_position is not None:
            start_pose = self._rtde.get_fk(self._last_position)
            distance_m = pose_distance(start_pose, target_pose) if start_pose else 0.0
            self.get_logger().info(
                f"[{label}] moveL (dist={distance_m*1000:.0f}mm, v={v:.2f}m/s)"
            )
        else:
            self.get_logger().info(f"[{label}] moveL (v={v:.2f}m/s)")

        if not self._rtde.ensure_program_running():
            self.get_logger().error(f"[{label}] control program 복구 실패")
            return False
        if not self._rtde.move_pose_linear(target_pose, v, self._tcp_accel):
            self.get_logger().error(f"[{label}] moveL 실패")
            return False
        # last_position을 actualQ로 갱신 (cartesian 후 정확한 joint 상태)
        self._last_position = self._rtde.current_joint()
        return True

    def move_pose_via_joint(self, target_pose: list[float], seed_joint: list[float],
                            label: str, max_velocity: float = None) -> bool:
        """target_pose의 IK를 seed_joint(qnear) 근처에서 풀어 joint motion.

        moveJ_IK는 분기 제어 못 해서 도구 거꾸로 자세에서 잘못된 분기 선택 위험.
        get_ik(qnear)로 명시적 분기 강제 → seed_joint와 가까운 해 받아 moveJ.
        """
        if not self._rtde.ensure_program_running():
            self.get_logger().error(f"[{label}] control program 복구 실패")
            return False
        target_joint = self._rtde.get_ik(target_pose, seed_joint=seed_joint)
        if target_joint is None:
            self.get_logger().error(f"[{label}] IK 실패 — abort")
            return False
        return self.move_single(target_joint, label, max_velocity=max_velocity)

    # ── 그리퍼 ────────────────────────────────────────────────────────
    def _gripper_send(self, diameter: float, label: str):
        if not self._gripper_enable:
            self.get_logger().debug(f"[gripper {label}] disabled — skip")
            return
        msg = FGCommand()
        msg.command = 1
        msg.target_diameter = diameter
        msg.target_force = self._gripper_force
        msg.grip_type = 0
        self._gripper_pub.publish(msg)
        self.get_logger().info(f"Gripper {label} → {diameter}mm (wait {self._gripper_wait}s)")
        time.sleep(self._gripper_wait)

    def gripper_open(self):
        self._gripper_send(self._gripper_open_d, "open")

    def gripper_close(self):
        self._gripper_send(self._gripper_close_d, "close")

    # ── Z+ offset 테스트 ─────────────────────────────────────────────
    def test_z_offset(self) -> bool:
        """현재 TCP에서 base frame z+ offset 만큼 이동 후 복귀.

        actualTCPPose를 RTDE register에서 직접 읽어 사용 — FK 호출 불필요.
        펜던트의 active TCP 설정이 자동 반영됨.
        """
        if not self._rtde.ensure_program_running():
            self.get_logger().error("[z_test] control program 복구 실패")
            return False
        current_pose = self._rtde.current_pose()   # actualTCPPose 직접 읽기
        offset = self._slots.approach_offset_m
        above_pose = pose_with_z_offset(current_pose, offset)
        self.get_logger().info(
            f"[z_test] z+{offset*1000:.0f}mm 이동 시작 "
            f"(현재 z={current_pose[2]*1000:.1f}mm → 목표 z={above_pose[2]*1000:.1f}mm)"
        )
        if not self.move_cartesian(above_pose, "z_test +z", velocity=self._approach_v):
            return False
        self.get_logger().info("[z_test] 1초 정지 후 복귀")
        time.sleep(1.0)
        if not self.move_cartesian(current_pose, "z_test return", velocity=self._approach_v):
            return False
        self.get_logger().info("[z_test] 완료 — base frame z+가 실제로 위쪽")
        return True

    # ── 슬롯 안전 헬퍼 ───────────────────────────────────────────────
    def _is_at_slot(self, joint_config, tol_rad: float = math.radians(2.0)) -> bool:
        if joint_config is None:
            return False
        for slot in self._slots.all_slots().values():
            if all(abs(a - b) < tol_rad for a, b in zip(joint_config, slot.joint)):
                return True
        return False

    def _ascent_if_at_slot(self) -> bool:
        """슬롯 자세에서 출발할 때 위로 30mm 들어올리기.

        get_ik(above_pose, qnear=현재 joint)로 분기 강제 후 moveJ.
        moveJ_IK는 분기 제어 못 해서 잘못된 자세로 갈 위험.
        """
        if not self._is_at_slot(self._last_position):
            return True
        current_pose = self._rtde.current_pose()
        above_pose = pose_with_z_offset(current_pose, self._slots.approach_offset_m)
        self.get_logger().info("[ascent] 슬롯 자세 — IK + moveJ로 above ascent")
        above_joint = self._rtde.get_ik(above_pose, seed_joint=self._last_position)
        if above_joint is None:
            self.get_logger().error("[ascent] IK 실패 — abort")
            return False
        return self.move_single(above_joint, "ascent", max_velocity=self._jog_speed)

    # ── 슬롯으로 안전 이동 (m 명령) ─────────────────────────────────
    def move_to_slot(self, slot: Slot) -> bool:
        if not self._rtde.ensure_program_running():
            self.get_logger().error(f"[move→{slot.name}] control program 복구 실패")
            return False
        z_off = self._slots.approach_offset_m
        if not self._ascent_if_at_slot():
            return False
        target_pose = self._rtde.get_fk(slot.joint)
        if target_pose is None:
            self.get_logger().error(f"[move→{slot.name}] FK 실패")
            return False
        above_pose = pose_with_z_offset(target_pose, z_off)
        if not self.move_pose_via_joint(above_pose, seed_joint=slot.joint,
                                        label=f"→{slot.name}_above"):
            return False
        return self.move_cartesian(target_pose, f"↓{slot.name}",
                                   velocity=self._approach_v)

    # ── 픽플레이스 (단일 사이클) ──────────────────────────────────────
    def run_pick_place(self, source: Slot, target: Slot) -> bool:
        if not self._rtde.ensure_program_running():
            self.get_logger().error(
                f"[{source.name}→{target.name}] control program 복구 실패"
            )
            return False
        z_off = self._slots.approach_offset_m
        self.get_logger().info(f"[{source.name}→{target.name}] FK 계산 중...")
        src_pose = self._rtde.get_fk(source.joint)
        tgt_pose = self._rtde.get_fk(target.joint)
        if src_pose is None:
            self.get_logger().error(f"[{source.name}→{target.name}] src FK 실패")
            return False
        if tgt_pose is None:
            self.get_logger().error(f"[{source.name}→{target.name}] tgt FK 실패")
            return False
        src_above = pose_with_z_offset(src_pose, z_off)
        tgt_above = pose_with_z_offset(tgt_pose, z_off)

        if not self._ascent_if_at_slot():
            return False
        if not self.move_pose_via_joint(src_above, seed_joint=source.joint,
                                        label=f"→{source.name}_above"):
            return False
        if not self.move_cartesian(src_pose, f"↓{source.name}", velocity=self._approach_v):
            return False
        self.gripper_close()
        if not self.move_cartesian(src_above, f"↑{source.name}_above", velocity=self._approach_v):
            return False
        if not self.move_pose_via_joint(tgt_above, seed_joint=target.joint,
                                        label=f"→{target.name}_above"):
            return False
        if not self.move_cartesian(tgt_pose, f"↓{target.name}", velocity=self._approach_v):
            return False
        self.gripper_open()
        if not self.move_cartesian(tgt_above, f"↑{target.name}_above", velocity=self._approach_v):
            return False
        return self.move_single(PICK_READY, "Pick Ready", max_velocity=INITIAL_JOINT_SPEED)

    # ── 단순 moveJ (j<slot>): 안전 규칙 없이 슬롯 joint로 직접 이동 ──
    def jog_to_slot(self, slot: Slot) -> bool:
        """슬롯의 joint 자세로 단순 moveJ. above 거치지 않음, IK 우회.

        목적: 슬롯 좌표 검증·진단. 안전상 매우 느린 속도(15°/s).
        ⚠ 다른 슬롯의 블록과 충돌 가능 — 경로상 장애물 없을 때만 사용.
        """
        if not self._rtde.ensure_program_running():
            self.get_logger().error(f"[jog→{slot.name}] control program 복구 실패")
            return False
        self.get_logger().info(
            f"[jog→{slot.name}] 단순 moveJ (v={math.degrees(self._jog_speed):.1f}°/s, "
            f"⚠ above 경유 안 함 — 경로 안전 직접 확인)"
        )
        if not self._rtde.move_joint(
            slot.joint, self._jog_speed, self._jog_accel, blocking=True
        ):
            self.get_logger().error(f"[jog→{slot.name}] moveJ 실패")
            return False
        self._last_position = list(slot.joint)
        return True

    # ── 좌표 기록 (도구 교체 후 재측정) ───────────────────────────────
    def record_slot(self, slot_name: str) -> bool:
        """현재 joint(actualQ)를 해당 슬롯에 저장 + yaml 갱신.

        펜던트 free drive로 슬롯 위치에 그리퍼 옮긴 뒤 호출.
        control script가 죽어있어도 RTDEReceiveInterface는 별도 채널이므로
        actualQ 읽기는 항상 가능.
        """
        try:
            self._slots.get(slot_name)   # 존재 확인
        except KeyError as exc:
            self.get_logger().error(f"[record] {exc}")
            return False
        current_joint = self._rtde.current_joint()
        try:
            self._slots.update_slot(slot_name, current_joint)
        except (KeyError, ValueError) as exc:
            self.get_logger().error(f"[record] update 실패: {exc}")
            return False
        try:
            save_slots(self._slots_yaml, self._slots)
        except Exception as exc:   # noqa: BLE001
            self.get_logger().error(f"[record] yaml 저장 실패: {exc}")
            return False
        deg_str = ", ".join(f"{math.degrees(v):+7.2f}" for v in current_joint)
        self.get_logger().info(
            f"[record] {slot_name} ← [{deg_str}] (deg)\n"
            f"  saved to {self._slots_yaml}"
        )
        # 메모리도 갱신됐으니 다음 m/픽플레이스 명령은 즉시 새 좌표 사용
        # current 위치에서 _last_position이 슬롯과 같아질 수 있으므로 명시적 갱신
        self._last_position = list(current_joint)
        # record 시 펜던트 free drive를 썼다면 control script가 죽어있을 수 있음.
        # 다음 motion 명령에서 자동 복구되긴 하지만 get_fk 같은 건 진입점에서
        # 호출하므로 여기서 미리 살려둔다.
        self._rtde.ensure_program_running()
        return True

    # ── 벤치마크: 1→5, 2→6, 3→7, 4→8 자동 시퀀스 ────────────────────
    def run_benchmark(self) -> bool:
        sequence = [
            ("pick_1", "place_1"),
            ("pick_2", "place_2"),
            ("pick_3", "place_3"),
            ("pick_4", "place_4"),
        ]
        self.get_logger().info(
            "================================================\n"
            f"  BENCHMARK START  (gripper_enable={self._gripper_enable})\n"
            f"  transit_v={self._transit_v} m/s, approach_v={self._approach_v} m/s,\n"
            f"  joint_speed={math.degrees(self._joint_speed):.0f}°/s, "
            f"joint_accel={math.degrees(self._joint_accel):.0f}°/s²\n"
            "================================================"
        )
        cycle_times: list[float] = []
        total_start = monotonic()
        for i, (src_name, tgt_name) in enumerate(sequence, 1):
            try:
                src = self._slots.get(src_name)
                tgt = self._slots.get(tgt_name)
            except KeyError as exc:
                self.get_logger().error(f"[bench] 슬롯 미정의: {exc}")
                return False
            t0 = monotonic()
            if not self.run_pick_place(src, tgt):
                self.get_logger().error(f"[bench] cycle {i} 실패 — 중단")
                return False
            elapsed = monotonic() - t0
            cycle_times.append(elapsed)
            self.get_logger().info(
                f"[bench] cycle {i}: {src_name} → {tgt_name} = {elapsed:.3f}s"
            )
            # 각 사이클 사이 그리퍼 open (다음 픽 준비)
            if self._gripper_enable:
                self.gripper_open()
        total = monotonic() - total_start
        mean = sum(cycle_times) / len(cycle_times) if cycle_times else 0.0
        self.get_logger().info(
            "================================================\n"
            f"  BENCHMARK DONE  total={total:.3f}s  mean cycle={mean:.3f}s\n"
            f"  cycles: " + ", ".join(f"{t:.3f}s" for t in cycle_times) + "\n"
            "================================================"
        )
        return True


def _default_slots_path():
    from pathlib import Path
    share = Path(get_package_share_directory("ur5_rtde_control"))
    return share / "config" / "slots.yaml"


def main():
    rclpy.init()
    node = SlotRunner()

    src_kind = node.get_parameter("command_source").get_parameter_value().string_value
    if src_kind == "topic":
        topic = node.get_parameter("command_topic").get_parameter_value().string_value
        cmd = RosTopicCommandSource(node, topic=topic)
        node.get_logger().info(f"Command source: ROS topic {topic}")
    elif src_kind == "keyboard":
        cmd = KeyboardCommandSource()
        node.get_logger().info("Command source: keyboard (raw mode)")
    else:
        node.get_logger().error(
            f"Unknown command_source: {src_kind!r}. 'keyboard' 또는 'topic' 사용."
        )
        node.shutdown()
        rclpy.shutdown()
        return

    try:
        node.get_logger().info("=== Home ===")
        if not node.move_single(HOME, "Home", max_velocity=INITIAL_JOINT_SPEED):
            return

        node.get_logger().info("=== Pick Ready ===")
        if not node.move_single(PICK_READY, "Pick Ready", max_velocity=INITIAL_JOINT_SPEED):
            return

        node.gripper_open()

        while rclpy.ok():
            cmd_received = cmd.wait_for_command(node.get_logger())
            if cmd_received is None:
                break

            if isinstance(cmd_received, TestZOffsetCommand):
                node.get_logger().info("=== Z+ offset 테스트 ===")
                if not node.test_z_offset():
                    node.get_logger().error("Z 테스트 중단")
                    return
                continue

            if isinstance(cmd_received, MoveToSlotCommand):
                try:
                    slot = node._slots.get(cmd_received.slot)
                except KeyError as e:
                    node.get_logger().error(f"슬롯 미정의: {e}")
                    continue
                node.get_logger().info(f"=== Move to {cmd_received.slot} ===")
                if not node.move_to_slot(slot):
                    node.get_logger().error("이동 실패")
                    return
                continue

            if isinstance(cmd_received, RecordCommand):
                node.get_logger().info(f"=== Record {cmd_received.slot} ===")
                if not node.record_slot(cmd_received.slot):
                    node.get_logger().error("기록 실패")
                    # 기록 실패는 치명적이지 않으니 계속
                continue

            if isinstance(cmd_received, JogToSlotCommand):
                try:
                    slot = node._slots.get(cmd_received.slot)
                except KeyError as e:
                    node.get_logger().error(f"슬롯 미정의: {e}")
                    continue
                node.get_logger().info(f"=== Jog to {cmd_received.slot} (단순 moveJ) ===")
                if not node.jog_to_slot(slot):
                    node.get_logger().error("jog 실패")
                    return
                continue

            if isinstance(cmd_received, BenchmarkCommand):
                node.get_logger().info("=== Benchmark ===")
                if not node.run_benchmark():
                    node.get_logger().error("벤치마크 중단")
                    return
                # 끝나면 PICK_READY 위치, 다음 픽 위해 그리퍼 open
                node.gripper_open()
                continue

            if isinstance(cmd_received, SlotCommand):
                try:
                    src = node._slots.get(cmd_received.source)
                    tgt = node._slots.get(cmd_received.target)
                except KeyError as e:
                    node.get_logger().error(f"슬롯 미정의: {e}")
                    continue

                node.get_logger().info(f"=== {cmd_received.source} → {cmd_received.target} ===")
                if not node.run_pick_place(src, tgt):
                    node.get_logger().error("Sequence aborted")
                    return
                node.gripper_open()
                continue

            node.get_logger().warn(f"알 수 없는 명령: {cmd_received!r}")

    except KeyboardInterrupt:
        node.get_logger().info("Interrupted by user")
    finally:
        node.shutdown()
        node.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()
