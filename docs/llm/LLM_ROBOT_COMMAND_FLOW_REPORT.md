# LLM Robot Command Flow Report

작성일: 2026-05-19

## 목적

이 문서는 현재 음성 LLM(Large Language Model, 대규모 언어 모델) agent가 사용자 발화를 실제 로봇 명령으로 바꾸는 체계를 코드 기준으로 정리한다. 후속 작업인 "llm agent 명령 매핑 보정"에서는 이 문서를 기준으로 시스템 프롬프트, tool schema(tool schema, LLM에 노출하는 함수 명세), tool client(tool client, 도구 호출을 실제 ROS2 호출로 바꾸는 어댑터)를 수정한다.

## 결론 요약

- 현재 LLM agent는 `/ur5_command` 토픽(topic, ROS2 메시지 채널)을 직접 발행하지 않는다. `/ur5_command`는 `ur5_waypoint_controller`의 legacy(legacy, 이전 방식) slot_runner 통합 경로로 남아 있다.
- 현재 주 경로는 `/voice/transcript` 입력 → GMS(GMS, SSAFY Anthropic API proxy) Messages API → Anthropic tool_use(tool_use, LLM 함수 호출 지시) → `RealToolClient` → ROS2 service/action(service/action, 요청-응답/장시간 작업 인터페이스) 호출이다.
- 실제 모션은 대부분 `ur5_ext_control`의 `/ur5/ext/*` service와 `/ur5/move_to_pose` action에서 수행된다. 그리퍼는 `/ur5/set_gripper` service를 거쳐 OnRobot topic으로 변환된다.
- 정지 계열 발화는 LLM을 우회한다. `llm_agent_node`가 stop keyword(stop keyword, 정지 키워드)를 감지하면 즉시 `emergency_stop(graceful=false)`를 dispatch한다.
- 일부 prompt(prompt, LLM 지시문)에는 현재 tool list에 없는 이름(`confirm_with_options`, `session_summary`)과 runtime(runtime, 실행 시점) 강제 로직이 없는 규칙(AUTO-OFF FREEDRIVE)이 섞여 있다. 보정 작업의 우선 후보다.

## 전체 데이터 흐름

```text
audio_gateway / stt_node
  -> /voice/transcript (voice_robot_interfaces/Utterance)
  -> llm_agent_node
     -> persona 선택 또는 stop keyword 우회
     -> GmsClient.messages_create(...)
     -> LLM tool_use blocks
     -> RealToolClient.dispatch(...)
        -> /ur5/ext/* service
        -> /ur5/move_to_pose action
        -> /ur5/set_gripper service
        -> /vision/select_pick_pose service
     -> /tts/text, /llm/conversation
```

관련 파일:

- `omni_kit/src/voice/stt_node/stt_node/stt_node.py`
- `omni_kit/src/voice/llm_agent/llm_agent/llm_agent_node.py`
- `omni_kit/src/voice/llm_agent/llm_agent/gms_client.py`
- `omni_kit/src/voice/llm_agent/llm_agent/system_prompt.py`
- `omni_kit/src/voice/llm_agent/llm_agent/tool_schemas.py`
- `omni_kit/src/voice/llm_agent/llm_agent/tool_clients.py`
- `omni_kit/src/robots/ur5/ur5_ext_control/ur5_ext_control/node.py`
- `omni_kit/src/robots/ur5/onrobot_gripper_service/onrobot_gripper_service/gripper_service_node.py`

## 입력 계층

`stt_node`는 `/audio/utterance`의 PCM(PCM, 원시 오디오 샘플) 데이터를 faster-whisper(faster-whisper, 음성 인식 모델 런타임)로 변환하고 `/voice/transcript`에 `Utterance` 메시지를 발행한다. LLM agent는 이 topic을 구독한다.

`llm_agent_node`는 transcript를 받으면 먼저 사용자 대화 로그를 `/llm/conversation`으로 발행한다. 그 다음 세 가지 분기를 적용한다.

1. confirm(confirm, 사용자 확인) 대기 중이면 새 LLM turn(turn, 대화 처리 단위)을 시작하지 않고 `confirm_q`로 전달한다.
2. persona(persona, 빠른/안정 모드)가 아직 정해지지 않았으면 첫 발화를 모드 선택 응답으로만 처리한다.
3. stop keyword가 있으면 LLM 호출 없이 `emergency_stop` tool을 직접 dispatch한다.

