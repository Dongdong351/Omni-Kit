from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, IncludeLaunchDescription
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration, PathJoinSubstitution
from launch_ros.substitutions import FindPackageShare


def generate_launch_description():
    config_file = LaunchConfiguration("config_file")
    monitor_streams = LaunchConfiguration("monitor_streams")
    rviz_config = LaunchConfiguration("rviz_config")

    package_share = FindPackageShare("realsense_bringup")
    default_rviz_config = PathJoinSubstitution(
        [package_share, "config", "realsense_client_split4.rviz"]
    )
    rs_client_launch = PathJoinSubstitution(
        [package_share, "launch", "rs_client.launch.py"]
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
            "monitor_streams",
            default_value="true",
            description="Monitor actual image topic resolution and receive FPS.",
        ),
        DeclareLaunchArgument(
            "rviz_config",
            default_value=default_rviz_config,
            description="rviz2 config file path for the RealSense monitor preset.",
        ),
        IncludeLaunchDescription(
            PythonLaunchDescriptionSource([rs_client_launch]),
            launch_arguments={
                "config_file": config_file,
                "launch_rviz": "true",
                "monitor_streams": monitor_streams,
                "rviz_config": rviz_config,
            }.items(),
        ),
    ])
