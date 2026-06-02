from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node


def generate_launch_description():
    config_file = LaunchConfiguration("config_file")

    return LaunchDescription([
        DeclareLaunchArgument(
            "config_file",
            default_value="",
            description=(
                "Optional RealSense bridge config path. Empty uses "
                "REALSENSE_BRIDGE_CONFIG or omni_kit/config/network/realsense_bridge.yaml."
            ),
        ),
        Node(
            package="realsense_bringup",
            executable="rs_dds_adapter_supervisor",
            name="rs_dds_adapter_supervisor",
            output="screen",
            arguments=["--config-file", config_file],
        ),
    ])