일반 명령은 worker thread(worker thread, 별도 작업 스레드)에 넣고 `_run_llm_turn()`에서 처리한다.

## LLM 호출 계층

`GmsClient`는 Anthropic Messages API(Messages API, 대화형 LLM 호출 API)를 SSAFY GMS proxy로 호출한다. 기본 model(model, LLM 모델 이름)은 `claude-sonnet-4-5-20250929`이고, API key(API key, 인증 키)는 `GMS_KEY` 환경변수만 사용한다.

각 turn 시작 시 `llm_agent_node`는 다음 정보를 system prompt(system prompt, LLM 최상위 지시문)에 주입한다.

- `list_waypoints` 결과
- agent 메모리의 waypoint alias(alias, 짧은 별칭)와 subjob(subjob, 하위 작업) 정의
- `/vision/pick_poses` 최신 선택 상태
- 비정상 블럭 감지 context(context, 현재 판단에 필요한 배경 정보)
- interaction mode(interaction mode, 확인 생략 정책)와 persona mode

LLM 응답이 `stop_reason='tool_use'`이면 `llm_agent_node`는 tool_use block을 모두 실행하고, 결과를 `tool_result`로 다시 LLM에 넣는다. 이 loop(loop, 반복 처리)는 `max_tool_turns`로 제한된다. 최종 사용자 발화는 `speak` tool을 통해 `/tts/text`로 나가야 한다.

## 도구 정의와 실제 호출 매핑

현재 tool schema는 `tool_schemas.py`의 `_TOOLS`에 정의되고, 실제 호출은 `tool_clients.py`의 같은 이름 method(method, 클래스 함수)로 매핑된다. LLM이 만드는 것은 ROS2 명령이 아니라 Anthropic `tool_use` block(`tool_use` block, LLM이 호출할 도구 이름과 JSON 인자를 담은 응답 조각)이다. `llm_agent_node`는 이 block의 `name`을 `dispatch()`에 넘기고, `dispatch()`는 `RealToolClient.<name>()` method를 그대로 호출한다.

중요한 점은 runtime(runtime, 실행 시점 코드)이 사용자 의도를 다시 해석하지 않는다는 것이다. 예외는 stop keyword 우회, `confirm_with_user` 응답 routing, `move_to_waypoint` 일부 alias(alias, 별칭) 정규화, `move_to_waypoint` 성공 후 abnormal scan window(abnormal scan window, 비정상 블럭 감지 시간창) 개방 정도다. 따라서 LLM이 "유효하지만 의도와 다른 tool"을 고르면 ROS2 계층은 그 tool을 정상 명령으로 보고 실행한다.

```text
사용자 발화
  -> LLM tool_use(name, input)
  -> llm_agent_node._dispatch_tool(name, input)
  -> tool_clients.dispatch(client, name, input)
  -> RealToolClient.<name>(input)
  -> ROS2 service/action 또는 내부 state 변경
```

### 실제 매핑 표

아래 `의도 판정 기준`은 runtime if/else(runtime if/else, 실행 시점 조건 분기)가 아니라 `tool_schemas.py`와 `system_prompt.py`에 실제로 명시된 tool description(tool description, 도구 설명) 또는 prompt(prompt, LLM 지시문) 원문 발췌다.

