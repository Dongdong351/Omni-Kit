
## 시나리오 3 (v9)

> [!note] 점검사항
> 1. Controller_IP 확인하기
> 2. 최초 1회 Play 버튼 누르기
> 3. 지그 위치 고정하기
> 4. 블라인드 끝까지 내리기

초기 세팅)
1. 2*2 형태 Right Zig 위에 검정색 블럭 2개가 각각 하나의 공간에 픽스
2. 2*2 형태 Left Zig 위에 검정색 블럭 1개가 하나의 공간에 픽스
3. 발표 앞부분에서 A 좌표와 B 좌표를 STT 기반으로 티칭점과 pick&place 프로그램을 저장해 A에서 Pick, B에서 Place 하는 것을 반복한 시연 영상을 틀어준 이후 상황
4. AI Agent wake-up + "빠른 모드" 선택 완료

시연 시나리오
### 웹 시연 시나리오 추가
1. 시뮬레이터
2. LLM 채팅 로그
3.
4. (별도)estop

### 장애물 처리
2. (시연 환경) Right Zig 바깥에 장애물(정상 범위 바깥) 블럭 하나를 던져두기

4-1. AI Agent가 vision detection topic monitoring 중 정상 범위 바깥 블럭 자동 감지
4-2. AI Agent (자율 발화): "정상 범위 바깥에 검정색 블럭 1개가 보여요. 작업 영역 바깥으로 치울까요, 아니면 비어있는 슬롯 위에 정리할까요? (다른 방법으로 지시해도 됩니다)"
4-3. RGB-D Box(추후 Object로 바꿀 예정) Detector GUI 창이 자동 popup

5. 사용자: "정상 범위 바깥에 있는 검정색 블럭을 1번 블럭 위에 올려줘."
=> AI Agent: "정상 범위 바깥의 블럭을 1번 블럭 위에 올릴게요." → select_vision_block(label="outside") + run_program("stack_outside_on_1") → 정상 범위 바깥의 블럭을 1번 블럭 위로 올림 → 홈 복귀
=> AI Agent: "작업 완료."

6. ~~사용자: "이제 1번 블럭을 4번 블럭 위치로 옮기는 프로그램 만들어줘."~~

7. 사용자: "1번 반복해줘."

8. AI Agent (confirm_with_user + run_program tool): "stack_1to4를 1번 실행할게요. 진행할까요?" → 사용자: "응" → 실행 → 홈 복귀 → AI Agent: "작업 끝났어요."

### 비전 기반 티칭
5. 사용자: "1번 블럭 위치를 작업 시작점, 4번 블럭 위치를 작업 끝점으로 저장해줘."
=> AI Agent (save_waypoint tool × 2): save_waypoint(name="O", source="vision:block_1") + save_waypoint(name="P", source="X")
=> AI Agent: "작업 시작점을 좌표 O, 작업 끝점을 좌표 P로 저장 완료."

6. 사용자: "좌표 O에서 pick, 좌표 P에서 place 하는 프로그램을 vision_program으로 저장해줘."
=> AI Agent (save_program tool): save_program(name="vision_program", source="O", target="P", motion="pick_place", ...)
=> AI Agent: "vision_program 저장 완료."

16. 사용자: "프로그램 vision_program을 1번 실행해줘."
=> AI Agent (confirm_with_user + run_program tool): "vision_program을 1번 실행할게요. 진행할까요?" → 사용자: "응" → 실행 → 홈 복귀 → AI Agent: "작업 끝났어요."

17. 사용자: "수고했어. 이번 세션에 너가 어떤 일을 했지?"
=> AI Agent: "이번 세션 작업 요약입니다.
    1. A 좌표에서 B 좌표로 pick & place 실행
    2. 정상 범위 바깥 블럭을 1번 블럭 위로 정리
    3. stack_1to4 프로그램 저장 + 1번 실행 (1번 → 4번 stack)
    4. 좌표 O, P 저장 + vision_program 저장 + 1번 실행
    수고하셨습니다."
