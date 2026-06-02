"""ur5_test urscript_runner — /urscript_interface/script_command 토픽으로 raw URScript 송신.

ur_control.launch.py를 **띄운 상태**에서 실행 (urscript_interface 노드가 거기서 시작).
펜던트는 ext_ctrl.urp 실행 중(External Control 모드).

⚠️  movej/movel을 보내면 protective stop이 발생할 수 있음 — 학습/관찰이 목적.
servoj/speedj 계열만 External Control과 같은 servoj 채널이라 안전.
"""

import threading
from pathlib import Path
from time import monotonic, sleep
from typing import Optional

import rclpy
from rclpy.node import Node
from sensor_msgs.msg import JointState
from std_msgs.msg import String
from std_srvs.srv import Trigger

from . import points as points_mod
from . import prompt
from . import safety
from .latency_meter import (
    LatencyStats,
    measure_command_to_motion,
    measure_stop_reaction,
)


# UR /joint_states는 알파벳 순서. JOINT_NAMES 표준(rtde 순서)로 재정렬 필요.
URDF_JOINT_ORDER = (
    "shoulder_pan_joint",
    "shoulder_lift_joint",
    "elbow_joint",
    "wrist_1_joint",
    "wrist_2_joint",
    "wrist_3_joint",
)

COMMAND_KEYS = {
    "j": "movej",
    "l": "movel",
    "p": "movep",
    "c": "movec",
    "i": "servoj",
    "k": "servol",
    "u": "speedj",
    "v": "speedl",
}
TARGET_KEYS = {"a": "point_a", "b": "point_b", "h": "home", "c": "point_c"}


def _format_floats(vals) -> str:
    return "[" + ", ".join(f"{v:.6f}" for v in vals) + "]"


def _format_pose(pose) -> str:
    return "p[" + ", ".join(f"{v:.6f}" for v in pose) + "]"