| 사용자 의도                             | LLM tool                              | 실제 ROS2 호출                                          | 수신 계층                                      | 의도 판정 기준                                                                                                                                                                                                                                                                                           |
| ---------------------------------- | ------------------------------------- | --------------------------------------------------- | ------------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 복구, 준비                             | `recover`                             | `/ur5/ext/recover` (`std_srvs/Trigger`)             | `ur5_ext_control`                          | `사용자가 '준비해' / '복구해' / '다시 시작해' 등 발화 시 호출.`                                                                                                                                                                                                                                                         |
| 즉시 정지                              | `emergency_stop`                      | `/ur5/ext/emergency_stop` (`EmergencyStop`)         | `ur5_ext_control`                          | `사용자가 '멈춰'/'정지'/'스톱'은 false, '부드럽게 멈춰'는 true.`                                                                                                                                                                                                                                                     |
| freedrive 켜기/끄기                    | `set_freedrive`                       | `/ur5/ext/set_freedrive` (`SetFreedrive`)           | `ur5_ext_control`                          | `Enable/disable freedrive mode via /ur5/ext/set_freedrive. enable=true 박으면 사람이 손으로 robot을 직접 이동 가능.`                                                                                                                                                                                               |
| 현재 TCP 저장                          | `save_waypoint`                       | `/ur5/ext/save_waypoint` (`SaveWaypoint`)           | `ur5_ext_control`                          | `사용자가 freedrive로 박은 자세를 yaml에 저장. '거기가 A 좌표야' / '여기를 home으로 저장해줘' 같은 발화에 매핑.`                                                                                                                                                                                                                      |
| **vision 좌표 또는 기존 waypoint 복사 저장** | `save_waypoint`                       | `/ur5/ext/save_waypoint` (`SaveWaypoint`)           | `ur5_ext_control`                          | `source='vision:block_1' saves that label's center_m position from /vision/pick_poses with the detection pick_pose orientation and no saved joints.`<br>`source='waypoint:X' copies waypoint X under the new name.`<br>`'1번 블럭 위치를 O로 저장'이면 save_waypoint(name='O', source='vision:block_1')를 사용.` |
| joint 값으로 waypoint 저장              | `save_waypoint_from_joints`           | `/ur5/ext/save_waypoint_from_joints`                | `ur5_ext_control`                          | `사용자 'joint값 (0,-90,90,-90,-90,0)으로 home 저장해줘' / 'J1=0, J2=-90, ..., J6=0으로 박은 자세를 home으로' 같은 발화에 매핑.`                                                                                                                                                                                             |
| waypoint 목록                        | `list_waypoints`                      | `/ur5/ext/list_waypoints`                           | `ur5_ext_control`                          | `사용자가 '어디로 갈 수 있어?' / '저장된 위치 보여줘' 등 발화 시 호출.`                                                                                                                                                                                                                                                     |
| waypoint 이동                        | `move_to_waypoint`                    | `/ur5/ext/move_to_waypoint`                         | `ur5_ext_control`                          | `Use this when the user just wants to position the arm (visual verification / measurement).`<br>`사용자가 'right_zig' 또는 '오른쪽 지그'로 말하면 registered waypoint name 'right_jig'를 사용.`                                                                                                                      |
| frame-explicit pose 이동             | `move_to_pose`                        | `/ur5/move_to_pose` action(action, 장시간 목표 실행 인터페이스) | `ur5_ext_control`                          | `사용자 'tool 프레임 기준 z 50mm로 LIN 이동해줘' / 'base 프레임 기준 x 100, y 0, z 0으로 PTP 해줘' 같이 frame과 좌표·모션 타입이 명시된 발화에 매핑.`                                                                                                                                                                                      |
| 짧은 tool-frame 상대 이동                | `relative_move`                       | `/ur5/move_to_pose` action                          | `ur5_ext_control`                          | `사용자 '위로 5cm' / '오른쪽 3cm' / '아래로 10cm' 발화에 매핑.`<br>`direction은 tool frame 기준 6 enum (up/down/left/right/forward/back).`                                                                                                                                                                            |
| pick-and-place 단축 실행               | `pick_and_place`                      | `/ur5/ext/save_program` 후 `/ur5/ext/run_program`    | `ur5_ext_control`                          | ``Pick the object at `source` waypoint and place it at `target` waypoint.``<br>`"A에서 B로 옮겨줘"   → confirm_with_user → pick_and_place(source="A", target="B")`                                                                                                                                       |
| program 저장                         | `save_program`                        | `/ur5/ext/save_program`                             | `ur5_ext_control`                          | `사용자 'A에서 source해 B로 target하는 과정을 X로 저장해줘' / 'B에서 D로 옮기는 프로그램을 Q로 저장해' 발화에 매핑.`                                                                                                                                                                                                                    |
| program 실행                         | `run_program`                         | `/ur5/ext/run_program`                              | `ur5_ext_control`                          | `사용자 '<프로그램 이름> 실행해' / 'Q를 5번 반복해' 발화에 매핑.`                                                                                                                                                                                                                                                        |
| gripper 제어                         | `set_gripper`                         | `/ur5/set_gripper`                                  | `onrobot_gripper_service`                  | `action: 'close' (잡기) / 'open' (놓기) / 'stop' (즉시 정지).`<br>`"그리퍼 닫아 / 잡아"`<br>`"그리퍼 열어 / 놔"   → set_gripper(action="open", width_mm=70, force_n=40)`                                                                                                                                                |
| vision block 선택                    | `select_vision_block`                 | `/vision/select_pick_pose`                          | `object_detector` 또는 `pcl_object_detector` | `Use for utterances like '1번 블럭 선택해', 'block_2 선택', or '선택 해제'.`                                                                                                                                                                                                                                   |
| 사용자 확인                             | `confirm_with_user`                   | `/tts/text` 발화 + 다음 `/voice/transcript` 대기          | `llm_agent_node` 내부 queue                  | `Ask the user to confirm a motion-bearing action (move_to_waypoint, pick_and_place). Returns confirmed=true/false.`                                                                                                                                                                                |
| 사용자 질문                             | `ask_clarification`                   | ROS 호출 없음                                           | LLM turn 내부 marker(marker, 표식)             | `Used when the request is ambiguous, references an unknown slot (e.g. '9번' — out of 1~8 range), or uses pronouns ('그거', '저기').`                                                                                                                                                                    |
| TTS 출력                             | `speak`                               | `/tts/text` publish                                 | `tts_node`                                 | `Speak free-form Korean text via the TTS node. **REQUIRED** as the final tool call of every user-facing turn`                                                                                                                                                                                      |
| alias/subjob 저장                    | `set_waypoint_alias`, `define_subjob` | ROS 호출 없음                                           | `RealToolClient` 메모리                       | `사용자 'A를 1번으로 저장해줘' / 'A 좌표가 1번 위치야' 발화에 매핑.`<br>`'A에서 파지가 서브잡 1번이야' → kind='grasp', params={reference_waypoint:'A'}`                                                                                                                                                                              |
| subjob program 합성                  | `compose_program`                     | `/ur5/ext/compose_program`                          | 미구현 가능성 있음                                 | `사용자 '서브잡 1, 2, ..., 6번 종합해서 pickplace로 저장해줘' 발화에 매핑.`                                                                                                                                                                                                                                             |
| vision 보정                          | `correct_grasp_with_vision`           | `/vision/correct_grasp`                             | 미구현 가능성 있음                                 | `v4 sub-job 5 흐름 — '지금 그리퍼 위치와 B 좌표 비교해서 자동 보정' 발화에 매핑.`                                                                                                                                                                                                                                           |

