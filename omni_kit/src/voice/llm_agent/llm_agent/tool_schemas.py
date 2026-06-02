"""Anthropic Messages tool schemas for the voice_robot agent.

TASK-1 (ur5_ext_control srv migration) 정합:
- 손동완 ur5_ext_control 9 srv + /ur5/set_gripper srv + /ur5/move_to_pose
  action을 LLM tool로 1:1 미러 (docs/ur5_quickstart.md SoT)
- waypoint name = 동적 (사용자 freedrive + save_waypoint 박은 yaml 저장 목록).
  LLM은 list_waypoints 또는 system_prompt CURRENT STATE에서 인입.
- pick_and_place는 save_program + run_program composition (A안)

Schema format follows the Anthropic Messages API tool spec
(`{"name", "description", "input_schema"}`).
"""

from __future__ import annotations

from typing import Any


_TOOLS: list[dict[str, Any]] = [
    {
        "name": "move_to_waypoint",
        "description": (
            "Move the UR5 arm to a registered waypoint via "
            "/ur5/ext/move_to_waypoint, without grasping. Use this when the "
            "user just wants to position the arm (visual verification / "
            "measurement). Always call confirm_with_user before this tool — "
            "it triggers physical motion. Use list_waypoints to discover "
            "valid names. 사용자가 'right_zig' 또는 '오른쪽 지그'로 말하면 "
            "registered waypoint name 'right_jig'를 사용. 사용자가 "
            "'left_zig' 또는 '왼쪽 지그'로 말하면 registered waypoint name "
            "'left_jig'를 사용."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "name": {
                    "type": "string",
                    "description": (
                        "Registered waypoint name (자유 문자열 — "
                        "사용자가 freedrive + save_waypoint로 박은 이름)."
                    ),
                },
                "vel_scale": {
                    "type": "number",
                    "default": 0.3,
                    "description": "0~1. Default 0.3.",
                },
                "acc_scale": {
                    "type": "number",
                    "default": 0.1,
                    "description": "0~1. Default 0.1 — 떨림 시 더 낮춤.",
                },
            },
            "required": ["name"],
        },
    },
    {
        "name": "pick_and_place",
        "description": (
            "Pick the object at `source` waypoint and place it at `target` "
            "waypoint. Internally calls /ur5/ext/save_program (pickplace "
            "template) + /ur5/ext/run_program(repeat_count=1). Source/target "
            "must be names returned by list_waypoints. Always call "
            "confirm_with_user before this tool — it triggers physical motion "
            "with gripper close/open."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "source": {
                    "type": "string",
                    "description": "Source waypoint name (registered via save_waypoint).",
                },
                "target": {
                    "type": "string",
                    "description": "Target waypoint name. Must differ from source.",
                },
            },
            "required": ["source", "target"],
        },
    },
    {
        "name": "set_gripper",
        "description": (
            "Control the OnRobot 2FG7 gripper via /ur5/set_gripper. "
            "action: 'close' (잡기) / 'open' (놓기) / 'stop' (즉시 정지). "
            "width_mm = target diameter (close 시 작업물 두께, open 시 풀림 폭). "
            "force_n = grip force (N). Always confirm_with_user before close."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["close", "open", "stop"],
                },
                "width_mm": {"type": "number", "description": "Target diameter (mm). 0이면 srv default."},
                "force_n": {"type": "number", "description": "Grip force (N). 0이면 srv default."},
            },
            "required": ["action"],
        },
    },
    {
        "name": "save_waypoint",
        "description": (
            "Save the current TCP pose as a named waypoint via "
            "/ur5/ext/save_waypoint. source omitted or 'tcp' saves the current "
            "TCP pose plus joints. source='vision:block_1' saves that label's "
            "center_m position from /vision/pick_poses with the detection "
            "pick_pose orientation and no saved joints. source='waypoint:X' "
            "copies waypoint X under the new name. 사용자가 freedrive로 박은 "
            "자세를 yaml에 저장. '거기가 A 좌표야' / '여기를 home으로 저장해줘' "
            "같은 발화에 매핑. '1번 블럭 위치를 O로 저장'이면 "
            "save_waypoint(name='O', source='vision:block_1')를 사용. "
            "'1번 블럭 위치 저장'처럼 이름이 없으면 name='block_1', "
            "source='vision:block_1'를 사용하고, 어떤 이름으로 저장할지 "
            "되묻지 않는다."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Waypoint 이름 (자유 문자열)."},
                "overwrite": {"type": "boolean", "default": True},
                "source": {
                    "type": "string",
                    "default": "tcp",
                    "description": (
                        "Optional source: 'tcp' or empty for current TCP, "
                        "'vision:<label>' for latest /vision/pick_poses "
                        "center_m, or 'waypoint:<name>' to copy an existing "
                        "waypoint. Examples: 'vision:block_1', 'waypoint:X'."
                    ),
                },
            },
            "required": ["name"],
        },
    },
    {
        "name": "save_waypoint_from_joints",
        "description": (
            "Save a waypoint from explicit joint values via "
            "/ur5/ext/save_waypoint_from_joints. robot 안 움직임 — MoveIt "
            "/compute_fk로 가상 FK 계산 → yaml 저장. config 비어있는 환경에서 "
            "home 정의 또는 LLM이 joint 6개 값으로 자세를 명시할 때 사용. "
            "사용자 'joint값 (0,-90,90,-90,-90,0)으로 home 저장해줘' / 'J1=0, "
            "J2=-90, ..., J6=0으로 박은 자세를 home으로' 같은 발화에 매핑. "
            "joint 순서 = J1..J6 = shoulder_pan, shoulder_lift, elbow, "
            "wrist_1, wrist_2, wrist_3 (KNOWLEDGE 청크 6 contract surface). "
            "단위 = deg. robot은 안 움직이지만 yaml 저장 흐름이라 "
            "confirm_with_user 호출 후 진입 정합. 이후 move_to_waypoint(name) "
            "또는 save_program의 home_waypoint로 그대로 사용 가능."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "name": {
                    "type": "string",
                    "description": "Waypoint 이름 (자유 문자열, 예: 'home').",
                },
                "joints_deg": {
                    "type": "array",
                    "description": (
                        "6개 joint 값 (deg). 순서 J1..J6 — shoulder_pan, "
                        "shoulder_lift, elbow, wrist_1, wrist_2, wrist_3. "
                        "각 joint ±360deg 이내."
                    ),
                    "items": {"type": "number"},
                    "minItems": 6,
                    "maxItems": 6,
                },
                "overwrite": {"type": "boolean", "default": True},
            },
            "required": ["name", "joints_deg"],
        },
    },
    {
        "name": "set_freedrive",
        "description": (
            "Enable/disable freedrive mode via /ur5/ext/set_freedrive. "
            "enable=true 박으면 사람이 손으로 robot을 직접 이동 가능. "
            "enable=true는 안전 위험 — 항상 confirm_with_user 박은 후 호출."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "enable": {"type": "boolean"},
            },
            "required": ["enable"],
        },
    },
    {
        "name": "list_waypoints",
        "description": (
            "List all registered waypoint names via /ur5/ext/list_waypoints. "
            "사용자가 '어디로 갈 수 있어?' / '저장된 위치 보여줘' 등 발화 시 호출."
        ),
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "list_programs",
        "description": (
            "List all saved program names via /ur5/ext/list_programs. "
            "사용자가 '실행할 수 있는 프로그램 보여줘' / '저장된 프로그램 뭐 있어?' "
            "발화 시 호출. run_program 호출 전 program_name 검증에도 사용 가능."
        ),
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "save_program",
        "description": (
            "Save a pickplace program (source→target template) via "
            "/ur5/ext/save_program. 사용자 'A에서 source해 B로 target하는 과정을 "
            "X로 저장해줘' / 'B에서 D로 옮기는 프로그램을 Q로 저장해' 발화에 매핑. "
            "'1번 블럭을 4번 블럭 위치로 이동하는 프로그램 저장'에서는 블럭 번호를 "
            "저장 waypoint 번호가 아니라 /vision/pick_poses label로 해석해 "
            "block_1/block_4 waypoint가 이미 list_waypoints에 있으면 카메라를 "
            "다시 확인하지 말고 저장된 waypoint를 그대로 사용한다. 없는 block_n만 "
            "save_waypoint(name='block_1', source='vision:block_1', "
            "overwrite=true)처럼 먼저 저장한 뒤 "
            "save_program(source_waypoint='block_1', target_waypoint='block_4')를 "
            "사용한다. save_program에 비전 label source를 직접 넣지 않는다. "
            "program 자체는 모션을 발생시키지 않지만 yaml 저장 흐름이라 "
            "confirm_with_user 호출 후 진입. 추후 run_program으로 실행. "
            "srv 측 template: setup PTP-home → loop N회 (source approach → "
            "LIN source → grip → LIN approach → target approach → LIN target → "
            "place → LIN approach) → teardown PTP-home. approach는 base_link "
            "z+offset 단일 축. source_waypoint와 target_waypoint는 "
            "list_waypoints / save_waypoint로 미리 등록된 이름이다. "
            "선택된 /vision/pick_pose를 사용하는 source_waypoint='vision'은 "
            "비정상 블럭 정리 flow 전용. 프로그램 작성/저장은 pick_and_place를 "
            "호출하지 않음."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "name": {
                    "type": "string",
                    "description": "Program 이름 (자유 문자열, 예: 'X', 'pickplace').",
                },
                "source_waypoint": {
                    "type": "string",
                    "description": (
                        "집을 waypoint 이름 (사전 save_waypoint). 비전 블럭은 "
                        "이미 저장된 block_n waypoint가 있으면 그대로 사용하고, "
                        "없을 때만 save_waypoint(source='vision:block_n')로 "
                        "저장한 block_n 이름을 사용. 예: 'A', 'block_1'."
                    ),
                },
                "target_waypoint": {
                    "type": "string",
                    "description": (
                        "놓을 waypoint 이름 (source와 달라야 함). 비전 블럭은 "
                        "이미 저장된 block_n waypoint가 있으면 그대로 사용하고, "
                        "없을 때만 save_waypoint로 저장한 block_n 이름을 사용. "
                        "예: 'B', 'block_4'."
                    ),
                },
                "approach_offset_z_mm": {
                    "type": "number",
                    "default": 0.0,
                    "description": "approach 높이 (base_link z+). 0이면 srv default 50mm.",
                },
                "home_waypoint": {
                    "type": "string",
                    "default": "home",
                    "description": (
                        "시작/종료 home waypoint 이름. default 'home' — 사용자가 "
                        "미리 save_waypoint('home') 박은 좌표 사용. 사용자 미명시 "
                        "시 LLM이 이 값으로 호출 (HOME WAYPOINT DEFAULT 박스 — "
                        "system_prompt v5). 빈 문자열도 srv 측에서 'home'으로 "
                        "해석하지만 명시 박는 게 metadata 정합."
                    ),
                },
                "default_vel_scale": {
                    "type": "number",
                    "default": 0.0,
                    "description": "program 단위 default vel scale (0~1). 0이면 노드 default 0.1.",
                },
                "default_acc_scale": {
                    "type": "number",
                    "default": 0.0,
                    "description": "program 단위 default acc scale (0~1). 0이면 노드 default 0.1.",
                },
                "grip_width_mm": {
                    "type": "number",
                    "default": 37.5,
                    "description": (
                        "close 시 target diameter (mm). 기본값 37.5. 사용자 "
                        "'디폴트 / 기본값 / 그대로' 발화 시 이 값으로 호출. "
                        "0이면 srv template default 30."
                    ),
                },
                "release_width_mm": {
                    "type": "number",
                    "default": 55.0,
                    "description": (
                        "open 시 target diameter (mm). 기본값 55.0. 사용자 "
                        "'디폴트 / 기본값 / 그대로' 발화 시 이 값으로 호출. "
                        "0이면 srv template default 70."
                    ),
                },
                "grip_force_n": {
                    "type": "number",
                    "default": 0.0,
                    "description": "잡는 힘 (N). 0이면 template default 40.",
                },
                "overwrite": {
                    "type": "boolean",
                    "default": True,
                    "description": "기존 동명 program 덮어쓰기 (default true).",
                },
            },
            "required": ["name", "source_waypoint", "target_waypoint"],
        },
    },
    {
        "name": "set_waypoint_alias",
        "description": (
            "Map a registered waypoint to a slot number (v4 teaching flow). "
            "사용자 'A를 1번으로 저장해줘' / 'A 좌표가 1번 위치야' 발화에 매핑. "
            "이후 사용자가 '1번 위치로 이동해' 발화 시 alias resolve해 "
            "move_to_waypoint(name='A') 호출. agent state — ROS srv 없음. "
            "노드 재시작 시 reset. 현재 alias 목록은 CURRENT STATE 박스 참조."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "waypoint_name": {
                    "type": "string",
                    "description": "Registered waypoint name (use list_waypoints to discover).",
                },
                "slot_number": {
                    "type": "integer",
                    "description": "Slot number (1-based) the user wants to alias the waypoint to.",
                },
            },
            "required": ["waypoint_name", "slot_number"],
        },
    },
    {
        "name": "define_subjob",
        "description": (
            "Define a sub-job for v4 teaching flow. Subjobs are later composed "
            "into a program via compose_program. agent state — ROS srv 없음. "
            "노드 재시작 시 reset. 현재 subjobs는 CURRENT STATE 박스 참조.\n"
            "사용자 발화 매핑:\n"
            "  'A에서 파지가 서브잡 1번이야' → kind='grasp', params={reference_waypoint:'A'}\n"
            "  '위로 5cm 올리는 게 서브잡 2번' → kind='relative_move', params={direction:'up', distance_cm:5}\n"
            "  'B랑 비전 보정이 서브잡 5번' → kind='vision_correct', params={reference_waypoint:'B'}\n"
            "  '안전하게 놓는 게 서브잡 6번' → kind='release', params={}\n"
            "kind 별 params 필수 필드:\n"
            "  grasp / vision_correct / move_to_waypoint → reference_waypoint (string)\n"
            "  relative_move → direction (up/down/left/right/forward/back) + distance_cm (number, 0-50)\n"
            "  release → params 없음 (옵션 width_mm / force_n)"
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "subjob_id": {
                    "type": "integer",
                    "description": "Sub-job 번호 (양의 정수).",
                },
                "kind": {
                    "type": "string",
                    "enum": [
                        "grasp", "relative_move", "vision_correct",
                        "release", "move_to_waypoint",
                    ],
                },
                "params": {
                    "type": "object",
                    "description": (
                        "Per-kind params. grasp/vision_correct/move_to_waypoint은 "
                        "reference_waypoint 필수. relative_move는 direction + "
                        "distance_cm 필수. release는 비어있어도 OK."
                    ),
                    "additionalProperties": True,
                },
            },
            "required": ["subjob_id", "kind"],
        },
    },
    {
        "name": "compose_program",
        "description": (
            "Compose previously defined subjobs into a saved program via "
            "/ur5/ext/compose_program. 사용자 '서브잡 1, 2, ..., 6번 종합해서 "
            "pickplace로 저장해줘' 발화에 매핑. subjob_ids 순서대로 program "
            "steps 박힘. 모든 subjob_ids가 미리 define_subjob으로 박혀있어야 "
            "함 — 미정의 ID 시 graceful False (어떤 ID 미정의인지 메시지에 박음). "
            "Always confirm_with_user before this tool — yaml 저장이라 추후 "
            "run_program 흐름에 박힘. 서버 측 구현이 손동완 합류 후 활성 — "
            "현재는 srv 미연결 시 graceful False (subjobs 변환은 박힘)."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "program_name": {"type": "string"},
                "subjob_ids": {
                    "type": "array",
                    "items": {"type": "integer"},
                    "description": "subjob_id 순서 list (예: [1, 2, 3, 4, 5, 6]).",
                },
                "overwrite": {"type": "boolean", "default": True},
            },
            "required": ["program_name", "subjob_ids"],
        },
    },
    {
        "name": "relative_move",
        "description": (
            "Move the TCP relatively in tool frame via /ur5/move_to_pose action "
            "(LIN motion). 사용자 '위로 5cm' / '오른쪽 3cm' / '아래로 10cm' 발화에 매핑. "
            "direction은 tool frame 기준 6 enum (up/down/left/right/forward/back). "
            "distance_cm 범위 (0, 50]. 안전 한계 — vel/acc 0.1 default. "
            "Always confirm_with_user before this tool — physical motion. "
            "참고: tool frame은 현재 TCP 자세 기준이라 그리퍼 방향에 따라 사용자 "
            "'위' 의도와 어긋날 수 있음. 결과 방향이 사용자 의도와 어긋나면 "
            "ask_clarification으로 재확인."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "direction": {
                    "type": "string",
                    "enum": ["up", "down", "left", "right", "forward", "back"],
                },
                "distance_cm": {
                    "type": "number",
                    "description": "이동 거리 cm. 범위 (0, 50].",
                },
            },
            "required": ["direction", "distance_cm"],
        },
    },
    {
        "name": "move_to_pose",
        "description": (
            "Move the UR5 TCP to a frame-explicit pose via /ur5/move_to_pose "
            "action (Pilz PTP/LIN). 사용자 'tool 프레임 기준 z 50mm로 LIN "
            "이동해줘' / 'base 프레임 기준 x 100, y 0, z 0으로 PTP 해줘' 같이 "
            "frame과 좌표·모션 타입이 명시된 발화에 매핑.\n"
            "frame 추론:\n"
            "  - 'tool 프레임 기준 / 툴 좌표 / 현재 자세 기준' → reference_frame='tool' "
            "(현재 TCP 상대 변위)\n"
            "  - 'base 프레임 기준 / 베이스 좌표 / 절대 좌표' → reference_frame='base' "
            "(base_link 절대 좌표)\n"
            "  - 'home / 홈' 단독 → reference_frame='home' (사전 정의 home pose, "
            "position/orientation 무시)\n"
            "단위: position은 mm, orientation은 deg (RPY). motion_type은 'LIN' "
            "(직선) / 'PTP' (점대점) — reference_frame='home'은 항상 PTP. "
            "Always confirm_with_user before this tool — physical motion. "
            "특이점 / 도달 불가로 success=false 응답 시 message 키워드 분기 "
            "(SINGULARITY FALLBACK 룰 — system_prompt 참조)."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "reference_frame": {
                    "type": "string",
                    "enum": ["base", "tool", "home"],
                    "description": "좌표 기준 프레임.",
                },
                "position_mm": {
                    "type": "object",
                    "description": "{x, y, z} mm. reference_frame='home'이면 무시.",
                    "properties": {
                        "x": {"type": "number", "default": 0.0},
                        "y": {"type": "number", "default": 0.0},
                        "z": {"type": "number", "default": 0.0},
                    },
                },
                "orientation_rpy_deg": {
                    "type": "object",
                    "description": (
                        "{x, y, z} deg (roll/pitch/yaw). 사용자 미명시면 (0, 0, 0). "
                        "reference_frame='home'이면 무시."
                    ),
                    "properties": {
                        "x": {"type": "number", "default": 0.0},
                        "y": {"type": "number", "default": 0.0},
                        "z": {"type": "number", "default": 0.0},
                    },
                },
                "motion_type": {
                    "type": "string",
                    "enum": ["LIN", "PTP"],
                    "default": "LIN",
                    "description": "motion type. reference_frame='home'은 항상 PTP.",
                },
                "vel_scale": {
                    "type": "number",
                    "default": 0.0,
                    "description": "0~1. 0이면 default 0.1.",
                },
                "acc_scale": {
                    "type": "number",
                    "default": 0.0,
                    "description": "0~1. 0이면 default 0.1.",
                },
                "dry_run": {
                    "type": "boolean",
                    "default": False,
                    "description": "true면 plan만 — 실 모션 발생 안 함 (검증용).",
                },
                "home_name": {
                    "type": "string",
                    "default": "",
                    "description": (
                        "reference_frame='home'일 때 home pose 이름. 빈 문자열이면 "
                        "default home (params.home_joints_deg)."
                    ),
                },
            },
            "required": ["reference_frame"],
        },
    },
    {
        "name": "correct_grasp_with_vision",
        "description": (
            "Correct grasp pose using D415 vision via /vision/correct_grasp. "
            "v4 sub-job 5 흐름 — '지금 그리퍼 위치와 B 좌표 비교해서 자동 보정' "
            "발화에 매핑. reference_waypoint 위 작업물 중심점 추출 + 보정 좌표 "
            "반환 (delta_mm.x/y/z + corrected_pose). 김경한 vision 영역 — "
            "mock-first: srv 미연결 시 synthetic +5mm in x ([MOCK MODE] tag) 응답으로 "
            "e2e 흐름 통과. vision 합류 시 srv impl swap, tool 시그니처 동일. "
            "응답 message에 [MOCK MODE] tag가 박혀있으면 사용자에게 'mock 모드로 "
            "동작 중' 안내 박을 거."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "reference_waypoint": {
                    "type": "string",
                    "description": "Vision 보정 기준 waypoint 이름.",
                },
            },
            "required": ["reference_waypoint"],
        },
    },
    {
        "name": "run_program",
        "description": (
            "Execute a saved program via /ur5/ext/run_program. "
            "Programs are pickplace patterns (save_program) — repeat_count N이면 "
            "home 시작/종료 1회씩만, loop만 N회 반복. vel/acc override는 "
            "시연 슬로우용 (0이면 program default 사용; 시연 슬로우 0.05 권장). "
            "사용자 '<프로그램 이름> 실행해' / 'Q를 5번 반복해' 발화에 매핑. "
            "비전 기반 단발 pick은 program_name='vision_pick_only', 비전 pick 후 "
            "4번 위치 place는 program_name='vision_program'을 사용. 비정상 "
            "블럭을 trash_bin으로 치우는 즉석 program은 "
            "program_name='abnormal_to_trash_bin'을 사용. 사용자가 "
            "'vision_program 실행해'처럼 프로그램명을 직접 실행하면 어떤 블럭인지 "
            "되묻지 말고 현재 선택된 /vision/pick_pose를 사용한다. 선택 없음 또는 "
            "오래된 비전 좌표는 ext_control 실행 결과로 실패 처리한다. "
            "Always confirm_with_user before this tool — physical motion."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "program_name": {
                    "type": "string",
                    "description": "Saved program name (use list_programs to discover).",
                },
                "repeat_count": {
                    "type": "integer",
                    "default": 1,
                    "description": "Loop repeat count. 0이면 srv가 1로 해석.",
                },
                "vel_scale_override": {
                    "type": "number",
                    "default": 0.0,
                    "description": "0~1. 0이면 program default. 시연 슬로우 0.05.",
                },
                "acc_scale_override": {
                    "type": "number",
                    "default": 0.0,
                    "description": "0~1. 0이면 program default.",
                },
            },
            "required": ["program_name"],
        },
    },
    {
        "name": "select_vision_block",
        "description": (
            "Select one labeled block candidate from the RGB-D detector via "
            "/vision/select_pick_pose. This only selects the block; it does not "
            "move the robot and does not require confirm_with_user. Use for "
            "utterances like '1번 블럭 선택해', 'block_2 선택', or '선택 해제'. "
            "After selection, existing vision pick programs use the selected "
            "/vision/pick_pose."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "label": {
                    "type": "string",
                    "description": "Block label such as 'block_1'. A numeric string like '2' is also accepted.",
                },
                "clear_selection": {
                    "type": "boolean",
                    "default": False,
                    "description": "true to clear the current vision block selection.",
                },
            },
            "required": ["label"],
        },
    },
    {
        "name": "confirm_with_user",
        "description": (
            "Ask the user to confirm a motion-bearing action (move_to_waypoint, "
            "pick_and_place). Returns confirmed=true/false. Speaks the prompt "
            "via TTS and — only after the prompt finishes speaking — waits "
            "up to `timeout_sec` for the user's next utterance ('네' / '아니요' "
            "and variants). On confirmed=false the next tool call MUST NOT be "
            "the motion tool — explain to the user via speak() instead."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "prompt": {
                    "type": "string",
                    "description": (
                        "Korean confirmation prompt. Keep it short — one short "
                        "sentence ending with a question. Examples: "
                        "'1번에서 5번으로 옮길까요?', '3번 위치로 이동할까요?'. "
                        "Do NOT add response-style guidance ('네 또는 아니요로 "
                        "답해주세요') — that lengthens the TTS playback and "
                        "shrinks the user's response window."
                    ),
                },
                "timeout_sec": {
                    "type": "number",
                    "default": 20.0,
                    "description": (
                        "Seconds to wait for the user's response AFTER the "
                        "prompt finishes speaking. Default 20s."
                    ),
                },
            },
            "required": ["prompt"],
        },
    },
    {
        "name": "ask_clarification",
        "description": (
            "Marker tool: signal that this turn is a clarifying question and "
            "the user's next utterance should be treated as a fresh turn. "
            "Used when the request is ambiguous, references an unknown slot "
            "(e.g. '9번' — out of 1~8 range), or uses pronouns ('그거', "
            "'저기'). Does NOT trigger motion and does NOT publish TTS — "
            "you must follow it with speak(text=question) so the user "
            "actually hears the question."
        ),
        "input_schema": {
            "type": "object",
            "properties": {"question": {"type": "string"}},
            "required": ["question"],
        },
    },
    {
        "name": "emergency_stop",
        "description": (
            "Stop the robot via /ur5/ext/emergency_stop. "
            "graceful=false (default) = 즉시 정지 (urscript stopj + cancel + "
            "dashboard stop 3채널). graceful=true = 부드러운 정지 (현재 모션 "
            "완료 후 정지). 사용자가 '멈춰'/'정지'/'스톱'은 false, "
            "'부드럽게 멈춰'는 true. STT에서도 stop 키워드 매칭 시 LLM 우회 "
            "+ 직접 emergency_stop 호출 (AC-6 latency 최소화)."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "graceful": {"type": "boolean", "default": False},
            },
        },
    },
    {
        "name": "recover",
        "description": (
            "Recover from estop / protective_stop via /ur5/ext/recover "
            "(= 펜던트 ▶ 효과). 노드 시작 직후 자동 1회 호출되며, 그 외에 "
            "사용자가 '준비해' / '복구해' / '다시 시작해' 등 발화 시 호출. "
            "estop / error 후 모션 재개 전 필수."
        ),
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "speak",
        "description": (
            "Speak free-form Korean text via the TTS node. **REQUIRED** as "
            "the final tool call of every user-facing turn — without speak() "
            "the user hears nothing and the demo looks broken. Speak before "
            "ending the turn even if you also called other tools."
        ),
        "input_schema": {
            "type": "object",
            "properties": {"text": {"type": "string"}},
            "required": ["text"],
        },
    },
]


def all_tools() -> list[dict[str, Any]]:
    """Return a fresh copy of the tool schema list."""
    import copy
    return copy.deepcopy(_TOOLS)


def tool_names() -> list[str]:
    return [t["name"] for t in _TOOLS]
