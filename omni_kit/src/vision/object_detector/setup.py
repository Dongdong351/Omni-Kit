import os
from glob import glob

from setuptools import find_packages, setup


package_name = "object_detector"

setup(
    name=package_name,
    version="0.1.0",
    packages=find_packages(exclude=["test"]),
    data_files=[
        ("share/ament_index/resource_index/packages", [f"resource/{package_name}"]),
        (f"share/{package_name}", ["package.xml"]),
        (os.path.join("share", package_name, "config"), glob(os.path.join("config", "*.yaml"))),
        (os.path.join("share", package_name, "launch"), glob(os.path.join("launch", "*.launch.py"))),
    ],
    install_requires=["setuptools", "PyYAML"],
    zip_safe=True,
    maintainer="ssafy",
    maintainer_email="jjy092801@naver.com",
    description="Vision object detection and wrist-mounted RealSense hand-eye calibration tools.",
    license="TODO: License declaration",
    extras_require={"test": ["pytest"]},
    entry_points={
        "console_scripts": [
            "capture_hand_eye_sample = object_detector.capture_hand_eye_sample:main",
            "capture_hand_eye_samples_interactive = object_detector.capture_hand_eye_samples_interactive:main",
            "debug_checkerboard_detection = object_detector.debug_checkerboard_detection:main",
            "rgbd_box_detector = object_detector.rgbd_box_detector:main",
            "rgbd_box_metrics = object_detector.rgbd_box_metrics:main",
            "rgbd_box_monitor = object_detector.rgbd_box_monitor:main",
            "solve_hand_eye_calibration = object_detector.solve_hand_eye_calibration:main",
            "publish_hand_eye_tf = object_detector.publish_hand_eye_tf:main",
            "verify_hand_eye_tf = object_detector.verify_hand_eye_tf:main",
        ],
    },
)
