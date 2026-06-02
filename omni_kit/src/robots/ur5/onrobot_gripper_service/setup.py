from glob import glob

from setuptools import find_packages, setup

package_name = "onrobot_gripper_service"

setup(
    name=package_name,
    version="0.0.0",
    packages=find_packages(exclude=["test"]),
    data_files=[
        ("share/ament_index/resource_index/packages", ["resource/" + package_name]),
        ("share/" + package_name, ["package.xml"]),
        ("share/" + package_name + "/launch", glob("launch/*.launch.py")),
        ("share/" + package_name + "/config", glob("config/*.yaml")),
    ],
    install_requires=["setuptools"],
    zip_safe=True,
    maintainer="손동완",
    maintainer_email="dolong014@gmail.com",
    description="SetGripper.srv ↔ OnRobot FG topic bridge",
    license="Apache-2.0",
    tests_require=["pytest"],
    entry_points={
        "console_scripts": [
            "gripper_service_node = onrobot_gripper_service.gripper_service_node:main",
        ],
    },
)
