from setuptools import find_packages, setup
import os
from glob import glob

package_name = "ur5_waypoint_controller"

setup(
    name=package_name,
    version="0.1.0",
    packages=find_packages(exclude=["test"]),
    data_files=[
        ("share/ament_index/resource_index/packages", [f"resource/{package_name}"]),
        (f"share/{package_name}", ["package.xml"]),
        (f"share/{package_name}/launch", glob("launch/*.py")),
        (f"share/{package_name}/config", glob("config/*.yaml")),
    ],
    install_requires=["setuptools"],
    zip_safe=True,
    maintainer="sf",
    maintainer_email="dolong014@gmail.com",
    description="UR5 CB3 waypoint 왕복 이동 컨트롤러",
    license="Apache-2.0",
    tests_require=["pytest"],
    entry_points={
        "console_scripts": [
            "slot_runner = ur5_waypoint_controller.slot_runner:main",
            "capture_slot = ur5_waypoint_controller.capture_slot:main",
        ],
    },
)
