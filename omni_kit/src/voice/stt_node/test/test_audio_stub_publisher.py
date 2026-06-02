import numpy as np
import pytest

from stt_node import audio_stub_publisher as sut


class FakeLogger:
    def __init__(self):
        self.errors = []
        self.infos = []

    def error(self, message):
        self.errors.append(message)

    def info(self, message):
        self.infos.append(message)


class FakePublisherNode:
    instance = None

    def __init__(self, topic):
        self.topic = topic
        self.destroyed = False
        self.logger = FakeLogger()
        self.published = []
        FakePublisherNode.instance = self

    def get_logger(self):
        return self.logger

    def publish_pcm(self, pcm):
        self.published.append(pcm)

    def destroy_node(self):
        self.destroyed = True


def test_build_parecord_cmd_uses_low_latency_and_source():
    cmd = sut._build_parecord_cmd("alsa_input.test")

    assert f"--rate={sut.SAMPLE_RATE_HZ}" in cmd
    assert "--format=s16le" in cmd
    assert "--channels=1" in cmd
    assert "--raw" in cmd
    assert f"--latency-msec={sut.PARECORD_LATENCY_MSEC}" in cmd
    assert f"--process-time-msec={sut.PARECORD_PROCESS_TIME_MSEC}" in cmd
    assert "--device=alsa_input.test" in cmd


def test_record_with_parecord_capture_exposes_empty_capture_diagnostics(
    monkeypatch,
):
    class FakeProcess:
        returncode = 1

        def communicate(self, timeout=None):
            return b"", b"Connection refused\n"

    monkeypatch.setattr(
        sut.subprocess,
        "Popen",
        lambda *args, **kwargs: FakeProcess(),
    )

    capture = sut._record_with_parecord_capture(source=None, duration_s=1.0)

    assert capture.pcm.size == 0
    assert capture.returncode == 1
    assert capture.stderr == "Connection refused"
    assert capture.elapsed_s >= 0.0


def test_main_exits_2_and_does_not_publish_empty_mic_capture(monkeypatch):
    FakePublisherNode.instance = None
    capture = sut.ParecordCapture(
        pcm=np.array([], dtype=np.int16),
        elapsed_s=1.25,
        returncode=1,
        stderr="No source available",
    )

    monkeypatch.setattr(sut, "_record_with_parecord_capture", lambda *_: capture)
    monkeypatch.setattr(sut, "AudioStubPublisher", FakePublisherNode)
    monkeypatch.setattr(sut.rclpy, "init", lambda args=None: None)
    monkeypatch.setattr(sut.rclpy, "shutdown", lambda: None)

    with pytest.raises(SystemExit) as exc:
        sut.main(["--mic"])

    node = FakePublisherNode.instance
    assert exc.value.code == 2
    assert node is not None
    assert node.published == []
    assert node.destroyed
    assert any("captured 0 samples" in msg for msg in node.logger.errors)
    assert any("parecord_returncode=1" in msg for msg in node.logger.errors)
    assert any("No source available" in msg for msg in node.logger.errors)
