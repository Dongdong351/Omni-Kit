from setuptools import find_packages, setup

package_name = 'tm30s_control_py'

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
    entry_points={  # '<명령어이름> = <패키지명>.<모듈명>:<함수명>'
        'console_scripts': [
            'joint_reader = tm30s_control_py.joint_reader:main',
            'trajectory_sender = tm30s_control_py.trajectory_sender:main',
        ],
    },
)
