#!/usr/bin/env python3
"""
UR5 Trajectory Sender — Action Client 학습용 노드.

/scaled_joint_trajectory_controller/follow_joint_trajectory 액션으로 궤적 전송.
URSim 시뮬 + 실기 둘 다 동일 코드로 동작해야 함.

TM30S trajectory_sender와 동일 구조. 차이점:
  - 액션 이름: scaled_joint_trajectory_controller (UR)
  - 조인트 이름: shoulder_pan_joint ~ wrist_3_joint (UR)
"""

import rclpy
from rclpy.action import ActionClient
from rclpy.node import Node

from builtin_interfaces.msg import Duration
from control_msgs.action import FollowJointTrajectory
from trajectory_msgs.msg import JointTrajectory, JointTrajectoryPoint


# UR5 관절 이름 — URDF 표준 순서
UR5_JOINT_NAMES = [
    'shoulder_pan_joint',
    'shoulder_lift_joint',
    'elbow_joint',
    'wrist_1_joint',
    'wrist_2_joint',
    'wrist_3_joint',
]

# 액션 서버 이름 — UR은 scaled 컨트롤러 사용
ACTION_NAME = '/scaled_joint_trajectory_controller/follow_joint_trajectory'


class UR5TrajectorySender(Node):
    def __init__(self) -> None:
        super().__init__('ur5_trajectory_sender')
        self._client = ActionClient(self, FollowJointTrajectory, ACTION_NAME)

    def send_trajectory(self, waypoints: list[tuple[list[float], float]]) -> bool:
        """웨이포인트 리스트를 액션으로 전송하고 완료까지 대기."""
        self.get_logger().info(f'액션 서버 대기 중: {ACTION_NAME}')
        if not self._client.wait_for_server(timeout_sec=5.0):
            self.get_logger().error(
                '액션 서버 응답 없음. 드라이버/컨트롤러 상태 확인 필요.\n'
                '(External Control이 Play 상태인지 확인: dashboard_client --cmd program_running)'
            )
            return False
        self.get_logger().info('액션 서버 연결됨.')

        goal_msg = FollowJointTrajectory.Goal()
        goal_msg.trajectory = self._build_trajectory(waypoints)

        self.get_logger().info(f'궤적 전송: {len(waypoints)}개 웨이포인트')
        send_future = self._client.send_goal_async(
            goal_msg,
            feedback_callback=self._on_feedback,
        )
        rclpy.spin_until_future_complete(self, send_future)
        goal_handle = send_future.result()

        if goal_handle is None or not goal_handle.accepted:
            self.get_logger().error('Goal rejected by server.')
            return False
        self.get_logger().info('Goal accepted by server. 실행 중...')

        result_future = goal_handle.get_result_async()
        rclpy.spin_until_future_complete(self, result_future)
        result = result_future.result().result

        if result.error_code == FollowJointTrajectory.Result.SUCCESSFUL:
            self.get_logger().info(f'✅ 성공: {result.error_string}')
            return True
        else:
            self.get_logger().error(
                f'❌ 실패: code={result.error_code}, msg={result.error_string}'
            )
            return False

    def _build_trajectory(
        self,
        waypoints: list[tuple[list[float], float]],
    ) -> JointTrajectory:
        traj = JointTrajectory()
        traj.joint_names = UR5_JOINT_NAMES
        for positions, t_sec in waypoints:
            if len(positions) != 6:
                raise ValueError(
                    f'positions는 6개여야 함. 받은 개수: {len(positions)}'
                )
            pt = JointTrajectoryPoint()
            pt.positions = positions
            pt.time_from_start = Duration(
                sec=int(t_sec),
                nanosec=int((t_sec - int(t_sec)) * 1e9),
            )
            traj.points.append(pt)
        return traj

    def _on_feedback(self, feedback_msg) -> None:
        t = feedback_msg.feedback.actual.time_from_start
        t_sec = t.sec + t.nanosec * 1e-9
        if abs(t_sec - round(t_sec)) < 0.05:
            actual = feedback_msg.feedback.actual.positions
            line = ' | '.join(f'{p:+.2f}' for p in actual)
            self.get_logger().info(f'  [{t_sec:.1f}s] actual: {line}')


def main() -> None:
    rclpy.init()
    node = UR5TrajectorySender()

    # UR5 안전한 테스트 자세 — 현재 URSim 기본 자세에서 부드럽게 움직임
    # 주의: UR URDF의 zero pose는 "팔 수평으로 완전 뻗음"이라 위험.
    # 항상 접힌 자세 기반으로 설계.
    #
    # 홈 기준 자세 (URSim 기본 포즈 근처):
    #   shoulder_pan:   -1.6   (본체 기준 90도 회전)
    #   shoulder_lift:  -1.57  (어깨 약간 올림)
    #   elbow:          -1.57  (팔꿈치 접힘)
    #   wrist_1:        -1.57
    #   wrist_2:         1.57
    #   wrist_3:         0.0
    waypoints = [
        # 1단계: 안전한 홈 자세
        ([-1.6, -1.57, -1.57, -1.57, 1.57, 0.0], 3.0),
        # 2단계: shoulder_pan 살짝 회전
        ([-0.8, -1.57, -1.57, -1.57, 1.57, 0.0], 6.0),
        # 3단계: elbow 살짝 접기
        ([-0.8, -1.57, -2.2, -1.0, 1.57, 0.0], 9.0),
        # 4단계: 홈 복귀
        ([-1.6, -1.57, -1.57, -1.57, 1.57, 0.0], 12.0),
    ]

    try:
        success = node.send_trajectory(waypoints)
        if success:
            node.get_logger().info('🎉 전체 궤적 실행 완료.')
        else:
            node.get_logger().error('궤적 실행 실패.')
    except KeyboardInterrupt:
        node.get_logger().info('사용자 중단.')
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()