import os
from glob import glob

from setuptools import find_packages, setup

package_name = "ur5_rtde_control"

setup(
    name=package_name,
    version="0.0.1",
    packages=find_packages(exclude=["test"]),
    data_files=[
        ("share/ament_index/resource_index/packages",
            ["resource/" + package_name]),
        ("share/" + package_name, ["package.xml"]),
        (os.path.join("share", package_name, "launch"),
            glob("launch/*.launch.py")),
        (os.path.join("share", package_name, "config"),
            glob("config/*.yaml")),
    ],
    install_requires=["setuptools"],
    zip_safe=True,
    maintainer="dolong014",
    maintainer_email="dolong014@gmail.com",
    description="UR5 슬롯 픽플레이스 (ur_rtde 기반).",
    license="TODO: License declaration",
    extras_require={
        "test": ["pytest"],
    },
    entry_points={
        "console_scripts": [
            "slot_runner = ur5_rtde_control.slot_runner:main",
        ],
    },
)