### 오호출이 생기는 대표 경계 사례

아래 예시는 "사용자 의도와 다르게 LLM이 명령을 호출하는 문제"를 재현할 때 우선 확인할 항목이다.

| 사용자 발화 | 기대 해석 | 기대 tool sequence(expected tool sequence, 기대 도구 호출 순서) | 잘못된 호출 예 | 실제 위험 |
| --- | --- | --- | --- | --- |
| "A 좌표에서 B 좌표로 옮겨줘" | 저장된 A/B waypoint 사이를 즉시 1회 pick-and-place | `confirm_with_user` → `pick_and_place(source="A", target="B")` 또는 정책에 따라 `save_program` → `run_program` | `run_program(program_name="A_to_B")` | 사용자가 말한 A/B가 아니라 이미 저장된 `A_to_B` program을 실행할 수 있음 |
| "A에서 B로 옮기는 프로그램 X 저장해줘" | 실행이 아니라 program YAML 저장 | `confirm_with_user` → `save_program(name="X", source_waypoint="A", target_waypoint="B")` → `speak` | `pick_and_place(source="A", target="B")` | 사용자는 저장만 요청했는데 로봇이 실제 pick-and-place를 수행 |
| "X 5번 반복 실행해줘" | 저장된 program X 반복 실행 | `confirm_with_user` → `run_program(program_name="X", repeat_count=5)` | `pick_and_place(source="X", target="5")` 또는 `save_program(name="X")` | 반복 실행 의도와 무관한 waypoint 해석 또는 저장 동작 발생 |
| "1번 블럭을 4번 위치로 옮겨줘" | vision block 1을 선택하고 4번 위치에 place | `select_vision_block(label="block_1")` → `confirm_with_user` → `run_program(program_name="vision_program")` | `move_to_waypoint(name="1")` 또는 `run_program("vision_program")`만 호출 | block 선택 없이 stale selection을 사용하거나, 로봇 TCP만 1번 waypoint로 이동 |
| "1번 위치로 가" | 1번이 alias/waypoint인지 확인 후 이동 | alias가 CURRENT STATE에 있으면 `move_to_waypoint(name=<alias target>)`, 없으면 `ask_clarification` → `speak` | `select_vision_block(label="block_1")` | 사용자는 로봇 이동을 요청했는데 vision 선택만 수행 |
| "위로 5cm" | frame 미명시라 모호함 | `ask_clarification("base 기준인가요, tool 기준인가요?")` → `speak` | `relative_move(direction="up", distance_cm=5)` | `relative_move`는 tool +Z로 움직인다. 그리퍼 자세에 따라 사용자가 생각한 "위"와 반대가 될 수 있음 |
| "tool 기준 위로 50mm 이동" | tool frame 상대 이동. 방향 정의를 명확히 해야 함 | 현재 정책상 `move_to_pose(reference_frame="tool", position_mm={...})`를 쓰되 "위"의 tool 축을 prompt와 client가 일치시켜야 함 | `relative_move(direction="up")` | prompt 지식과 client 매핑이 충돌하면 아래로 접근하는 모션이 될 수 있음 |
| "base 기준 오른쪽 100mm로 movej" | base frame에서 오른쪽은 현재 prompt 기준 `y=-100`, PTP | `move_to_pose(reference_frame="base", position_mm={"x":0,"y":-100,"z":0}, motion_type="PTP")` | `move_to_pose(..., y=+100)` 또는 `motion_type="LIN"` | 좌우 반전 또는 모션 타입 불일치 |
| "joint값 0,-90,90,-90,-90,0으로 home 이동해줘" | 현재 schema로는 direct joint 이동이 없음 | `ask_clarification` 또는 "저장 후 home waypoint 이동" 정책을 명시 | `save_waypoint_from_joints(name="home", ...)`만 호출 | 로봇이 움직이지 않는데 사용자는 이동했다고 오해 |
| "그리퍼 디폴트로" | 직전 `save_program` 파라미터 질문에 대한 응답일 수 있음 | 직전 문맥이 program 저장이면 `save_program(..., grip_width_mm=37.5, release_width_mm=55.0)` | `set_gripper(action="close")` | 사용자는 기본 파라미터를 승인했는데 그리퍼가 닫힘 |
| "비전 프로그램 실행해" | 현재 선택된 `/vision/pick_pose`로 direct 실행 | `confirm_with_user` → `run_program(program_name="vision_program")` | 어느 block인지 되묻거나 `select_vision_block`을 임의 호출 | direct 실행 규칙과 충돌하거나 이전 선택을 덮어씀 |
| "비정상 블럭 치워줘" | CURRENT STATE의 abnormal label을 사용 | abnormal label이 1개면 `select_vision_block(label=<label>)` → `confirm_with_user` → `run_program("vision_program")`, 2개 이상이면 질문 | `run_program("vision_program")`만 호출 | 최신 abnormal label 대신 이전 vision selection으로 실행 |
| "수고했어, 어떤 일을 했지?" | 작업 요약 질문 | 현재 schema에는 `session_summary`가 없으므로 `speak`로 가능한 범위만 답하거나 tool 추가 필요 | `session_summary()` | prompt에는 있으나 schema/client에는 없어 호출 불가 |
| "두 가지 방법 중 첫 번째로 해줘" | 이전 분기 질문의 옵션 선택 | 현재 schema에는 `confirm_with_options`가 없으므로 일반 발화로 해석해 후속 tool 선택 | `confirm_with_options(...)` | prompt에는 있으나 schema/client에는 없어 호출 불가. 대안 tool로 잘못 우회 가능 |

