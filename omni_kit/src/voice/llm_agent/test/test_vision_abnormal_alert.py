from types import SimpleNamespace

from llm_agent.vision_abnormal_alert import (
    ABNORMAL_BLOCK_ALERT_TEMPLATE,
    VisionAbnormalAlertTracker,
    count_support_snapped_candidates,
    is_abnormal_block_clear_request,
    is_abnormal_scan_active,
    normalize_abnormal_scan_waypoint,
)


def _candidate(
    *,
    support_snapped: bool,
    support_height_m: float,
    label: str = "block_1",
):
    return SimpleNamespace(
        label=label,
        support_snapped=support_snapped,
        support_height_m=support_height_m,
    )


def _table_candidate():
    return _candidate(support_snapped=True, support_height_m=0.0)


def _jig_candidate():
    return _candidate(support_snapped=True, support_height_m=0.016)


def test_count_support_snapped_candidates_only_counts_table_height():
    detections = (
        _table_candidate(),
        _candidate(support_snapped=False, support_height_m=0.0),
        _jig_candidate(),
    )

    assert count_support_snapped_candidates(detections, support_height_m=0.0) == 1


def test_tracker_speaks_once_per_scan_window():
    tracker = VisionAbnormalAlertTracker(min_interval_sec=10.0)

    first = tracker.evaluate([_table_candidate()], now_sec=1.0)
    assert first.text == ABNORMAL_BLOCK_ALERT_TEMPLATE.format(count=1)
    assert first.reason == "changed"
    assert first.labels == ("block_1",)
    assert first.single_label == "block_1"

    throttled = tracker.evaluate([_table_candidate()], now_sec=5.0)
    assert throttled.text is None
    assert throttled.reason == "already_spoken"

    repeat = tracker.evaluate([_table_candidate()], now_sec=11.0)
    assert repeat.text is None
    assert repeat.reason == "already_spoken"

    tracker.reset()
    next_window = tracker.evaluate([_table_candidate()], now_sec=12.0)
    assert next_window.text == ABNORMAL_BLOCK_ALERT_TEMPLATE.format(count=1)
    assert next_window.reason == "changed"


def test_tracker_reports_multiple_abnormal_labels_for_llm_context():
    tracker = VisionAbnormalAlertTracker(min_interval_sec=0.0)

    decision = tracker.evaluate(
        [
            _candidate(support_snapped=True, support_height_m=0.0, label="block_2"),
            _candidate(support_snapped=True, support_height_m=0.0, label="block_5"),
        ],
        now_sec=1.0,
    )

    assert decision.count == 2
    assert decision.labels == ("block_2", "block_5")
    assert decision.single_label is None


def test_tracker_reports_count_changes_and_resets_at_zero():
    tracker = VisionAbnormalAlertTracker(min_interval_sec=0.0)

    assert tracker.evaluate([], now_sec=0.0).text is None
    assert tracker.evaluate([_table_candidate()], now_sec=1.0).text == (
        ABNORMAL_BLOCK_ALERT_TEMPLATE.format(count=1)
    )
    assert tracker.evaluate([_table_candidate()], now_sec=2.0).reason == "already_spoken"
    count_change = tracker.evaluate([_table_candidate(), _table_candidate()], now_sec=3.0)
    assert count_change.text is None
    assert count_change.reason == "already_spoken"
    label_change = tracker.evaluate(
        [_table_candidate(), _table_candidate(), _table_candidate()],
        now_sec=4.0,
    )
    assert label_change.text is None
    assert label_change.labels == ("block_1", "block_1", "block_1")
    assert tracker.evaluate([_table_candidate(), _table_candidate()], now_sec=5.0).text is None
    assert tracker.evaluate([_table_candidate()], now_sec=6.0).text is None
    assert tracker.evaluate([], now_sec=7.0).text is None
    tracker.reset()
    assert tracker.evaluate([_table_candidate()], now_sec=8.0).text == (
        ABNORMAL_BLOCK_ALERT_TEMPLATE.format(count=1)
    )


def test_tracker_ignores_jig_only_candidates():
    tracker = VisionAbnormalAlertTracker(min_interval_sec=0.0)

    decision = tracker.evaluate([_jig_candidate(), _jig_candidate()], now_sec=1.0)

    assert decision.text is None
    assert decision.count == 0


def test_tracker_keeps_context_but_suppresses_count_changes_inside_window():
    tracker = VisionAbnormalAlertTracker(min_interval_sec=2.0)

    assert tracker.evaluate([_table_candidate()], now_sec=0.0).text == (
        ABNORMAL_BLOCK_ALERT_TEMPLATE.format(count=1)
    )
    throttled = tracker.evaluate([_table_candidate(), _table_candidate()], now_sec=1.0)
    assert throttled.text is None
    assert throttled.reason == "already_spoken"
    assert throttled.count == 2
    assert throttled.labels == ("block_1", "block_1")

    unchanged_after_throttle = tracker.evaluate(
        [_table_candidate(), _table_candidate()],
        now_sec=3.0,
    )
    assert unchanged_after_throttle.text is None
    assert unchanged_after_throttle.reason == "already_spoken"


def test_normalize_abnormal_scan_waypoint_accepts_right_jig_aliases():
    assert normalize_abnormal_scan_waypoint("right_jig") == "right_jig"
    assert normalize_abnormal_scan_waypoint("right_zig") == "right_jig"
    assert normalize_abnormal_scan_waypoint("오른쪽 지그") == "right_jig"
    assert normalize_abnormal_scan_waypoint("오른쪽지그") == "right_jig"


def test_normalize_abnormal_scan_waypoint_accepts_left_jig_aliases():
    assert normalize_abnormal_scan_waypoint("left_jig") == "left_jig"
    assert normalize_abnormal_scan_waypoint("left_zig") == "left_jig"
    assert normalize_abnormal_scan_waypoint("왼쪽 지그") == "left_jig"
    assert normalize_abnormal_scan_waypoint("왼쪽지그") == "left_jig"


def test_abnormal_clear_request_matching():
    assert is_abnormal_block_clear_request("비정상 블럭 치워줘")
    assert is_abnormal_block_clear_request("비정상 블록 정리해줘")
    assert is_abnormal_block_clear_request("블럭 치워줘")
    assert not is_abnormal_block_clear_request("1번 블럭을 4번으로 옮겨줘")
    assert not is_abnormal_block_clear_request("비정상 위치가 보여")


def test_abnormal_scan_active_window():
    assert not is_abnormal_scan_active(now_sec=2.9, start_sec=3.0, end_sec=30.0)
    assert is_abnormal_scan_active(now_sec=3.0, start_sec=3.0, end_sec=30.0)
    assert is_abnormal_scan_active(now_sec=30.0, start_sec=3.0, end_sec=30.0)
    assert not is_abnormal_scan_active(now_sec=30.1, start_sec=3.0, end_sec=30.0)
    assert not is_abnormal_scan_active(now_sec=10.0, start_sec=None, end_sec=30.0)
