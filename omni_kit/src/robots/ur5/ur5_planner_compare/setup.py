from setuptools import setup
from glob import glob

package_name = "ur5_planner_compare"

setup(
    name=package_name,
    version="0.1.0",
    packages=[package_name],
    data_files=[
        ("share/ament_index/resource_index/packages", [f"resource/{package_name}"]),
        (f"share/{package_name}", ["package.xml"]),
        (f"share/{package_name}/launch", glob("launch/*.launch.py")),
    ],
    install_requires=["setuptools"],
    zip_safe=True,
    maintainer="dolong014",
    maintainer_email="dolong014@gmail.com",
    description="Pilz PTP vs OMPL 경로 비교 시각화 — PPT 발표용 데모",
    license="Proprietary",
    entry_points={
        "console_scripts": [
            "compare_node = ur5_planner_compare.compare_node:main",
        ],
    },
)
