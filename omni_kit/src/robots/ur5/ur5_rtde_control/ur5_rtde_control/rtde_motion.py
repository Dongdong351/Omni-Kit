"""ur_rtde 기반 모션 클라이언트.

ur5_waypoint_controller의 cartesian_motion.py(MoveIt 의존)를 대체.
RTDEControlInterface가 자체 control script에서 IK/FK/cartesian/joint
모두 처리하므로 MoveIt(/compute_ik, /compute_fk, /compute_cartesian_path)
서비스가 필요 없다.

- pose 형식: ur_rtde 표준 [x, y, z (m), rx, ry, rz (axis-angle, rad)]
  ※ ur5_waypoint_controller는 geometry_msgs/Pose(quaternion)를 썼지만
    여기서는 ur_rtde 호환 list[6]만 사용 — 변환 헬퍼 불필요.

- 단위: SI 전부 (m, m/s, m/s², rad, rad/s, rad/s²)
"""

from typing import Optional

from rtde_control import RTDEControlInterface
from rtde_receive import RTDEReceiveInterface
from dashboard_client import DashboardClient


def pose_with_z_offset(pose: list[float], dz: float) -> list[float]:
    """base frame z 방향으로 dz(m) 만큼 옮긴 pose 반환. 회전은 그대로."""
    return [pose[0], pose[1], pose[2] + dz, pose[3], pose[4], pose[5]]


def pose_distance(p1: list[float], p2: list[float]) -> float:
    """xyz 위치 거리 (m). 회전은 무시."""
    dx, dy, dz = p1[0] - p2[0], p1[1] - p2[1], p1[2] - p2[2]
    return (dx * dx + dy * dy + dz * dz) ** 0.5


