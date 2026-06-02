from __future__ import annotations

from realsense_bringup.rs_client_bridge import LatestPointCloudWorkQueue


def test_latest_pointcloud_work_queue_keeps_only_newest_item():
    queue = LatestPointCloudWorkQueue()

    assert queue.put_latest("first") is True
    assert queue.put_latest("second") is True

    assert queue.get() == "second"
    queue.close()
    assert queue.get() is None


def test_latest_pointcloud_work_queue_close_rejects_new_items():
    queue = LatestPointCloudWorkQueue()

    queue.close()

    assert queue.put_latest("late") is False
    assert queue.get() is None
