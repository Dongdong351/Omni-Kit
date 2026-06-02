# scripts/setup/ — 셋업 단계 스크립트

`vcs import` 직후 외부 ROS2 패키지에 우리 환경 특화 패치를 적용하는 스크립트 모음.

## post_vcs_import.sh

UR ROS2 Driver의 RTDE input recipe에서 두 줄을 제거한다:

- `tool_digital_output_mask`
- `tool_digital_output`

### 왜?

PolyScope에 설치된 OnRobot URCap이 tool flange의 digital output 핀을 점유한다.
ROS2 측 RTDE input recipe가 동일 핀을 등록하면 양쪽이 같은 IO 자원에 접근해
PolyScope가 보호 정지(protective stop)를 걸어버린다.

그리퍼 메인 통신은 Modbus TCP 직접 사용이며 URCap은 안전 메타데이터/백업 역할이라,
ROS2 RTDE 측이 양보(두 줄 제거)하는 게 맞다.

### 언제 실행?

`vcs import src/external < dependencies.repos` 직후, `colcon build` 전.
빌드 절차는 `omni_kit/src/README.md` "외부 ROS2 의존성" 섹션 참조.

### Idempotent

두 줄이 이미 제거된 상태에서 재실행해도 에러 없이 통과한다.
recipe 파일이 없으면(아직 vcs import 안 한 상태) 가이드 메시지 출력 후 exit 1.
