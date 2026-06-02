import os
from glob import glob
from setuptools import find_packages, setup

package_name = "realsense_bringup"

setup(
    name=package_name,
    version="0.0.0",
    packages=find_packages(exclude=["test"]),
    data_files=[
        ("share/ament_index/resource_index/packages", ["resource/" + package_name]),
        ("share/" + package_name, ["package.xml"]),
        (os.path.join("share", package_name, "launch"), glob(os.path.join("launch", "*.launch.py"))),
        (os.path.join("share", package_name, "config"), glob(os.path.join("config", "*"))),
    ],
    install_requires=["setuptools", "numpy", "PyYAML"],
    zip_safe=True,
    maintainer="ssafy",
    maintainer_email="jjy092801@naver.com",
    description="RealSense D415 DDS adapter bring-up and client ROS2 bridge package",
    license="TODO: License declaration",
    extras_require={
        "test": [
            "pytest",
        ],
    },
    entry_points={
        "console_scripts": [
            "rs_dds_adapter_supervisor = realsense_bringup.rs_dds_adapter_supervisor:main",
            "rs_server_supervisor = realsense_bringup.rs_server_supervisor:main",
            "rs_client_bridge = realsense_bringup.rs_client_bridge:main",
            "verify_dds_device = realsense_bringup.verify_dds_device:main",
            "verify_dds_stream_rate = realsense_bringup.verify_dds_stream_rate:main",
            "verify_network_device = realsense_bringup.verify_network_device:main",
            "monitor_image_streams = realsense_bringup.monitor_image_streams:main",
        ],
    },
)
