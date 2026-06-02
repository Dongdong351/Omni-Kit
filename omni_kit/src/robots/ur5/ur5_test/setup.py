import os
from glob import glob

from setuptools import find_packages, setup

package_name = "ur5_test"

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
    description="UR5 raw command test (ur_rtde RTDE vs URScript topic) — latency benchmarks.",
    license="TODO: License declaration",
    extras_require={
        "test": ["pytest"],
    },
    entry_points={
        "console_scripts": [
            "rtde_runner = ur5_test.rtde_runner:main",
            "urscript_runner = ur5_test.urscript_runner:main",
        ],
    },
)
