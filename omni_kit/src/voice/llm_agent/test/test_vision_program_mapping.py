from pathlib import Path

from llm_agent.system_prompt import _BASE_SYSTEM_PROMPT, build_system_prompt
from llm_agent.tool_schemas import all_tools
from llm_agent.vision_block_mapping import (
    build_vision_block_program_steps,
    extract_block_labels,
    is_default_block_waypoint_save_request,
    save_program_vision_ref_error,
    rewrite_tool_call_for_vision_blocks,
    rewrite_tool_args_for_vision_blocks,
)


def test_system_prompt_includes_current_vision_selection():
    prompt = build_system_prompt(
        vision_selection="(selected block_2, state=tracking, candidates=4)"
    )

    assert "Vision selection:" in prompt
    assert "selected block_2" in prompt
    assert "state=tracking" in prompt


def test_system_prompt_includes_current_vision_abnormal_context():
    prompt = build_system_prompt(
        vision_abnormal_context=(
            "detected abnormal blocks count=1, "
            "labels=[block_2], numbers=[2], age=0.4s"
        )
    )

    assert "Vision abnormal:" in prompt
    assert "labels=[block_2]" in prompt
    assert "numbers=[2]" in prompt


def test_system_prompt_maps_direct_vision_program_without_block_question():
    prompt = build_system_prompt()

    assert "vision_program 실행해 / 비전 프로그램 실행해" in prompt
    assert 'program_name="vision_program"' in prompt
    assert "vel_scale_override=0.0" in prompt
    assert "acc_scale_override=0.0" in prompt
    assert "Do NOT ask which block" in prompt


def test_run_program_schema_documents_selected_vision_pose_policy():
    run_program = next(
        tool for tool in all_tools() if tool["name"] == "run_program"
    )

    description = run_program["description"]
    assert "vision_program 실행해" in description
    assert "되묻지 말고" in description
    assert "현재 선택된 /vision/pick_pose" in description


def test_save_waypoint_schema_documents_source_values():
    save_waypoint = next(
        tool for tool in all_tools() if tool["name"] == "save_waypoint"
    )

    description = save_waypoint["description"]
    source_schema = save_waypoint["input_schema"]["properties"]["source"]
    assert "source='vision:block_1'" in description
    assert "되묻지 않는다" in description
    assert "center_m" in description
    assert "source='waypoint:X'" in description
    assert "vision:<label>" in source_schema["description"]
    assert "waypoint:<name>" in source_schema["description"]


def test_block_utterance_labels_are_normalized_in_order():
    assert extract_block_labels("1번 블럭을 block_4 위치로 옮기는 프로그램 저장") == [
        "block_1",
        "block_4",
    ]
    assert extract_block_labels("1번 블록 위치 저장") == ["block_1"]


def test_save_waypoint_block_utterance_rewrites_tcp_to_vision_source():
    args = rewrite_tool_args_for_vision_blocks(
        "save_waypoint",
        {"name": "1", "source": "tcp"},
        "1번 블럭 위치 저장",
    )

    assert args == {
        "name": "block_1",
        "source": "vision:block_1",
    }


def test_save_waypoint_block_default_save_request_does_not_need_name_question():
    assert is_default_block_waypoint_save_request("1번 블럭 위치 저장")
    assert not is_default_block_waypoint_save_request("1번 블럭 위치를 O로 저장")

    tool_name, args = rewrite_tool_call_for_vision_blocks(
        "ask_clarification",
        {"question": "어떤 이름으로 저장할까요?"},
        "1번 블럭 위치 저장",
    )

    assert tool_name == "save_waypoint"
    assert args == {
        "name": "block_1",
        "source": "vision:block_1",
        "overwrite": True,
    }


def test_save_waypoint_block_utterance_keeps_explicit_name():
    args = rewrite_tool_args_for_vision_blocks(
        "save_waypoint",
        {"name": "O"},
        "1번 블럭 위치를 O로 저장",
    )

    assert args == {
        "name": "O",
        "source": "vision:block_1",
    }


def test_save_waypoint_tcp_utterance_is_not_rewritten_without_block_label():
    args = {"name": "home"}

    assert rewrite_tool_args_for_vision_blocks(
        "save_waypoint",
        args,
        "여기를 home으로 저장",
    ) == args


