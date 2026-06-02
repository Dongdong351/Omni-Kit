from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration, PathJoinSubstitution
from launch.substitutions import FindExecutable
from launch_ros.actions import Node
from launch_ros.substitutions import FindPackageShare


def generate_launch_description():
    default_slots_yaml = PathJoinSubstitution(
        [FindPackageShare("ur5_waypoint_controller"), "config", "slots.yaml"]
    )

    return LaunchDescription([
        DeclareLaunchArgument(
            "action_server",
            default_value="/passthrough_trajectory_controller/follow_joint_trajectory",
            description="FollowJointTrajectory 액션 서버 이름",
        ),
        DeclareLaunchArgument(
            "slots_yaml",
            default_value=default_slots_yaml,
            description="슬롯 정의 YAML 경로",
        ),
        DeclareLaunchArgument(
            "command_source",
            default_value="keyboard",
            description="명령 소스. 'keyboard' = 단말 raw key, 'topic' = /ur5_command 구독 (STT 등 외부 노드 통합용)",
        ),
        DeclareLaunchArgument(
            "command_topic",
            default_value="/ur5_command",
            description="command_source=topic일 때 구독할 토픽 (std_msgs/String)",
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
        DeclareLaunchArgument(
            "cartesian_step_m",       default_value="0.005",
            description="compute_cartesian_path 보간 간격 (m)",
        ),
        DeclareLaunchArgument(
            "cartesian_jump_thresh",  default_value="5.0",
            description="IK 분기 점프 제한 (0.0이면 비활성)",
        ),
        DeclareLaunchArgument(
            "transit_velocity_m_s",   default_value="0.20",
            description="큰 이동(pick_ready↔above, above↔above) cartesian 속도 (m/s)",
        ),
        DeclareLaunchArgument(
            "approach_velocity_m_s",  default_value="0.05",
            description="픽/플레이스 직전 하강·상승 cartesian 속도 (m/s, 안전 위해 천천히)",
        ),
        DeclareLaunchArgument(
            "cartesian_min_seg_sec",  default_value="1.0",
            description="짧은 segment의 최소 시간 (초). 가속/감속 시각적으로 보이도록 1초 권장",
        ),
        Node(
            package="ur5_waypoint_controller",
            executable="slot_runner",
            name="slot_runner",
            output="screen",
            parameters=[{
                "action_server":          LaunchConfiguration("action_server"),
                "slots_yaml":             LaunchConfiguration("slots_yaml"),
                "command_source":         LaunchConfiguration("command_source"),
                "command_topic":          LaunchConfiguration("command_topic"),
                "gripper_open_diameter":  LaunchConfiguration("gripper_open_diameter"),
                "gripper_close_diameter": LaunchConfiguration("gripper_close_diameter"),
                "gripper_force":          LaunchConfiguration("gripper_force"),
                "gripper_wait":           LaunchConfiguration("gripper_wait"),
                "cartesian_step_m":       LaunchConfiguration("cartesian_step_m"),
                "cartesian_jump_thresh":  LaunchConfiguration("cartesian_jump_thresh"),
                "transit_velocity_m_s":   LaunchConfiguration("transit_velocity_m_s"),
                "approach_velocity_m_s":  LaunchConfiguration("approach_velocity_m_s"),
                "cartesian_min_seg_sec":  LaunchConfiguration("cartesian_min_seg_sec"),
            }],
        ),
    ])
