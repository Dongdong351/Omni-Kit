from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.conditions import IfCondition
from launch.substitutions import LaunchConfiguration, PathJoinSubstitution, PythonExpression
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue
from launch_ros.substitutions import FindPackageShare


def generate_launch_description():
    config_file = LaunchConfiguration("config_file")
    detector_backend = LaunchConfiguration("detector_backend")
    pnp_correction_enabled = LaunchConfiguration("pnp_correction_enabled")
    launch_monitor = LaunchConfiguration("launch_monitor")
    monitor_image_topic = LaunchConfiguration("monitor_image_topic")
    monitor_camera_info_topic = LaunchConfiguration("monitor_camera_info_topic")
    monitor_window_name = LaunchConfiguration("monitor_window_name")
    monitor_pointcloud_analysis = LaunchConfiguration("monitor_pointcloud_analysis")
    monitor_debug_grid = LaunchConfiguration("monitor_debug_grid")
    monitor_debug_grid_cols = LaunchConfiguration("monitor_debug_grid_cols")
    monitor_debug_grid_rows = LaunchConfiguration("monitor_debug_grid_rows")
    monitor_debug_grid_labels = LaunchConfiguration("monitor_debug_grid_labels")
    default_config_file = PathJoinSubstitution(
        [FindPackageShare("object_detector"), "config", "vision_picking.yaml"]
    )

    return LaunchDescription([
        DeclareLaunchArgument(
            "config_file",
            default_value=default_config_file,
            description="Vision picking detector YAML.",
        ),
        DeclareLaunchArgument(
            "detector_backend",
            default_value="python",
            description="Detector backend: python or pcl.",
        ),
        DeclareLaunchArgument(
            "pnp_correction_enabled",
            default_value="auto",
            description=(
                "Override image_assist.pnp_correction.enabled for the Python detector. "
                "Use true, false, or auto to keep the YAML value."
            ),
        ),
        DeclareLaunchArgument(
            "launch_monitor",
            default_value="true",
            description="Start the OpenCV RGB-D detector monitor window.",
        ),
        DeclareLaunchArgument(
            "monitor_image_topic",
            default_value="/camera/color/image_raw",
            description="Color image topic for the OpenCV monitor.",
        ),
        DeclareLaunchArgument(
            "monitor_camera_info_topic",
            default_value="/camera/color/camera_info",
            description="CameraInfo topic for projecting 3D detections onto the color image.",
        ),
        DeclareLaunchArgument(
            "monitor_window_name",
            default_value="RGB-D Box Detector",
            description="OpenCV monitor window title.",
        ),
        DeclareLaunchArgument(
            "monitor_pointcloud_analysis",
            default_value="false",
            description=(
                "Run legacy monitor-side pointcloud detection. false makes the monitor reuse detector "
                "pose/marker outputs instead of reprocessing PointCloud2."
            ),
        ),
        DeclareLaunchArgument(
            "monitor_debug_grid",
            default_value="false",
            description="Draw a dashed grid over the OpenCV monitor image for field debugging.",
        ),
        DeclareLaunchArgument(
            "monitor_debug_grid_cols",
            default_value="8",
            description="Number of monitor grid columns when monitor_debug_grid is true.",
        ),
        DeclareLaunchArgument(
            "monitor_debug_grid_rows",
            default_value="6",
            description="Number of monitor grid rows when monitor_debug_grid is true.",
        ),
        DeclareLaunchArgument(
            "monitor_debug_grid_labels",
            default_value="true",
            description="Draw col,row labels in each monitor grid cell.",
        ),
        Node(
            package="object_detector",
            executable="rgbd_box_detector",
            name="rgbd_box_detector",
            output="screen",
            condition=IfCondition(PythonExpression(["'", detector_backend, "' == 'python'"])),
            parameters=[
                {
                    "config_file": config_file,
                    "pnp_correction_enabled": pnp_correction_enabled,
                }
            ],
        ),
        Node(
            package="pcl_object_detector",
            executable="pcl_box_detector",
            name="pcl_box_detector",
            output="screen",
            condition=IfCondition(PythonExpression(["'", detector_backend, "' == 'pcl'"])),
            parameters=[{"config_file": config_file}],
        ),
        Node(
            package="object_detector",
            executable="rgbd_box_monitor",
            name="rgbd_box_monitor",
            output="screen",
            condition=IfCondition(launch_monitor),
            parameters=[
                {
                    "config_file": config_file,
                    "pnp_correction_enabled": pnp_correction_enabled,
                    "image_topic": monitor_image_topic,
                    "camera_info_topic": monitor_camera_info_topic,
                    "window_name": monitor_window_name,
                    "pointcloud_analysis_enabled": ParameterValue(
                        monitor_pointcloud_analysis,
                        value_type=bool,
                    ),
                    "debug_grid_enabled": ParameterValue(monitor_debug_grid, value_type=bool),
                    "debug_grid_cols": ParameterValue(monitor_debug_grid_cols, value_type=int),
                    "debug_grid_rows": ParameterValue(monitor_debug_grid_rows, value_type=int),
                    "debug_grid_labels_enabled": ParameterValue(monitor_debug_grid_labels, value_type=bool),
                }
            ],
        ),
    ])