### 매핑 보정 시 기준

- "실행"과 "저장"을 먼저 분리한다. "옮겨줘/실행해줘"는 모션이고, "프로그램으로 저장/좌표로 저장"은 YAML(YAML, 사람이 읽을 수 있는 설정 파일 형식) 생성이다.
- `run_program`은 사용자가 program 이름을 직접 말했거나, 직전 대화에서 저장 완료된 program을 지칭할 때만 쓴다. 단순 "A에서 B로 옮겨줘"를 예시 program 이름으로 바꿔 실행하지 않는다.
- `1번`은 최소 네 가지 의미가 있다: waypoint 이름, waypoint alias, vision `block_1`, subjob id. "블럭/위치/서브잡/옵션" 명사가 없으면 질문한다.
- frame 미명시 방향("위로 5cm")은 질문한다. frame이 명시되면 `relative_move`보다 `move_to_pose`로 통일하고, base/tool 자연어 방향 표를 하나로 정리한다.
- schema에 없는 `confirm_with_options`, `session_summary`는 prompt에서 제거하거나 실제 tool schema와 client를 추가한다. 문서 예시만 남기면 LLM이 없는 절차를 학습한다.
- `ask_clarification`은 marker라서 음성이 나가지 않는다. 질문을 고른 경우 항상 같은 turn에서 `speak(text=question)`까지 호출해야 한다.
- `confirm_with_user` 결과가 `confirmed=false`이면 다음 tool은 motion-bearing tool(motion-bearing tool, 실제 이동이나 위험 상태 변화를 일으키는 도구)이 아니어야 한다. 현재 runtime은 이 순서를 강제하지 않으므로 prompt/test에서 고정해야 한다.

