from setuptools import find_packages, setup

package_name = 'audio_gateway'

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
    description=(
        'Sustained-listening mic gateway: parecord chunked stream + '
        'Silero VAD endpoint detection → /audio/utterance (stt_node API).'
    ),
    license='TODO: License declaration',
    extras_require={
        'test': [
            'pytest',
        ],
    },
    entry_points={
        'console_scripts': [
            'audio_gateway = audio_gateway.audio_gateway_node:main',
        ],
    },
)
