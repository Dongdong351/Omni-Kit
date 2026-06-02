"""ur5_test rtde_runner — ur_rtde 라이브러리(RTDE + Reverse socket) 직접 호출.

ur_control.launch.py를 띄우지 않은 상태에서 실행. 펜던트는 빈 상태(stop program).
ur_rtde가 RTDEControlInterface 생성 시 자체 control 프로그램을 펜던트에 1번 push함.

명령은 2단계: 명령 키(j/l/p/c/J/L/S/V) 입력 후 타겟 키(a/b/h) 입력.
측정(m), capture(C), HOME(h) 등은 단독 키.
"""

from pathlib import Path
from time import monotonic, sleep
from typing import Optional

import rclpy
from rclpy.node import Node

from rtde_control import RTDEControlInterface
from rtde_receive import RTDEReceiveInterface
from dashboard_client import DashboardClient

from . import points as points_mod
from . import prompt
from . import safety
from .latency_meter import (
    LatencyStats,
    measure_command_to_motion,
    measure_stop_reaction,
)


COMMAND_KEYS = {
    "j": "moveJ",
    "l": "moveL",
    "p": "moveP",
    "c": "moveC",
    "i": "servoJ",   # capital J → 'i' 로 매핑 (line input은 대소문자 구분이 어색)
    "k": "servoL",
    "u": "speedJ",
    "v": "speedL",
}
TARGET_KEYS = {"a": "point_a", "b": "point_b", "h": "home", "c": "point_c"}