class RtdeMotionClient:
    """ur_rtde 직접 호출 wrapper.

    펜던트의 ur_rtde control script가 reverse socket으로 명령 받음.
    Move 탭 manual jog 등으로 script가 죽으면 ensure_program_running()이
    RTDEControlInterface 재생성으로 자동 복구.
    """

    def __init__(self, robot_ip: str, logger=None):
        self._robot_ip = robot_ip
        self._logger = logger
        self._rtde_c: Optional[RTDEControlInterface] = None
        self._rtde_r: Optional[RTDEReceiveInterface] = None
        self._dashboard: Optional[DashboardClient] = None

    # ---- lifecycle ----

    def connect(self) -> None:
        self._log_info(f"connecting to {self._robot_ip} via ur_rtde...")
        self._rtde_c = RTDEControlInterface(self._robot_ip)
        self._rtde_r = RTDEReceiveInterface(self._robot_ip)
        self._dashboard = DashboardClient(self._robot_ip)
        try:
            self._dashboard.connect()
        except Exception as exc:   # noqa: BLE001
            self._log_warn(f"dashboard connect failed (non-fatal): {exc}")

    def disconnect(self) -> None:
        for c in (self._rtde_c, self._rtde_r):
            if c is None:
                continue
            try:
                if c.isConnected():
                    c.disconnect()
            except Exception:
                pass
        if self._dashboard is not None:
            try:
                self._dashboard.disconnect()
            except Exception:
                pass

    # ---- state ----

    def current_joint(self) -> list[float]:
        return list(self._rtde_r.getActualQ())

    def current_pose(self) -> list[float]:
        return list(self._rtde_r.getActualTCPPose())

    # ---- FK / IK ----

    def get_fk(self, q: list[float]) -> Optional[list[float]]:
        """joint q에 대한 TCP pose 계산.

        tcp_offset 인자를 넘기지 않음 → robot의 active TCP를 ur_rtde가 사용.
        그리퍼 길이 등 펜던트에 설정된 TCP 오프셋이 반영됨.
        ur_rtde가 calibrated kinematics로 자체 계산하므로 펜던트 통신 거의 없음.
        """
        try:
            return list(self._rtde_c.getForwardKinematics(q))
        except Exception as exc:   # noqa: BLE001
            self._log_error(f"get_fk failed: {exc}")
            return None

    def get_ik(self, pose: list[float],
               seed_joint: Optional[list[float]] = None) -> Optional[list[float]]:
        """Inverse kinematics with qnear-based branch control.

        ur_rtde default 1e-10은 axis-angle singularity 근처에서 fail.
        1mm/0.6° 수준으로 완화하면 풀이 가능. seed_joint(qnear)로 분기 명시적 제어.
        """
        max_pos_err = 1e-3   # 1 mm
        max_ori_err = 1e-2   # ~0.6°
        try:
            if seed_joint is not None:
                return list(self._rtde_c.getInverseKinematics(
                    pose, seed_joint, max_pos_err, max_ori_err
                ))
            return list(self._rtde_c.getInverseKinematics(
                pose, [], max_pos_err, max_ori_err
            ))
        except Exception as exc:   # noqa: BLE001
            self._log_error(f"get_ik failed: {exc}")
            return None

    # ---- motion ----

    def move_joint(self, q: list[float], speed: float, accel: float,
                   blocking: bool = True) -> bool:
        ok = self._rtde_c.moveJ(q, speed, accel, not blocking)
        if ok is False:
            self._log_error("moveJ returned False")
        return ok is not False

    def move_pose_linear(self, pose: list[float], speed: float, accel: float,
                         blocking: bool = True) -> bool:
        ok = self._rtde_c.moveL(pose, speed, accel, not blocking)
        if ok is False:
            self._log_error("moveL returned False")
        return ok is not False

    def move_pose_via_joint(self, pose: list[float], seed_joint: list[float],
                            speed: float, accel: float) -> bool:
        """deprecated 호환용 — 내부적으로 moveJ_IK 호출.

        seed_joint 인자는 무시됨 (펜던트 internal IK가 자체 분기 결정).
        """
        return self.move_pose_joint(pose, speed, accel)

    def move_pose_joint(self, pose: list[float], speed: float, accel: float,
                        blocking: bool = True) -> bool:
        """URScript movej(pose) — pose를 받아 펜던트 internal IK로 joint motion.

        ur_rtde의 moveJ_IK 호출. 단발 query인 get_inverse_kin이 fail하는
        axis-angle singular 자세(norm ≈ π)에서도 펜던트 internal IK가
        robust하게 풀음. cartesian 직선 보간이 아니라 joint 공간 보간 →
        IK 분기 점프 위험 없음.
        """
        ok = self._rtde_c.moveJ_IK(pose, speed, accel, not blocking)
        if ok is False:
            self._log_error("moveJ_IK returned False")
        return ok is not False

    # ---- safety / recovery ----

    def is_program_running(self) -> bool:
        try:
            return self._rtde_c.isProgramRunning()
        except Exception:
            return False

    def ensure_program_running(self) -> bool:
        """control script 죽어있으면 RTDEControlInterface 재생성으로 복구.

        펜던트 Move 탭 manual jog가 reverse socket을 끊어 control script가
        "Another thread is already controlling the robot" 에러로 종료된 경우.
        TCP 연결(isConnected)은 살아있어도 명령은 무시되므로 isProgramRunning을
        쓴다."""
        if self.is_program_running():
            return True
        self._log_warn("control program 멈춤 감지 — 자동 재시작 시도")
        try:
            self._rtde_c.disconnect()
        except Exception:
            pass
        try:
            self._rtde_c = RTDEControlInterface(self._robot_ip)
        except Exception as exc:   # noqa: BLE001
            self._log_error(f"RTDEControlInterface 재생성 실패: {exc}")
            return False
        if self.is_program_running():
            self._log_info("control program 재시작 성공")
            return True
        self._log_error("재시작 후에도 program 멈춤 — 펜던트 확인 필요")
        return False

    def stop_now(self) -> None:
        try:
            self._rtde_c.stopJ(2.0)
        except Exception:
            pass

    def unlock_protective_stop(self) -> bool:
        if self._dashboard is None:
            return False
        try:
            for closer in ("closeSafetyPopup", "closePopup"):
                try:
                    getattr(self._dashboard, closer)()
                except Exception:
                    pass
            self._dashboard.unlockProtectiveStop()
        except Exception as exc:   # noqa: BLE001
            self._log_error(f"unlock failed: {exc}")
            return False
        # CB3는 unlock 후 control 세션 재생성이 안전
        try:
            self._rtde_c.disconnect()
        except Exception:
            pass
        try:
            self._rtde_c = RTDEControlInterface(self._robot_ip)
        except Exception as exc:   # noqa: BLE001
            self._log_error(f"reconnect after unlock failed: {exc}")
            return False
        return True

    # ---- logging ----

    def _log_info(self, msg: str) -> None:
        if self._logger:
            self._logger.info(msg)

    def _log_warn(self, msg: str) -> None:
        if self._logger:
            self._logger.warn(msg)

    def _log_error(self, msg: str) -> None:
        if self._logger:
            self._logger.error(msg)
