from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.conditions import IfCondition
from launch.substitutions import LaunchConfiguration, PathJoinSubstitution
from launch_ros.actions import Node
from launch_ros.substitutions import FindPackageShare


def generate_launch_description():
    config_file = LaunchConfiguration("config_file")
    launch_rviz = LaunchConfiguration("launch_rviz")
    monitor_streams = LaunchConfiguration("monitor_streams")
    rviz_config = LaunchConfiguration("rviz_config")

    default_rviz_config = PathJoinSubstitution(
        [FindPackageShare("realsense_bringup"), "config", "realsense_client.rviz"]
    )

    return LaunchDescription([
        DeclareLaunchArgument(
            "config_file",
            default_value="",
            description=(
                "Optional RealSense bridge config path. Empty uses "
                "REALSENSE_BRIDGE_CONFIG or omni_kit/config/network/realsense_bridge.yaml."
            ),
        ),
        DeclareLaunchArgument(
            "launch_rviz",
            default_value="true",
            description="Launch rviz2 with the packaged RealSense verification preset.",
        ),
        DeclareLaunchArgument(
            "monitor_streams",
            default_value="false",
            description="Monitor actual image topic resolution and receive FPS.",
        ),
        DeclareLaunchArgument(
            "rviz_config",
            default_value=default_rviz_config,
            description="rviz2 config file path for color/depth/pointcloud verification.",
        ),
        Node(
            package="realsense_bringup",
            executable="rs_client_bridge",
            name="rs_client_bridge",
            output="screen",
            arguments=["--config-file", config_file],
        ),
        Node(
            package="realsense_bringup",
            executable="monitor_image_streams",
            name="monitor_image_streams",
            output="screen",
            arguments=["--config-file", config_file],
            condition=IfCondition(monitor_streams),
        ),
        Node(
            package="rviz2",
            executable="rviz2",
            name="realsense_rviz",
            output="screen",
            arguments=["-d", rviz_config],
            condition=IfCondition(launch_rviz),
        ),
    ])
