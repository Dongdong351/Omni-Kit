from setuptools import find_packages, setup

package_name = 'llm_agent'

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
    description='Claude Sonnet 4.5 (via SSAFY GMS) tool-use agent for voice_robot',
    license='TODO: License declaration',
    extras_require={
        'test': [
            'pytest',
        ],
    },
    entry_points={
        'console_scripts': [
            'llm_agent_node = llm_agent.llm_agent_node:main',
            'llm_agent_smoke = llm_agent.gms_client:smoke_test',
        ],
    },
)
