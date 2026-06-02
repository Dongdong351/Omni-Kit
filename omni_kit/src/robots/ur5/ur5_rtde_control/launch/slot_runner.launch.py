"""ur5_rtde_control slot_runner launch.

⚠ ur_control.launch.py / ur_moveit.launch.py 띄우지 말 것.
ur_rtde가 자체 control script를 펜던트에 push하므로 충돌 없이 동작.
펜던트는 Welcome Screen 또는 빈 program 상태여야 자동 시작 가능.

사용 예:
  # 일반 사용 (그리퍼 포함)
  ros2 launch onrobot_driver onrobot.launch.py gripper_type:=2fg7
  ros2 launch ur5_rtde_control slot_runner.launch.py

  # 벤치마크 (그리퍼 끄고 모션만)
  ros2 launch ur5_rtde_control slot_runner.launch.py gripper_enable:=false
  # 그 후 'b' 키 입력 → 1→5,2→6,3→7,4→8 자동 시퀀스 + 시간 측정
"""

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration, PathJoinSubstitution
from launch_ros.actions import Node
from launch_ros.substitutions import FindPackageShare


def generate_launch_description():
    default_slots_yaml = PathJoinSubstitution(
        [FindPackageShare("ur5_rtde_control"), "config", "slots.yaml"]
    )

    return LaunchDescription([
        DeclareLaunchArgument(
            "robot_ip", default_value="192.168.1.11",
            description="UR5 controller IP",
        ),
        DeclareLaunchArgument(
            "slots_yaml", default_value=default_slots_yaml,
            description="슬롯 정의 YAML 경로",
        ),

        # 그리퍼
        DeclareLaunchArgument(
            "gripper_enable", default_value="true",
            description="False면 그리퍼 호출 skip (벤치마크 시 모션만 비교)",
        ),
        DeclareLaunchArgument(
            "gripper_open_diameter",  default_value="38.5",
            description="그리퍼 open 외부 폭 (mm)",
        ),
        DeclareLaunchArgument(
            "gripper_close_diameter", default_value="28.2",
            description="그리퍼 close 외부 폭 (mm)",
        ),
        DeclareLaunchArgument(
            "gripper_force",          default_value="20.0",
            description="그리퍼 파지 힘 (N). 2FG7 펌웨어 상한 20N",
        ),
        DeclareLaunchArgument(
            "gripper_wait",           default_value="2.0",
            description="그리퍼 동작 완료 대기 시간 (초)",
        ),

        # 명령 소스
        DeclareLaunchArgument(
            "command_source", default_value="keyboard",
            description="'keyboard' 또는 'topic' (/ur5_command 구독, STT 통합용)",
        ),
        DeclareLaunchArgument(
            "command_topic", default_value="/ur5_command",
            description="command_source=topic일 때 구독 토픽 (std_msgs/String)",
        ),

        # 모션 속도 (ur5_waypoint_controller와 동일 default — 비교 공정성)
        DeclareLaunchArgument(
            "transit_velocity_m_s", default_value="0.20",
            description="큰 이동 cartesian 속도 (m/s)",
        ),
        DeclareLaunchArgument(
            "approach_velocity_m_s", default_value="0.05",
            description="픽/플레이스 직전 하강·상승 cartesian 속도 (m/s)",
        ),
        DeclareLaunchArgument(
            "tcp_accel_m_s2", default_value="0.5",
            description="TCP 가속도 (m/s²)",
        ),
        DeclareLaunchArgument(
            "joint_speed_rad_s", default_value="0.785",   # 45 deg/s
            description="joint motion 최대 속도 (rad/s) — 일반 큰 이동",
        ),
        DeclareLaunchArgument(
            "joint_accel_rad_s2", default_value="1.396",  # 80 deg/s²
            description="joint 가속도 (rad/s²)",
        ),
        DeclareLaunchArgument(
            "jog_joint_speed_rad_s", default_value="0.175",   # 10 deg/s
            description="j<slot> 단순 jog 속도 (rad/s) — 안전상 천천히",
        ),
        DeclareLaunchArgument(
            "jog_joint_accel_rad_s2", default_value="0.349",  # 20 deg/s²
            description="j<slot> 단순 jog 가속도 (rad/s²)",
        ),

        Node(
            package="ur5_rtde_control",
            executable="slot_runner",
            name="slot_runner",
            output="screen",
            emulate_tty=True,
            parameters=[{
                "robot_ip":               LaunchConfiguration("robot_ip"),
                "slots_yaml":             LaunchConfiguration("slots_yaml"),
                "gripper_enable":         LaunchConfiguration("gripper_enable"),
                "gripper_open_diameter":  LaunchConfiguration("gripper_open_diameter"),
                "gripper_close_diameter": LaunchConfiguration("gripper_close_diameter"),
                "gripper_force":          LaunchConfiguration("gripper_force"),
                "gripper_wait":           LaunchConfiguration("gripper_wait"),
                "command_source":         LaunchConfiguration("command_source"),
                "command_topic":          LaunchConfiguration("command_topic"),
                "transit_velocity_m_s":   LaunchConfiguration("transit_velocity_m_s"),
                "approach_velocity_m_s":  LaunchConfiguration("approach_velocity_m_s"),
                "tcp_accel_m_s2":         LaunchConfiguration("tcp_accel_m_s2"),
                "joint_speed_rad_s":      LaunchConfiguration("joint_speed_rad_s"),
                "joint_accel_rad_s2":     LaunchConfiguration("joint_accel_rad_s2"),
                "jog_joint_speed_rad_s":  LaunchConfiguration("jog_joint_speed_rad_s"),
                "jog_joint_accel_rad_s2": LaunchConfiguration("jog_joint_accel_rad_s2"),
            }],
        ),
    ])
