from types import SimpleNamespace

from llm_agent.vision_selection_state import format_vision_selection_state


def _candidate(label: str, *, selected: bool = False):
    position = SimpleNamespace(x=0.31, y=-0.12, z=0.026)
    pose = SimpleNamespace(position=position)
    return SimpleNamespace(
        label=label,
        selected=selected,
        pick_pose=SimpleNamespace(pose=pose),
        long_axis_yaw_rad=0.5,
        confidence=0.82,
    )


def test_format_vision_selection_state_reports_unknown_without_message():
    assert "no /vision/pick_poses received" in format_vision_selection_state(None)


def test_format_vision_selection_state_reports_no_selection_with_labels():
    msg = SimpleNamespace(
        detections=[_candidate("block_1"), _candidate("block_2")],
        has_selection=False,
        selected_label="",
        selection_state="unselected",
        candidate_count=2,
        reason="ok",
    )

    text = format_vision_selection_state(msg)

    assert "none" in text
    assert "state=unselected" in text
    assert "labels=[block_1, block_2]" in text


def test_format_vision_selection_state_reports_selected_block_details():
    msg = SimpleNamespace(
        detections=[_candidate("block_1"), _candidate("block_2", selected=True)],
        has_selection=True,
        selected_label="block_2",
        selection_state="tracking",
        candidate_count=2,
        reason="ok",
    )

    text = format_vision_selection_state(msg, age_sec=0.34)

    assert "selected block_2" in text
    assert "state=tracking" in text
    assert "age=0.3s" in text
    assert "pose_m=(0.310,-0.120,0.026)" in text
    assert "yaw_deg=28.6" in text
    assert "confidence=0.82" in text
