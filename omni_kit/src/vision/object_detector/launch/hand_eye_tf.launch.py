from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration, PathJoinSubstitution
from launch_ros.actions import Node
from launch_ros.substitutions import FindPackageShare


def generate_launch_description():
    config_file = LaunchConfiguration("config_file")
    allow_pending = LaunchConfiguration("allow_pending")
    default_config_file = PathJoinSubstitution(
        [FindPackageShare("object_detector"), "config", "hand_eye_calibration.yaml"]
    )

    return LaunchDescription([
        DeclareLaunchArgument(
            "config_file",
            default_value=default_config_file,
            description="Measured tool0 -> camera_color_optical_frame calibration YAML.",
        ),
        DeclareLaunchArgument(
            "allow_pending",
            default_value="false",
            description="Publish placeholder/pending calibration YAML for smoke tests only.",
        ),
        Node(
            package="object_detector",
            executable="publish_hand_eye_tf",
            name="hand_eye_static_tf_publisher",
            output="screen",
            arguments=[
                "--config-file",
                config_file,
                "--allow-pending",
                allow_pending,
            ],
        ),
    ])
