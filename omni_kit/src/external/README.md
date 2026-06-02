# external/ — 외부 ROS2 패키지 묶음

이 디렉토리는 외부 ROS2 패키지(UR 드라이버, OnRobot, ros2_control 등)를 vcs import로 받아 빌드에 포함하는 위치다. 디렉토리 자체는 git에 추적되지만, 안의 외부 패키지들은 `.gitignore`로 제외 — 각자 vcs import로 받음.

## 받기

```bash
cd omni_kit
vcs import src/external < dependencies.repos
bash ../scripts/setup/post_vcs_import.sh    # ← T-06 패치 (OnRobot URCap 공존)
rosdep update
rosdep install --from-paths src --ignore-src -r -y
colcon build --symlink-install
```

`post_vcs_import.sh`는 UR Driver RTDE recipe에서 OnRobot URCap과 충돌하는 두 줄을
제거한다. 상세: [`../../../scripts/setup/README.md`](../../../scripts/setup/README.md).

(`vcs` 명령은 `python3-vcstool`. 없으면 `sudo apt install python3-vcstool`)

## 새 외부 패키지 추가

`omni_kit/dependencies.repos`에 항목 추가 + MR. 상세는 [`../../../CONTRIBUTING.md`](../../../CONTRIBUTING.md) §6.

## 빈 디렉토리 보존

이 README가 디렉토리를 git에 보존하는 역할. 실제 외부 패키지는 `vcs import` 후 옆에 생김.
