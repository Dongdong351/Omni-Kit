import os
from glob import glob

from setuptools import find_packages, setup

package_name = 'web_bridge'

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
    description='ROS2 ↔ MQTT bridge for omnikit web ↔ robot integration (§13 schema).',
    license='TODO: License declaration',
    extras_require={
        'test': [
            'pytest',
        ],
    },
    entry_points={
        'console_scripts': [
            'web_bridge_node = web_bridge.node:main',
        ],
    },
)