def test_save_program_block_utterance_no_longer_rewrites_to_vision_refs():
    original = {"source_waypoint": "1", "target_waypoint": "4"}
    args = rewrite_tool_args_for_vision_blocks(
        "save_program",
        original,
        "1번 블럭을 4번 블럭 위치로 이동시키는 프로그램 저장",
    )

    assert args == original


def test_save_program_regular_waypoints_are_not_rewritten():
    args = {
        "name": "A_to_B",
        "source_waypoint": "A",
        "target_waypoint": "B",
    }

    assert rewrite_tool_args_for_vision_blocks(
        "save_program",
        args,
        "A에서 B로 옮기는 프로그램 저장",
    ) == args


def test_save_program_keeps_explicit_waypoint_names_without_snapshots():
    args = {
        "name": "vision_program",
        "source_waypoint": "O",
        "target_waypoint": "P",
    }

    assert rewrite_tool_args_for_vision_blocks(
        "save_program",
        args,
        "1번 블럭 위치를 O로, 기존 좌표 X를 P로 저장하고 O에서 P 프로그램 저장",
    ) == args


def test_vision_block_program_execution_flow_uses_saved_waypoints():
    steps = build_vision_block_program_steps(
        "save_program",
        {"source_waypoint": "4", "target_waypoint": "8"},
        "블럭 4번을 블럭 8번으로 옮기는 프로그램 실행",
    )

    assert steps == [
        (
            "save_waypoint",
            {"name": "block_4", "source": "vision:block_4", "overwrite": True},
        ),
        (
            "save_waypoint",
            {"name": "block_8", "source": "vision:block_8", "overwrite": True},
        ),
        (
            "save_program",
            {
                "name": "block_4_to_block_8",
                "source_waypoint": "block_4",
                "target_waypoint": "block_8",
                "overwrite": True,
            },
        ),
        (
            "run_program",
            {"program_name": "block_4_to_block_8", "repeat_count": 1},
        ),
    ]


def test_vision_block_program_save_flow_does_not_run():
    steps = build_vision_block_program_steps(
        "save_program",
        {},
        "블럭 4번을 블럭 8번으로 옮기는 프로그램 저장해 줘",
    )

    assert steps is not None
    assert [name for name, _args in steps] == [
        "save_waypoint",
        "save_waypoint",
        "save_program",
    ]


def test_vision_block_program_uses_existing_waypoints_without_refresh():
    steps = build_vision_block_program_steps(
        "save_program",
        {},
        "블럭 1번을 블럭 5번 위치로 이동하는 프로그램 저장",
        known_waypoints={"block_1", "block_5"},
    )

    assert steps == [
        (
            "save_program",
            {
                "name": "block_1_to_block_5",
                "source_waypoint": "block_1",
                "target_waypoint": "block_5",
                "overwrite": True,
            },
        ),
    ]


def test_vision_block_program_refreshes_only_missing_waypoints():
    steps = build_vision_block_program_steps(
        "save_program",
        {},
        "블럭 1번을 블럭 5번 위치로 이동하는 프로그램 저장",
        known_waypoints={"block_1"},
    )

    assert steps == [
        (
            "save_waypoint",
            {"name": "block_5", "source": "vision:block_5", "overwrite": True},
        ),
        (
            "save_program",
            {
                "name": "block_1_to_block_5",
                "source_waypoint": "block_1",
                "target_waypoint": "block_5",
                "overwrite": True,
            },
        ),
    ]


def test_vision_block_pick_and_place_mismap_uses_program_flow():
    steps = build_vision_block_program_steps(
        "pick_and_place",
        {"source": "4", "target": "8"},
        "블럭 4번을 블럭 8번으로 옮겨줘",
    )

    assert steps is not None
    assert [name for name, _args in steps] == [
        "save_waypoint",
        "save_waypoint",
        "save_program",
        "run_program",
    ]
    assert steps[2][1]["source_waypoint"] == "block_4"
    assert steps[2][1]["target_waypoint"] == "block_8"


