#!/usr/bin/env python3
"""
TM30S Trajectory Sender — Action Client 학습용 노드.

/tmr_arm_controller/follow_joint_trajectory 액션으로 궤적 전송.
Gazebo 시뮬 + 실기 둘 다 동일 코드로 동작해야 함.

학습 포인트:
  1. ActionClient 생성 + 서버 대기
  2. Goal 구성 (JointTrajectory + 6개 관절 이름 + 웨이포인트)
  3. Feedback 콜백으로 진행 상황 로그
  4. Result 받아 성공/실패 판별
  5. rclpy 비동기 처리 (Future 기반)
"""

import rclpy
from rclpy.action import ActionClient
from rclpy.node import Node

from builtin_interfaces.msg import Duration
from control_msgs.action import FollowJointTrajectory
from trajectory_msgs.msg import JointTrajectory, JointTrajectoryPoint


# TM30S 관절 이름 — 순서 반드시 이대로 (/joint_states가 섞여서 와도 무관)
TM30S_JOINT_NAMES = [
    'joint_1', 'joint_2', 'joint_3',
    'joint_4', 'joint_5', 'joint_6',
]

# 액션 서버 이름 — Gazebo와 실기에서 동일
ACTION_NAME = '/tmr_arm_controller/follow_joint_trajectory'


class TMTrajectorySender(Node):
    def __init__(self) -> None:
        super().__init__('tm_trajectory_sender')
        self._client = ActionClient(self, FollowJointTrajectory, ACTION_NAME)

    # ---------- public API ----------

    def send_trajectory(self, waypoints: list[tuple[list[float], float]]) -> bool:
        """
        웨이포인트 리스트를 액션으로 전송하고 완료까지 대기.

        Args:
            waypoints: [(positions_6list, time_from_start_sec), ...]
                예: [([0, 0, 1.57, 0, 0, 0], 3.0)]

        Returns:
            성공 여부 (True / False)
        """
        # 1. 서버 대기
        self.get_logger().info(f'액션 서버 대기 중: {ACTION_NAME}')
        if not self._client.wait_for_server(timeout_sec=5.0):
            self.get_logger().error('액션 서버 응답 없음. 드라이버/컨트롤러 상태 확인 필요.')
            return False
        self.get_logger().info('액션 서버 연결됨.')

        # 2. Goal 메시지 구성
        goal_msg = FollowJointTrajectory.Goal()
        goal_msg.trajectory = self._build_trajectory(waypoints)

        # 3. 비동기 goal 전송 + feedback 콜백 등록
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

        # 4. 결과 대기
        result_future = goal_handle.get_result_async()
        rclpy.spin_until_future_complete(self, result_future)
        result = result_future.result().result

        # 5. 결과 판별
        if result.error_code == FollowJointTrajectory.Result.SUCCESSFUL:
            self.get_logger().info(f'✅ 성공: {result.error_string}')
            return True
        else:
            self.get_logger().error(
                f'❌ 실패: code={result.error_code}, msg={result.error_string}'
            )
            return False

    # ---------- internal ----------

    def _build_trajectory(
        self,
        waypoints: list[tuple[list[float], float]],
    ) -> JointTrajectory:
        traj = JointTrajectory()
        traj.joint_names = TM30S_JOINT_NAMES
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
        """진행 상황 로그 (0.5초에 한 번 정도)."""
        # 너무 자주 찍히니 time_from_start로 스로틀
        t = feedback_msg.feedback.actual.time_from_start
        t_sec = t.sec + t.nanosec * 1e-9
        # 정수 초일 때만 출력
        if abs(t_sec - round(t_sec)) < 0.05:
            actual = feedback_msg.feedback.actual.positions
            line = ' | '.join(f'{p:+.2f}' for p in actual)
            self.get_logger().info(f'  [{t_sec:.1f}s] actual: {line}')


def main() -> None:
    rclpy.init()
    node = TMTrajectorySender()

    # 멀티 웨이포인트 궤적 — 여러 자세를 연속으로 거침
    # 각 (positions, time_from_start) 튜플:
    #   - positions: 6개 관절 목표 각도 (rad)
    #   - time_from_start: 궤적 시작 기준 누적 시간 (sec)
    waypoints = [
        # 1단계: 팔 접기 (3초)
        ([0.0,  0.5,  1.0,  0.0,  0.0,  0.0], 3.0),
        # 2단계: 왼쪽으로 돌리며 펼치기 (3초 더)
        ([1.0,  0.3,  0.5,  0.5,  0.5,  0.0], 6.0),
        # 3단계: 오른쪽으로 돌리며 다른 자세 (3초 더)
        ([-1.0, -0.3, 0.5,  0.0, -0.3,  0.5], 9.0),
        # 4단계: 홈 포즈 복귀 (3초 더)
        ([0.0,  0.0,  0.0,  0.0,  0.0,  0.0], 12.0),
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