## 실행 계층

### UR5 ext_control

`ur5_ext_control`은 실제 모션의 중심 노드다. 다음 interface(interface, 외부 연결 규약)를 노출한다.

- `/ur5/move_to_pose`: `MoveToPose` action. `base`, `tool`, `home` frame과 joint mode를 처리하고 PilzClient(PilzClient, MoveIt Pilz planner 호출 래퍼)로 PTP/PTP 또는 LIN 모션을 실행한다.
- `/ur5/ext/move_to_waypoint`: waypoint YAML 또는 직접 `PoseStamped`를 받아 PTP 이동한다.
- `/ur5/ext/save_program`: source/target waypoint로 pickplace template program을 YAML로 저장한다.
- `/ur5/ext/run_program`: 저장 program을 실행한다. source waypoint가 vision 예약 이름이면 최신 선택 vision pose를 runtime override(runtime override, 실행 시점 좌표 덮어쓰기)로 사용한다.
- `/ur5/ext/emergency_stop`: URScript `stopj`, MoveGroup cancel, dashboard stop을 동시에 사용한다.
- `/ur5/ext/recover`: dashboard unlock/play와 `robot_program_running` 전이를 확인해 motion_state를 복구한다.

`motion_state`가 `idle`이 아니면 주요 모션 service는 거부된다. workspace(workspace, 허용 작업 공간) 검사는 `ur5_ext_control`에서 최종 방어선으로 수행된다.

### OnRobot gripper

`onrobot_gripper_service`는 `/ur5/set_gripper` service를 받아 OnRobot driver topic으로 변환한다.

```text
SetGripper.srv
  -> FGCommand topic publish
  -> FGStatus polling
  -> SetGripper.Response(success, object_detected, message)
```

`close`와 `open` 모두 `FGCommand.GRIP`을 사용하고 target diameter(target diameter, 목표 그리퍼 폭)로 실제 동작을 구분한다. `force_n`은 2FG7 최대 힘 기준 percentage(percentage, 백분율)로 변환된다.

### Vision selection

`select_vision_block`은 `/vision/select_pick_pose` service를 호출한다. detector(detector, 감지 노드)는 label(label, 후보 이름)을 선택 상태로 표시하고, `/vision/pick_poses`와 `/vision/pick_pose`를 갱신한다. 이후 `run_program("vision_program")` 또는 source waypoint가 `vision`인 program은 ext_control에서 최신 선택 pose를 사용한다.

## `/ur5_command` 경로의 현재 위치

`docs/ur5_waypoint/stt_integration.md`에는 `/ur5_command` topic 기반 slot_runner 통합이 남아 있다. 이 경로는 STT가 `"15"`, `"m1"`, `"z"`, `"q"` 같은 문자열을 발행하고 `slot_runner`가 pick/place slot으로 해석하는 방식이다.

하지만 현재 `llm_agent/tool_clients.py`의 주석과 구현은 이 경로를 사용하지 않는다. LLM path는 service/action 기반 ext_control로 migration(migration, 이전 방식에서 새 방식으로 이전)되어 있다. 따라서 "LLM 명령 매핑 보정"의 기준은 `/ur5_command` 문자열이 아니라 `tool_schemas.py`와 `tool_clients.py`의 tool-to-service 매핑이어야 한다.

## 현재 보정 후보

1. Prompt에 존재하지만 tool schema에 없는 tool 이름이 있다.
   - `system_prompt.py`는 `confirm_with_options`, `session_summary`를 언급한다.
   - `tool_schemas.py`와 `tool_clients.py`에는 해당 tool이 없다.
   - LLM이 해당 이름을 실행 절차로 학습하면 실제 호출은 불가능하다.

