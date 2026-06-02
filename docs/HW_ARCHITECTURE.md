# 하드웨어 연결 구조

> 현재 작업 환경의 물리 연결 관계를 한 페이지로 정리한 문서.

## 한눈에 보기

```mermaid
flowchart LR
  subgraph Devices[현장 장비]
    UR5[UR5-cb3]
    Torque[OnRobot Torque Sensor]
    Sander[OnRobot Sander]
    Cam[Camera]
  end

  subgraph Controllers[중간 제어 장치]
    URCtrl[UR Controller]
    ORCtrl[OnRobot Controller]
    Jetson[Jetson Orin Nano]
  end

  Hub[Hub]

  subgraph Hosts[운영 PC 연결]
    COM1[COM1<br/>내 컴퓨터]
    COM2[COM2<br/>동료 1 컴퓨터]
    COM3[COM3<br/>동료 2 컴퓨터]
  end

  UR5 --> URCtrl --> Hub
  Torque --> ORCtrl --> Hub
  Sander --> ORCtrl
  Cam --> Jetson --> Hub

  Hub --> COM1
  Hub --> COM2
  Hub --> COM3
```

## 연결 해석

| 구간 | 의미 |
|------|------|
| `UR5-cb3 -> UR Controller -> Hub` | UR5 로봇은 UR 컨트롤러를 통해 Hub에 연결된다. |
| `OnRobot Torque Sensor -> OnRobot Controller -> Hub` | 토크 센서는 OnRobot 컨트롤러를 거쳐 Hub에 연결된다. |
| `OnRobot Sander -> OnRobot Controller -> Hub` | 샌더도 동일한 OnRobot 컨트롤러 경로를 사용한다. |
| `Camera -> Jetson Orin Nano -> Hub` | 카메라는 Jetson Orin Nano를 중간 장치로 사용해 Hub에 연결된다. |
| `Hub -> COM1 / COM2 / COM3` | Hub는 세 대의 PC에 각각 COM 포트로 노출된다. |

## 관련 데이터시트

| 장비 | 참조 문서 | 비고 |
|------|-----------|------|
| `OnRobot Torque Sensor` | [HEX-E/H QC 데이터시트](../refs/datasheet_hex.pdf) | HEX-E/H QC 6축 Force/Torque 센서 |
| `Camera` | [Eyes 데이터시트](../refs/datasheet_eyes.pdf) | Eyes 카메라/비전 시스템 |
| `OnRobot Sander` | [Sander 데이터시트](../refs/datasheet_sander.pdf) | Sander 엔드이펙터 |

## 포트 매핑

| 포트 | 연결 대상 |
|------|-----------|
| `COM1` | 내 컴퓨터 |
| `COM2` | 동료 1 컴퓨터 |
| `COM3` | 동료 2 컴퓨터 |

## 비고

- 이 문서는 현재 확인된 **물리 연결 토폴로지**만 다룬다.
- 전원, 네트워크, 프로토콜, 드라이버 계층 정보는 필요 시 별도 문서로 분리하는 것이 좋다.
