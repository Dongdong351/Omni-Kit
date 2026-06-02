"""urscript_runner launch.

⚠ ur_control.launch.py가 떠있어야 /urscript_interface/script_command 토픽이 살아있음.
펜던트는 ext_ctrl.urp 실행 중(External Control 모드).
movej/movel을 보내면 protective stop 위험 — 학습/관찰 목적.
"""

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration, PathJoinSubstitution
from launch_ros.actions import Node
from launch_ros.substitutions import FindPackageShare


def generate_launch_description():
    default_yaml = PathJoinSubstitution(
        [FindPackageShare("ur5_test"), "config", "test_points.yaml"]
    )

    return LaunchDescription([
        DeclareLaunchArgument(
            "script_topic", default_value="/urscript_interface/script_command",
            description="URScript publish 대상 토픽",
        ),
        DeclareLaunchArgument(
            "joint_states_topic", default_value="/joint_states",
            description="joint state 구독 토픽",
        ),
        DeclareLaunchArgument(
            "unlock_service", default_value="/dashboard_client/unlock_protective_stop",
            description="protective stop unlock 서비스",
        ),
        DeclareLaunchArgument(
            "test_points_yaml", default_value=default_yaml,
            description="test_points.yaml 경로",
        ),
        DeclareLaunchArgument("joint_speed", default_value="0.3"),
        DeclareLaunchArgument("joint_accel", default_value="0.5"),
        DeclareLaunchArgument("tcp_speed",   default_value="0.05"),
        DeclareLaunchArgument("tcp_accel",   default_value="0.3"),
        DeclareLaunchArgument("auto_stop_sec", default_value="2.0"),
        Node(
            package="ur5_test",
            executable="urscript_runner",
            name="urscript_runner",
            output="screen",
            emulate_tty=True,
            parameters=[{
                "script_topic":        LaunchConfiguration("script_topic"),
                "joint_states_topic":  LaunchConfiguration("joint_states_topic"),
                "unlock_service":      LaunchConfiguration("unlock_service"),
                "test_points_yaml":    LaunchConfiguration("test_points_yaml"),
                "joint_speed":         LaunchConfiguration("joint_speed"),
                "joint_accel":         LaunchConfiguration("joint_accel"),
                "tcp_speed":           LaunchConfiguration("tcp_speed"),
                "tcp_accel":           LaunchConfiguration("tcp_accel"),
                "auto_stop_sec":       LaunchConfiguration("auto_stop_sec"),
            }],
        ),
    ])
