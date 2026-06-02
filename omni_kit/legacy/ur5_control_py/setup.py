from setuptools import find_packages, setup

package_name = 'ur5_control_py'

setup(
    name=package_name,
    version='0.0.0',
    packages=find_packages(exclude=['test']),
    data_files=[
        ('share/ament_index/resource_index/packages',
            ['resource/' + package_name]),
        ('share/' + package_name, ['package.xml']),
    ],
    install_requires=['setuptools'],
    zip_safe=True,
    maintainer='ssafy',
    maintainer_email='jjy092801@naver.com',
    description='TODO: Package description',
    license='TODO: License declaration',
    extras_require={
        'test': [
            'pytest',
        ],
    },
    entry_points={
        'console_scripts': [
            'joint_reader = ur5_control_py.joint_reader:main',
            'dashboard_client = ur5_control_py.dashboard_client:main',
            'trajectory_sender = ur5_control_py.trajectory_sender:main',
        ],
    },
)