class RtdeRunner(Node):
    def __init__(self) -> None:
        super().__init__("rtde_runner")
        self.declare_parameter("robot_ip", "192.168.1.102")
        self.declare_parameter(
            "test_points_yaml",
            str(Path(__file__).resolve().parents[2] / "config" / "test_points.yaml"),
        )
        self.declare_parameter("joint_speed", 0.3)
        self.declare_parameter("joint_accel", 0.5)
        self.declare_parameter("tcp_speed", 0.05)
        self.declare_parameter("tcp_accel", 0.3)
        self.declare_parameter("auto_stop_sec", safety.DEFAULT_AUTO_STOP_SEC)

        self._robot_ip = self.get_parameter("robot_ip").get_parameter_value().string_value
        self._yaml_path = Path(
            self.get_parameter("test_points_yaml").get_parameter_value().string_value
        )
        self._j_speed = safety.clamp_joint_speed(
            self.get_parameter("joint_speed").get_parameter_value().double_value
        )
        self._j_accel = safety.clamp_joint_accel(
            self.get_parameter("joint_accel").get_parameter_value().double_value
        )
        self._t_speed = safety.clamp_tcp_speed(
            self.get_parameter("tcp_speed").get_parameter_value().double_value
        )
        self._t_accel = safety.clamp_tcp_accel(
            self.get_parameter("tcp_accel").get_parameter_value().double_value
        )
        self._auto_stop_sec = self.get_parameter("auto_stop_sec").get_parameter_value().double_value

        self.get_logger().info(f"connecting to {self._robot_ip} via ur_rtde...")
        self._rtde_c = RTDEControlInterface(self._robot_ip)
        self._rtde_r = RTDEReceiveInterface(self._robot_ip)
        self._dashboard = DashboardClient(self._robot_ip)
        try:
            self._dashboard.connect()
        except Exception as exc:   # noqa: BLE001
            self.get_logger().warn(f"dashboard connect failed (non-fatal): {exc}")

        self._points = points_mod.load(self._yaml_path)
        self.get_logger().info(f"loaded test_points: {self._yaml_path}")

    # ---- lifecycle ----

    def shutdown(self) -> None:
        try:
            if self._rtde_c is not None and self._rtde_c.isConnected():
                self._rtde_c.disconnect()
        except Exception:
            pass
        try:
            if self._rtde_r is not None and self._rtde_r.isConnected():
                self._rtde_r.disconnect()
        except Exception:
            pass
        try:
            self._dashboard.disconnect()
        except Exception:
            pass

    # ---- helpers ----

    def _read_qd(self) -> list[float]:
        return list(self._rtde_r.getActualQd())

    def _ensure_program_running(self) -> bool:
        """control program이 죽어있으면 RTDEControlInterface 재생성으로 복구.

        펜던트 Move 탭의 manual jog 등이 reverse socket을 끊으면 ur_rtde가
        push한 control script가 종료됨. isConnected()는 True로 보이지만
        isProgramRunning()은 False — 이때 명령은 무시됨.
        """
        try:
            if self._rtde_c.isProgramRunning():
                return True
        except Exception as exc:   # noqa: BLE001
            prompt.say(f"  ⚠ isProgramRunning check 실패: {exc}")

        prompt.say("  ⚠ control program 멈춤 감지 — 자동 재시작 시도...")
        try:
            self._rtde_c.disconnect()
        except Exception:
            pass
        try:
            self._rtde_c = RTDEControlInterface(self._robot_ip)
        except Exception as exc:   # noqa: BLE001
            prompt.say(f"  ✗ RTDEControlInterface 재생성 실패: {exc}")
            return False
        try:
            if self._rtde_c.isProgramRunning():
                prompt.say("  ✓ 재시작 성공")
                return True
            prompt.say("  ✗ 재시작 후에도 program이 멈춤 — 펜던트 확인 필요")
            return False
        except Exception as exc:   # noqa: BLE001
            prompt.say(f"  ⚠ 재시작 후 check 실패: {exc}")
            return False

    def _wait_until_at_rest(self, timeout_s: float = 5.0) -> None:
        deadline = monotonic() + timeout_s
        while monotonic() < deadline:
            if max(abs(v) for v in self._read_qd()) <= safety.MOTION_STOP_QD_THRESHOLD:
                return
            sleep(0.01)

    _ROBOT_MODE_NAMES = {
        -1: "NO_CONTROLLER", 0: "DISCONNECTED", 1: "CONFIRM_SAFETY",
        2: "BOOTING", 3: "POWER_OFF", 4: "POWER_ON", 5: "IDLE",
        6: "BACKDRIVE", 7: "RUNNING", 8: "UPDATING_FIRMWARE",
    }
    _SAFETY_MODE_NAMES = {
        1: "NORMAL", 2: "REDUCED", 3: "PROTECTIVE_STOP", 4: "RECOVERY",
        5: "SAFEGUARD_STOP", 6: "SYSTEM_EMERGENCY_STOP",
        7: "ROBOT_EMERGENCY_STOP", 8: "VIOLATION", 9: "FAULT",
    }

    def _print_status(self) -> None:
        q = list(self._rtde_r.getActualQ())
        tcp = list(self._rtde_r.getActualTCPPose())
        prompt.say("Current state:")
        prompt.say(prompt.format_joint(q))
        prompt.say(prompt.format_tcp(tcp))

        # RTDE 진단 — 명령이 안 먹히면 여기서 원인이 보임
        prompt.say("RTDE diagnostics:")
        try:
            ctrl_connected = self._rtde_c.isConnected()
            prompt.say(f"  control connected: {ctrl_connected}")
        except Exception as exc:
            prompt.say(f"  control connected: ERROR ({exc})")

        try:
            prog_running = self._rtde_c.isProgramRunning()
            prompt.say(f"  control program running on pendant: {prog_running}")
            if not prog_running:
                prompt.say(
                    "    ⚠ 펜던트의 ur_rtde control program이 멈춰있음. "
                    "이 상태에선 movej/movel이 무시됨."
                )
        except Exception as exc:
            prompt.say(f"  control program running: ERROR ({exc})")

        try:
            mode = int(self._rtde_r.getRobotMode())
            mode_name = self._ROBOT_MODE_NAMES.get(mode, f"UNKNOWN({mode})")
            prompt.say(f"  robot mode: {mode} ({mode_name})")
            if mode != 7:
                prompt.say("    ⚠ RUNNING(7)이 아니면 명령 실행 안 됨.")
        except Exception as exc:
            prompt.say(f"  robot mode: ERROR ({exc})")

        try:
            sm = int(self._rtde_r.getSafetyMode())
            sm_name = self._SAFETY_MODE_NAMES.get(sm, f"UNKNOWN({sm})")
            prompt.say(f"  safety mode: {sm} ({sm_name})")
        except Exception as exc:
            prompt.say(f"  safety mode: ERROR ({exc})")

        try:
            prompt.say(f"  protective_stopped: {self._rtde_r.isProtectiveStopped()}")
            prompt.say(f"  emergency_stopped:  {self._rtde_r.isEmergencyStopped()}")
        except Exception as exc:
            prompt.say(f"  stop flags: ERROR ({exc})")

        prompt.say("Defined points:")
        for label in points_mod.TestPoints.LABELS:
            wp = self._points.get(label)
            mark = "✓" if wp.is_defined() else "·"
            prompt.say(f"  {mark} {label}")

    # ---- capture ----

    def _capture_current_to(self, label: str) -> None:
        if label not in points_mod.TestPoints.LABELS:
            prompt.say(f"  unknown label: {label}")
            return
        q = list(self._rtde_r.getActualQ())
        tcp = list(self._rtde_r.getActualTCPPose())
        self._points.set(label, q, tcp)
        points_mod.save(self._yaml_path, self._points)
        prompt.say(f"  captured current state to '{label}' and saved to {self._yaml_path}")

    # ---- motion primitives ----

    def _moveJ_to(self, target_joint: list[float], blocking: bool = True) -> bool:
        ok = self._rtde_c.moveJ(target_joint, self._j_speed, self._j_accel, not blocking)
        if ok is False:
            prompt.say("  ⚠ moveJ returned False — 명령 거부됨. ?로 진단 확인 권장.")
        return ok is not False

    def _moveL_to(self, target_tcp: list[float], blocking: bool = True) -> bool:
        ok = self._rtde_c.moveL(target_tcp, self._t_speed, self._t_accel, not blocking)
        if ok is False:
            prompt.say("  ⚠ moveL returned False — 명령 거부됨. ?로 진단 확인 권장.")
        return ok is not False

    def _moveP_to(self, target_tcp: list[float], blend: float = 0.0) -> bool:
        # ur_rtde 1.6.3 Python wrapper에 moveP 없음 → URScript movep를 sendCustomScript로.
        # CB3 URScript movep(pose, a, v, r): 't' 키워드 미지원이라 a/v/r만 사용.
        line = (
            f"movep(p{list(target_tcp)}, "
            f"a={self._t_accel}, v={self._t_speed}, r={blend})"
        )
        ok = self._rtde_c.sendCustomScriptFunction("ur5_test_movep", line)
        if ok is False:
            prompt.say("  ⚠ movep sendCustomScript returned False")
        return ok is not False

    def _moveC_to(self, via_tcp: list[float], target_tcp: list[float]) -> bool:
        # ur_rtde에는 moveC Python API가 없어 sendCustomScript로 fallback
        line = (
            f"movec(p{list(via_tcp)}, p{list(target_tcp)}, "
            f"a={self._t_accel}, v={self._t_speed}, r=0)"
        )
        ok = self._rtde_c.sendCustomScriptFunction("ur5_test_movec", line)
        if ok is False:
            prompt.say("  ⚠ movec sendCustomScript returned False")
        return ok is not False

    # ---- command handlers ----

    def _handle_move_command(self, cmd_key: str, target_key: str) -> None:
        if target_key not in TARGET_KEYS:
            prompt.say(f"  invalid target: {target_key}")
            return
        wp_label = TARGET_KEYS[target_key]
        try:
            wp = points_mod.require_defined(self._points, wp_label)
        except ValueError as exc:
            prompt.say(f"  {exc}")
            return

        cmd_name = COMMAND_KEYS[cmd_key]
        prompt.say(f"\n{cmd_name} → {wp_label}")
        prompt.say(prompt.format_joint(wp.joint))
        prompt.say(prompt.format_tcp(wp.tcp))
        if not prompt.confirm("execute?", default=False):
            prompt.say("  cancelled")
            return

        if not self._ensure_program_running():
            return

        t0 = monotonic()
        ok = False
        if cmd_key == "j":
            ok = self._moveJ_to(wp.joint, blocking=True)
        elif cmd_key == "l":
            ok = self._moveL_to(wp.tcp, blocking=True)
        elif cmd_key == "p":
            ok = self._moveP_to(wp.tcp)
        elif cmd_key == "c":
            via = points_mod.require_defined(self._points, "point_c")
            ok = self._moveC_to(via.tcp, wp.tcp)
        elif cmd_key == "i":   # servoJ
            ok = self._servoJ_to(wp.joint)
        elif cmd_key == "k":   # servoL
            ok = self._servoL_to(wp.tcp)
        elif cmd_key == "u":   # speedJ
            ok = self._speedJ_toward(wp.joint)
        elif cmd_key == "v":   # speedL
            ok = self._speedL_toward(wp.tcp)
        else:
            prompt.say(f"  unhandled command: {cmd_key}")
            return
        elapsed = (monotonic() - t0) * 1000.0
        if ok:
            prompt.say(f"  done in {elapsed:.1f} ms")
        else:
            prompt.say(f"  ⚠ command did not complete cleanly (after {elapsed:.1f} ms)")

    def _servoJ_to(self, target: list[float], dt: float = 0.008) -> bool:
        """servoJ: 현재 q→target을 dt 주기로 보간 송출. ur_rtde 직접 API."""
        cur = list(self._rtde_r.getActualQ())
        max_delta = max(abs(t - c) for t, c in zip(target, cur))
        if max_delta < 1e-4:
            prompt.say("  already at target — skip")
            return True
        steps = max(1, int(max_delta / (self._j_speed * dt)))
        for i in range(1, steps + 1):
            alpha = i / steps
            q = [c + (t - c) * alpha for c, t in zip(cur, target)]
            try:
                self._rtde_c.servoJ(q, 0.0, 0.0, dt, 0.1, 300)
            except Exception as exc:   # noqa: BLE001
                prompt.say(f"  servoJ failed at step {i}: {exc}")
                self._rtde_c.servoStop()
                return False
            sleep(dt)
        self._rtde_c.servoStop()
        return True

    def _servoL_to(self, target_tcp: list[float], dt: float = 0.008) -> bool:
        """servoL: 현재 TCP→target을 dt 주기로 보간 송출. ur_rtde 직접 API.

        펜던트의 URScript servol은 CB3에서 't' 키워드를 안 받는데,
        ur_rtde의 servoL Python API는 자체 binary 프로토콜이라 우회됨.
        """
        cur = list(self._rtde_r.getActualTCPPose())
        dx, dy, dz = target_tcp[0] - cur[0], target_tcp[1] - cur[1], target_tcp[2] - cur[2]
        distance = (dx * dx + dy * dy + dz * dz) ** 0.5
        if distance < 1e-4:
            prompt.say("  already at target — skip")
            return True
        steps = max(1, int(distance / (self._t_speed * dt)))
        for i in range(1, steps + 1):
            alpha = i / steps
            pose = [c + (t - c) * alpha for c, t in zip(cur, target_tcp)]
            try:
                self._rtde_c.servoL(pose, 0.0, 0.0, dt, 0.1, 300)
            except Exception as exc:   # noqa: BLE001
                prompt.say(f"  servoL failed at step {i}: {exc}")
                self._rtde_c.servoStop()
                return False
            sleep(dt)
        self._rtde_c.servoStop()
        return True

    def _speedJ_toward(self, target: list[float]) -> bool:
        """target까지 chunk로 speedJ 반복 호출. 도달 시 더 안 보냄.

        주의: speedJ 호출 후 별도 stopJ를 부르면 ur_rtde control script와
        race condition → "Another thread is already controlling the robot".
        그래서 마지막 chunk가 자체 timeout으로 자연 정지하도록 두고,
        여기선 stopJ를 호출하지 않음.
        """
        cur = list(self._rtde_r.getActualQ())
        delta = [t - c for t, c in zip(target, cur)]
        max_delta = max(abs(d) for d in delta)
        if max_delta < 1e-4:
            prompt.say("  already at target — skip")
            return True

        direction = [d / max_delta for d in delta]
        qd = [d * self._j_speed for d in direction]
        travel_time = max_delta / self._j_speed
        overall_timeout = min(travel_time + 1.0, 6.0)
        chunk_sec = 0.1   # 100ms 단위로 speedJ 명령 갱신

        prompt.say(f"  speedJ: travel_time={travel_time:.2f}s")
        deadline = monotonic() + overall_timeout
        arrived = False
        while monotonic() < deadline:
            cur_now = list(self._rtde_r.getActualQ())
            remaining = max(abs(t - c) for t, c in zip(target, cur_now))
            if remaining < 0.01:   # ~0.6 deg
                arrived = True
                break
            # chunk_sec * 2 만큼 유효한 명령 — 다음 chunk 도착 전 절반 마진
            self._rtde_c.speedJ(qd, self._j_accel, chunk_sec * 2)
            sleep(chunk_sec)
        # 마지막 명령이 chunk_sec*2 후 자체 정지. stopJ 호출하지 않음 (race 방지).
        if not arrived:
            prompt.say("  speedJ: timeout (target 미도달)")
        return True

    def _speedL_toward(self, target_tcp: list[float]) -> bool:
        """target까지 chunk로 speedL 반복. 회전 무시(학습용). stopL 호출 안 함."""
        cur = list(self._rtde_r.getActualTCPPose())
        dx, dy, dz = target_tcp[0] - cur[0], target_tcp[1] - cur[1], target_tcp[2] - cur[2]
        distance = (dx * dx + dy * dy + dz * dz) ** 0.5
        if distance < 1e-4:
            prompt.say("  already at target — skip")
            return True

        v_xyz = [dx / distance * self._t_speed,
                 dy / distance * self._t_speed,
                 dz / distance * self._t_speed]
        v = v_xyz + [0.0, 0.0, 0.0]
        travel_time = distance / self._t_speed
        overall_timeout = min(travel_time + 1.0, 12.0)
        chunk_sec = 0.1

        prompt.say(f"  speedL: travel_time={travel_time:.2f}s")
        deadline = monotonic() + overall_timeout
        arrived = False
        while monotonic() < deadline:
            now = list(self._rtde_r.getActualTCPPose())
            ndx, ndy, ndz = target_tcp[0] - now[0], target_tcp[1] - now[1], target_tcp[2] - now[2]
            remaining = (ndx * ndx + ndy * ndy + ndz * ndz) ** 0.5
            if remaining < 0.002:   # 2 mm
                arrived = True
                break
            self._rtde_c.speedL(v, self._t_accel, chunk_sec * 2)
            sleep(chunk_sec)
        if not arrived:
            prompt.say("  speedL: timeout (target 미도달)")
        return True

    # ---- single-key handlers ----

    def _go_home(self) -> None:
        try:
            home = points_mod.require_defined(self._points, "home")
        except ValueError as exc:
            prompt.say(f"  {exc}")
            return
        if not prompt.confirm("moveJ to HOME?", default=False):
            return
        if not self._ensure_program_running():
            return
        if self._moveJ_to(home.joint, blocking=True):
            prompt.say("  arrived HOME")

    def _stop_now(self) -> None:
        try:
            self._rtde_c.stopJ(2.0)
        except Exception as exc:   # noqa: BLE001
            prompt.say(f"  stopJ failed: {exc}")
        try:
            self._rtde_c.servoStop()
        except Exception:
            pass

    def _unlock_protective(self) -> None:
        try:
            for closer in ("closeSafetyPopup", "closePopup"):
                try:
                    getattr(self._dashboard, closer)()
                except Exception:
                    pass
            self._dashboard.unlockProtectiveStop()
            prompt.say("  unlocked protective stop")
            # CB3는 unlock 후 control session 재생성이 안전
            try:
                self._rtde_c.disconnect()
            except Exception:
                pass
            self._rtde_c = RTDEControlInterface(self._robot_ip)
        except Exception as exc:   # noqa: BLE001
            prompt.say(f"  unlock failed: {exc}")

    def _capture_flow(self) -> None:
        label_key = prompt.prompt_key("save current state as [a/b/c/h]", "abch")
        if label_key is None:
            return
        label_map = {"a": "point_a", "b": "point_b", "c": "point_c", "h": "home"}
        self._capture_current_to(label_map[label_key])

    def _measure_flow(self) -> None:
        kind = prompt.prompt_key("measure: [c]md→motion or [s]top reaction?", "cs")
        if kind is None:
            return
        n = prompt.prompt_int("repeats", default=20) or 20
        if not self._ensure_program_running():
            return
        if kind == "c":
            try:
                a = points_mod.require_defined(self._points, "point_a")
                b = points_mod.require_defined(self._points, "point_b")
            except ValueError as exc:
                prompt.say(f"  {exc}")
                return

            toggle = {"target": a}

            def send():
                self._rtde_c.moveJ(toggle["target"].joint, self._j_speed, self._j_accel, True)

            def settle():
                # 측정 후 toggle: A에서 시작했으면 다음은 B로, 그 반대로
                toggle["target"] = b if toggle["target"] is a else a
                # 정지 대기는 latency_meter 안에서 함
                sleep(0.1)

            prompt.say(f"\nmeasuring cmd→motion (moveJ A↔B, n={n})")
            stats = measure_command_to_motion(
                send_fn=send,
                read_qd_fn=self._read_qd,
                settle_fn=settle,
                n=n,
                label="rtde moveJ cmd→motion",
                log_fn=prompt.say,
            )
            prompt.say("\n" + stats.summary())
        else:
            cur_q = list(self._rtde_r.getActualQ())
            qd = [0.0, 0.0, self._j_speed * 0.5, 0.0, 0.0, 0.0]

            def speed_fn():
                self._rtde_c.speedJ(qd, self._j_accel, self._auto_stop_sec)

            def stop_fn():
                self._rtde_c.stopJ(self._j_accel)

            prompt.say(f"\nmeasuring stop reaction (speedJ → stopJ, n={n})")
            stats = measure_stop_reaction(
                speed_fn=speed_fn,
                stop_fn=stop_fn,
                read_qd_fn=self._read_qd,
                n=n,
                label="rtde stopJ reaction",
                log_fn=prompt.say,
            )
            prompt.say("\n" + stats.summary())
            # 끝나면 안전을 위해 home 자세 가까이 이동
            self._rtde_c.moveJ(cur_q, self._j_speed, self._j_accel, True)

    # ---- main loop ----

    MAIN_KEYS = "jlpcikuv" + "hsrxm?q"

    def run(self) -> None:
        self._print_help()
        while rclpy.ok():
            try:
                ch = prompt.prompt_key("\nrtde", self.MAIN_KEYS)
            except KeyboardInterrupt:
                break
            if ch is None:
                continue
            if ch == "q":
                break
            elif ch == "?":
                self._print_status()
                self._print_help()
            elif ch == "h":
                self._go_home()
            elif ch == "s":
                self._stop_now()
            elif ch == "r":
                self._capture_flow()
            elif ch == "x":
                self._unlock_protective()
            elif ch == "m":
                self._measure_flow()
            elif ch in COMMAND_KEYS:
                target_key = prompt.prompt_key(
                    f"{COMMAND_KEYS[ch]} to [a/b/h/c]", "abch"
                )
                if target_key is None:
                    continue
                try:
                    self._handle_move_command(ch, target_key)
                except Exception as exc:   # noqa: BLE001
                    prompt.say(f"  command failed: {exc}")

    def _print_help(self) -> None:
        prompt.say(
            "\nKeys:\n"
            "  j/l/p   moveJ/moveL/moveP (then a/b/h/c)\n"
            "  i/k     servoJ/servoL    (then a/b/h/c)\n"
            "  u/v     speedJ/speedL    (then a/b/h/c)\n"
            "  c       moveC via point_c (then a/b)\n"
            "  r       record (capture) current state to a/b/c/h\n"
            "  m       measure latency (cmd→motion or stop reaction)\n"
            "  h       go HOME\n"
            "  s       stopJ now\n"
            "  x       unlock protective stop\n"
            "  ?       print state + defined points\n"
            "  q       quit"
        )


def main(args=None):
    rclpy.init(args=args)
    runner = RtdeRunner()
    try:
        runner.run()
    except KeyboardInterrupt:
        pass
    finally:
        runner.shutdown()
        runner.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()