class UrscriptRunner(Node):
    def __init__(self) -> None:
        super().__init__("urscript_runner")
        self.declare_parameter("script_topic", "/urscript_interface/script_command")
        self.declare_parameter("joint_states_topic", "/joint_states")
        self.declare_parameter(
            "unlock_service",
            "/dashboard_client/unlock_protective_stop",
        )
        self.declare_parameter(
            "test_points_yaml",
            str(Path(__file__).resolve().parents[2] / "config" / "test_points.yaml"),
        )
        self.declare_parameter("joint_speed", 0.3)
        self.declare_parameter("joint_accel", 0.5)
        self.declare_parameter("tcp_speed", 0.05)
        self.declare_parameter("tcp_accel", 0.3)
        self.declare_parameter("auto_stop_sec", safety.DEFAULT_AUTO_STOP_SEC)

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

        self._pub = self.create_publisher(
            String,
            self.get_parameter("script_topic").get_parameter_value().string_value,
            10,
        )
        self._js_sub = self.create_subscription(
            JointState,
            self.get_parameter("joint_states_topic").get_parameter_value().string_value,
            self._on_joint_states,
            10,
        )
        self._unlock_client = self.create_client(
            Trigger,
            self.get_parameter("unlock_service").get_parameter_value().string_value,
        )

        self._latest_q: Optional[list[float]] = None
        self._latest_qd: Optional[list[float]] = None
        self._latest_lock = threading.Lock()

        self._spin_thread = threading.Thread(target=self._spin_forever, daemon=True)
        self._spin_thread.start()

        self._points = points_mod.load(self._yaml_path)
        self.get_logger().info(f"loaded test_points: {self._yaml_path}")

    def _spin_forever(self) -> None:
        while rclpy.ok():
            rclpy.spin_once(self, timeout_sec=0.05)

    def _on_joint_states(self, msg: JointState) -> None:
        # /joint_states는 알파벳 순서로 들어옴. URDF 순서(URDF_JOINT_ORDER)로 재정렬.
        if not msg.name:
            return
        idx = [msg.name.index(n) for n in URDF_JOINT_ORDER if n in msg.name]
        if len(idx) != 6:
            return
        q = [msg.position[i] for i in idx]
        qd = [msg.velocity[i] for i in idx] if msg.velocity else [0.0] * 6
        with self._latest_lock:
            self._latest_q = q
            self._latest_qd = qd

    # ---- helpers ----

    def _read_q(self) -> list[float]:
        with self._latest_lock:
            if self._latest_q is None:
                return [0.0] * 6
            return list(self._latest_q)

    def _read_qd(self) -> list[float]:
        with self._latest_lock:
            if self._latest_qd is None:
                return [0.0] * 6
            return list(self._latest_qd)

    def _publish_script(self, line: str) -> None:
        msg = String()
        msg.data = line
        self._pub.publish(msg)

    def _print_status(self) -> None:
        q = self._read_q()
        prompt.say("Current joint state (from /joint_states):")
        prompt.say(prompt.format_joint(q))
        prompt.say("Defined points:")
        for label in points_mod.TestPoints.LABELS:
            wp = self._points.get(label)
            mark = "✓" if wp.is_defined() else "·"
            prompt.say(f"  {mark} {label}")

    # ---- capture (TCP는 FK 계산이 없으면 못 가져오므로 joint만 저장 후 경고) ----

    def _capture_flow(self) -> None:
        label_key = prompt.prompt_key("save current state as [a/b/c/h]", "abch")
        if label_key is None:
            return
        label_map = {"a": "point_a", "b": "point_b", "c": "point_c", "h": "home"}
        label = label_map[label_key]
        q = self._read_q()
        existing = self._points.get(label)
        # urscript_runner는 TCP를 못 구하므로 기존 yaml의 tcp 값 보존 (rtde_runner로 캡처 권장)
        tcp = existing.tcp if existing.tcp is not None else [0.0] * 6
        if existing.tcp is None:
            prompt.say(
                f"  ⚠ TCP를 모름 — joint만 저장하고 TCP는 [0]*6로 placeholder. "
                f"정확한 TCP는 rtde_runner의 C로 캡처 권장."
            )
        self._points.set(label, q, tcp)
        points_mod.save(self._yaml_path, self._points)
        prompt.say(f"  captured to '{label}' and saved to {self._yaml_path}")

    # ---- URScript builders ----

    def _movej_script(self, q: list[float]) -> str:
        return f"movej({_format_floats(q)}, a={self._j_accel}, v={self._j_speed})"

    def _movel_script(self, tcp: list[float]) -> str:
        return f"movel({_format_pose(tcp)}, a={self._t_accel}, v={self._t_speed})"

    def _movep_script(self, tcp: list[float], blend: float = 0.0) -> str:
        return f"movep({_format_pose(tcp)}, a={self._t_accel}, v={self._t_speed}, r={blend})"

    def _movec_script(self, via_tcp: list[float], target_tcp: list[float]) -> str:
        return (
            f"movec({_format_pose(via_tcp)}, {_format_pose(target_tcp)}, "
            f"a={self._t_accel}, v={self._t_speed}, r=0)"
        )

    def _servoj_script(self, q: list[float], dt: float = 0.008) -> str:
        return f"servoj({_format_floats(q)}, 0, 0, {dt}, 0.1, 300)"

    def _servol_script(self, tcp: list[float], dt: float = 0.008) -> str:
        return f"servol({_format_pose(tcp)}, t={dt})"

    def _speedj_script(self, qd: list[float]) -> str:
        return f"speedj({_format_floats(qd)}, a={self._j_accel}, t={self._auto_stop_sec})"

    def _speedl_script(self, v: list[float]) -> str:
        return f"speedl({_format_floats(v)}, a={self._t_accel}, t={self._auto_stop_sec})"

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

        if cmd_key in ("j", "l", "p", "c"):
            safety.warn_if_external_control("urscript")

        if not prompt.confirm("execute?", default=False):
            prompt.say("  cancelled")
            return

        if cmd_key == "j":
            line = self._movej_script(wp.joint)
        elif cmd_key == "l":
            line = self._movel_script(wp.tcp)
        elif cmd_key == "p":
            line = self._movep_script(wp.tcp)
        elif cmd_key == "c":
            via = points_mod.require_defined(self._points, "point_c")
            line = self._movec_script(via.tcp, wp.tcp)
        elif cmd_key == "i":
            line = self._servoj_script(wp.joint)
        elif cmd_key == "k":
            line = self._servol_script(wp.tcp)
        elif cmd_key == "u":
            cur = self._read_q()
            delta = [t - c for t, c in zip(wp.joint, cur)]
            norm = max(abs(d) for d in delta) or 1.0
            qd = [d / norm * self._j_speed for d in delta]
            line = self._speedj_script(qd)
        elif cmd_key == "v":
            line = self._speedl_script([0.0, 0.0, self._t_speed * 0.5, 0.0, 0.0, 0.0])
        else:
            prompt.say(f"  unhandled command: {cmd_key}")
            return

        prompt.say(f"  publishing: {line}")
        self._publish_script(line)

    def _go_home(self) -> None:
        try:
            home = points_mod.require_defined(self._points, "home")
        except ValueError as exc:
            prompt.say(f"  {exc}")
            return
        safety.warn_if_external_control("urscript")
        if not prompt.confirm("movej to HOME?", default=False):
            return
        self._publish_script(self._movej_script(home.joint))

    def _stop_now(self) -> None:
        self._publish_script(f"stopj({self._j_accel})")

    def _unlock_protective(self) -> None:
        if not self._unlock_client.wait_for_service(timeout_sec=2.0):
            prompt.say("  unlock service not available")
            return
        future = self._unlock_client.call_async(Trigger.Request())
        # 별도 스핀 스레드가 처리 중이므로 future 결과만 polling
        deadline = monotonic() + 3.0
        while monotonic() < deadline and not future.done():
            sleep(0.05)
        if not future.done():
            prompt.say("  unlock call timed out")
            return
        result = future.result()
        if result is not None and result.success:
            prompt.say(f"  unlocked: {result.message}")
        else:
            msg = result.message if result is not None else "(no result)"
            prompt.say(f"  unlock failed: {msg}")

    def _measure_flow(self) -> None:
        kind = prompt.prompt_key("measure: [c]md→motion or [s]top reaction?", "cs")
        if kind is None:
            return
        n = prompt.prompt_int("repeats", default=20) or 20

        if kind == "c":
            try:
                a = points_mod.require_defined(self._points, "point_a")
                b = points_mod.require_defined(self._points, "point_b")
            except ValueError as exc:
                prompt.say(f"  {exc}")
                return

            # 기본은 servoj — movej는 protective stop 위험이 있어 측정에 부적합
            cmd_choice = prompt.prompt_key(
                "use [j]movej (risky) or [i]servoj-step?", "ji"
            )
            if cmd_choice is None:
                return

            toggle = {"target": a}

            def send():
                tgt = toggle["target"]
                if cmd_choice == "j":
                    self._publish_script(self._movej_script(tgt.joint))
                else:
                    self._publish_script(self._servoj_script(tgt.joint))

            def settle():
                toggle["target"] = b if toggle["target"] is a else a
                sleep(0.2)

            prompt.say(f"\nmeasuring cmd→motion (URScript {cmd_choice} A↔B, n={n})")
            stats = measure_command_to_motion(
                send_fn=send,
                read_qd_fn=self._read_qd,
                settle_fn=settle,
                n=n,
                label=f"urscript {COMMAND_KEYS[cmd_choice]} cmd→motion",
                log_fn=prompt.say,
            )
            prompt.say("\n" + stats.summary())
        else:
            qd = [0.0, 0.0, self._j_speed * 0.5, 0.0, 0.0, 0.0]

            def speed_fn():
                self._publish_script(self._speedj_script(qd))

            def stop_fn():
                self._publish_script(f"stopj({self._j_accel})")

            prompt.say(f"\nmeasuring stop reaction (speedj → stopj URScript, n={n})")
            stats = measure_stop_reaction(
                speed_fn=speed_fn,
                stop_fn=stop_fn,
                read_qd_fn=self._read_qd,
                n=n,
                label="urscript stopj reaction",
                log_fn=prompt.say,
            )
            prompt.say("\n" + stats.summary())

    # ---- main loop ----

    def run(self) -> None:
        # /joint_states 메시지 한 번이라도 들어와야 측정 가능
        deadline = monotonic() + 5.0
        while self._latest_q is None and monotonic() < deadline:
            sleep(0.1)
        if self._latest_q is None:
            self.get_logger().warn(
                "/joint_states 미수신 — ur_control.launch.py가 떠있는지 확인."
            )
        self._print_help()
        main_keys = "jlpcikuv" + "hsrxm?q"
        while rclpy.ok():
            try:
                ch = prompt.prompt_key("\nurscript", main_keys)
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
            "\nKeys (URScript topic mode — ur_control.launch.py 필수):\n"
            "  j/l/p   movej/movel/movep (then a/b/h/c)\n"
            "  i/k     servoj/servol    (then a/b/h/c) — External Control과 충돌 없음\n"
            "  u/v     speedj/speedl    (then a/b/h/c)\n"
            "  c       movec via point_c (then a/b)\n"
            "  r       record (capture) — joint만 (정확한 TCP는 rtde_runner로 권장)\n"
            "  m       measure latency (cmd→motion or stop reaction)\n"
            "  h       go HOME (movej URScript — ⚠ protective stop 위험)\n"
            "  s       stopj now\n"
            "  x       unlock protective stop\n"
            "  ?       print state + defined points\n"
            "  q       quit"
        )


def main(args=None):
    rclpy.init(args=args)
    runner = UrscriptRunner()
    try:
        runner.run()
    except KeyboardInterrupt:
        pass
    finally:
        runner.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()