def test_vision_block_run_program_mismap_uses_program_flow():
    steps = build_vision_block_program_steps(
        "run_program",
        {"program_name": "block_4_to_block_8"},
        "블럭 4번을 블럭 8번으로 옮기는 프로그램 실행",
    )

    assert steps is not None
    assert steps[-1] == (
        "run_program",
        {"program_name": "block_4_to_block_8", "repeat_count": 1},
    )
    assert steps[2][1]["source_waypoint"] == "block_4"
    assert steps[2][1]["target_waypoint"] == "block_8"


def test_save_program_vision_refs_are_rejected():
    message = save_program_vision_ref_error({
        "source_waypoint": "vision:block_4",
        "target_waypoint": "vision:block_8",
    })

    assert message is not None
    assert "save_waypoint" in message
    assert "source='vision:block_4'" in message
    assert "target_waypoint='block_8'" in message


def test_save_program_schema_documents_saved_waypoint_flow():
    save_program = next(
        tool for tool in all_tools() if tool["name"] == "save_program"
    )

    description = save_program["description"]
    properties = save_program["input_schema"]["properties"]
    assert "save_waypoint(name='block_1', source='vision:block_1'" in description
    assert "이미 list_waypoints에 있으면" in description
    assert "source_waypoint='block_1'" in description
    assert "target_waypoint='block_4'" in description
    assert "pick_and_place를 호출하지 않음" in description
    assert "vision:<label>" not in properties["source_waypoint"]["description"]
    assert "vision:<label>" not in properties["target_waypoint"]["description"]


def test_system_prompt_maps_jig_aliases_and_abnormal_clear_flow():
    prompt = build_system_prompt()

    assert "right_zig로 이동해 / 오른쪽 지그로 이동해" in prompt
    assert 'move_to_waypoint(name="right_jig")' in prompt
    assert "left_zig로 이동해 / 왼쪽 지그로 이동해" in prompt
    assert 'move_to_waypoint(name="left_jig")' in prompt
    assert "블럭 치워줘 / 블록 치워줘 / 비정상 블럭 치워줘" in prompt
    assert "CURRENT STATE의 Vision abnormal labels" in prompt
    assert 'save_program(name="abnormal_to_trash_bin"' in prompt
    assert 'source_waypoint="vision"' in prompt
    assert 'target_waypoint="trash_bin"' in prompt
    assert 'run_program(program_name="abnormal_to_trash_bin"' in prompt


def test_move_to_waypoint_schema_documents_jig_aliases():
    move_to_waypoint = next(
        tool for tool in all_tools() if tool["name"] == "move_to_waypoint"
    )

    description = move_to_waypoint["description"]
    assert "right_zig" in description
    assert "오른쪽 지그" in description
    assert "right_jig" in description
    assert "left_zig" in description
    assert "왼쪽 지그" in description
    assert "left_jig" in description


def test_system_prompt_embeds_current_markdown_source():
    prompt_source = (
        Path(__file__).resolve().parents[5]
        / "docs/llm/VOICE_STACK_CURRENT_SYSTEM_PROMPT.md"
    )

    assert _BASE_SYSTEM_PROMPT == prompt_source.read_text()


def test_system_prompt_includes_current_demo_flow_rules():
    prompt = build_system_prompt()

    assert "DEMO FLOW (시연 코어" in prompt
    assert "save_waypoint source 3 pattern" in prompt
    assert 'save_waypoint(name="block_1", source="vision:block_1")' in prompt
    assert "되묻지 말고 block_번호로 저장" in prompt
    assert 'save_waypoint(name="block_4", source="vision:block_4", overwrite=true)' in prompt
    assert "이미 block_1과 block_4가 저장되어 있으면" in prompt
    assert 'source_waypoint="block_1"' in prompt
    assert 'target_waypoint="block_4"' in prompt
    assert 'source_waypoint="vision:block_1"' not in prompt
    assert "프로그램 작성/저장 명령에는 pick_and_place를 호출하지 않음" in prompt
    assert "session_summary 출력 format + LLM 재가공" in prompt
    assert "실 발화는 자유" in prompt
    assert "프로그램이 이미 저장되어 있으면 save_program을 다시 만들지 말고" in prompt
    assert "최초 1회에만 save_program 후 run_program" in prompt