2. AUTO-OFF FREEDRIVE는 prompt 규칙만 있고 runtime 보장이 없다.
   - `system_prompt.py`는 두 번째 `save_waypoint` 성공 후 `set_freedrive(false)`를 추가 호출하라고 지시한다.
   - `llm_agent_node._after_tool_result()`는 현재 abnormal scan window(abnormal scan window, 비정상 블럭 감지 시간창)만 처리한다.
   - LLM이 누락하면 freedrive가 계속 켜질 수 있다.

3. `MoveToPose.action`은 `joint_angles_deg` joint mode를 지원하지만 LLM `move_to_pose` schema에는 이 필드가 없다.
   - quickstart 문서는 "joint값으로 이동"을 `/ur5/move_to_pose` joint mode로 설명한다.
   - 현재 LLM tool은 joint 값으로 "저장"은 가능하지만, joint 값으로 "이동"은 schema상 표현할 수 없다.

4. 자연어 방향 매핑이 두 계층에서 혼재되어 있다.
   - `relative_move`는 tool frame enum(enum, 제한된 문자열 목록)을 내부 Vector3로 변환한다.
   - system prompt는 frame 미명시 "위로 5cm"를 ambiguous(ambiguous, 모호함)로 보고 질문하라고 한다.
   - 실제 시연 경로는 `move_to_pose` frame-explicit(frame-explicit, 기준 좌표계를 명시한) 발화로 통일하는 편이 안전하다.

5. `pick_and_place` shortcut(shortcut, 단축 경로)은 prompt의 save_program/run_program 분리 흐름과 별도다.
   - 단축 tool은 임시 program `_voice_pp_tmp`를 저장하고 바로 실행한다.
   - 반복 실행, 저장된 program 이름, gripper 파라미터 추적이 필요한 흐름은 `save_program` + `run_program`이 더 명확하다.

6. Prompt의 일부 scenario(scenario, 시연 절차) 문구가 "예시"와 "규칙"을 섞고 있다.
   - "strict 매칭 부재"라고 되어 있지만 COMMAND PATTERNS에는 구체 tool sequence가 길게 들어 있다.
   - 실제 사용자 의도와 맞지 않는 고정 program 이름(`A_to_B`, `stack_outside_on_1`, `vision_program`)을 과도하게 유도할 수 있다.

## 보정 방향 제안

- 먼저 tool inventory(tool inventory, 사용 가능한 도구 목록)를 기준으로 system prompt를 정리한다. 없는 tool 이름은 제거하거나 실제 schema/client를 추가한다.
- 실제 로봇을 움직이는 명령은 `move_to_waypoint`, `move_to_pose`, `run_program`, `pick_and_place`, `set_gripper(close)`, `set_freedrive(true)`로 분류하고 confirm 정책을 표 하나로 고정한다.
- `/ur5_command` slot_runner 경로는 legacy/parallel path(병렬로 남은 이전 경로)로 명시하고 LLM prompt에서는 제거한다.
- AUTO-OFF FREEDRIVE처럼 안전에 가까운 규칙은 prompt만 믿지 말고 `_after_tool_result()` 또는 tool client state로 보강한다.
- "joint값으로 이동"을 지원할지 결정한다. 지원한다면 `move_to_pose` schema에 `joint_angles_deg`를 추가하고 prompt에 저장/이동을 분리해 쓴다.
- **vision program 직접 실행은 "선택된 block 사용, 없으면 ext_control 실패" 정책을 유지하되, block 선택 발화와 program 실행 발화를 분리해서 설명한다**.

## 검증 관점

보정 후 최소 검증은 다음 단위로 나누는 것이 좋다.

- `tool_schemas.tool_names()`가 prompt에 등장하는 실행 tool 이름을 모두 포함하는지 검사한다.
- 대표 발화별 expected tool sequence(expected tool sequence, 기대 도구 호출 순서)를 unit test(unit test, 단위 테스트)로 고정한다.
- `RealToolClient` fake service client(fake service client, 가짜 서비스 클라이언트)로 service request 필드가 올바른지 검사한다.
- ROS2 smoke test(smoke test, 빠른 통합 확인)에서는 실제 모션 전 `LLM_AGENT_MOCK_DRIVER=true`와 `dry_run` 가능 경로를 먼저 사용한다.
- 실장비 검증은 `voice_robot-dev` 컨테이너에서 `/ur5/ext/recover`, `/ur5/move_to_pose`, `/ur5/set_gripper`, `/vision/select_pick_pose` service/action readiness(readiness, 준비 상태)를 확인한 뒤 진행한다.
