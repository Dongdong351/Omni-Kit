import os
from glob import glob

from setuptools import find_packages, setup

package_name = 'ur5_ext_control'

setup(
    name=package_name,
    version='0.0.0',
    packages=find_packages(exclude=['test']),
    data_files=[
        ('share/ament_index/resource_index/packages',
            ['resource/' + package_name]),
        ('share/' + package_name, ['package.xml']),
        (os.path.join('share', package_name, 'launch'),
            glob('launch/*.launch.py')),
        (os.path.join('share', package_name, 'config'),
            glob('config/*.yaml')),
    ],
    install_requires=['setuptools'],
    zip_safe=True,
    maintainer='손동완',
    maintainer_email='dolong014@gmail.com',
    description='UR5 External Control + MoveIt2 Pilz (PTP/LIN) action server.',
    license='TODO: License declaration',
    extras_require={
        'test': [
            'pytest',
        ],
    },
    entry_points={
        'console_scripts': [
            'ext_control_node = ur5_ext_control.node:main',
        ],
    },
)
