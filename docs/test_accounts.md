# Omni-Kit 테스트 계정 및 Seed 데이터

> EC2 운영 서버 기준 (k14s303.p.ssafy.io)  
> Seed 적용일: 2026-05-15

---

## 1. 로그인 정보

로그인 필드: **siteCode + employeeNumber + password**

| 권한 | siteCode | 사번 (employeeNumber) | 비밀번호 | 상태 |
|------|----------|-----------------------|---------|------|
| admin | `FACTORY01` | `0001` | `FACTORY01` | ACTIVE |
| manager | `FACTORY01` | `0002` | `manager1234` | ACTIVE |
| operator | `FACTORY01` | `0003` | `operator1234` | ACTIVE |
| operator | `FACTORY01` | `0004` | `operator1234` | INACTIVE (비활성 테스트용) |

---

## 2. 사이트 / 그룹

| ID | 이름 | 설명 |
|----|------|------|
| site\_id=1 | 테스트 공장 (FACTORY01) | 단일 사이트 |
| group\_id=1 | UR5 운용팀 | admin, manager(0002), operator(0003) 소속 |
| group\_id=2 | 검사팀 | manager(0002) 소속 |

---

## 3. 로봇

| robot\_id | name | mqtt\_topic | 모델 | 그리퍼 | 비고 |
|-----------|------|------------|------|--------|------|
| 1 | ur5\_main | `omnikit/ur5_main` | UR5e | OnRobot 2FG7 부착 | 실 MQTT 연결 대상 |
| 2 | ur3\_sub | (없음) | UR3e | 없음 | SIM 로봇 (serial: SIM-UR3-001) |

---

## 4. 레시피

| recipe\_id | 이름 | 상태 | smartskill | 스텝 수 |
|------------|------|------|-----------|---------|
| 1 | Pick & Place A→B | PUBLISHED | true (빠른실행 노출) | 6 |
| 2 | 검사 루틴 | DRAFT | false | 3 |
| 3 | 구형 배치 루틴 | ARCHIVED | false | 0 |

### 레시피 1 스텝 순서

| 순서 | 스텝 | 타입 | 웨이포인트 |
|------|------|------|-----------|
| 1 | 홈으로 이동 | MOVEJ | HOME |
| 2 | 피킹 위치 접근 | MOVEL | PICK\_A |
| 3 | 그리퍼 닫기 | GRIPPER close | — |
| 4 | 안전 높이 복귀 | MOVEL | SAFE\_Z |
| 5 | 배치 위치 접근 | MOVEL | PLACE\_B |
| 6 | 그리퍼 열기 | GRIPPER open | — |

---

## 5. 웨이포인트

| waypoint\_id | name | X (mm) | Y (mm) | Z (mm) |
|--------------|------|--------|--------|--------|
| 1 | HOME | 0 | 0 | 500 |
| 2 | PICK\_A | 300 | −150 | 120 |
| 3 | PLACE\_B | −200 | 300 | 120 |
| 4 | INSPECT | 0 | 250 | 300 |
| 5 | SAFE\_Z | 0 | 0 | 400 |

---

## 6. 디바이스

| 이름 | 타입 | 상태 | 소유자 |
|------|------|------|--------|
| 관리자 PC | PC | APPROVED | admin(0001) |
| 매니저 모바일 | MOBILE | PENDING | manager(0002) |
| 오퍼레이터 PC | PC | PENDING | operator(0003) |

---

## 7. 로봇-레시피 할당

| robot\_recipe\_id | 로봇 | 레시피 | 할당자 |
|-------------------|------|--------|--------|
| 1 | ur5\_main | Pick & Place A→B | admin |
| 2 | ur5\_main | 검사 루틴 | manager |
| 3 | ur3\_sub | Pick & Place A→B | admin |

---

## 8. 알림

| alert\_id | 타입 | severity | 제목 | 수신자 |
|-----------|------|----------|------|--------|
| 10 | EXECUTION\_FAILED | ERROR | JOB 실행 실패 | operator(0003) |
| 11 | ANNOUNCEMENT | INFO | 시스템 점검 안내 | manager(0002), operator(0003) |
