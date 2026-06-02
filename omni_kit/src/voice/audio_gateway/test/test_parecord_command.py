from audio_gateway import audio_gateway_node as sut


def test_build_parecord_cmd_uses_low_latency_and_source():
    cmd = sut._build_parecord_cmd(sut.SAMPLE_RATE_HZ, "@DEFAULT_SOURCE@")

    assert f"--rate={sut.SAMPLE_RATE_HZ}" in cmd
    assert "--format=s16le" in cmd
    assert "--channels=1" in cmd
    assert "--raw" in cmd
    assert f"--latency-msec={sut.PARECORD_LATENCY_MSEC}" in cmd
    assert f"--process-time-msec={sut.PARECORD_PROCESS_TIME_MSEC}" in cmd
    assert "--device=@DEFAULT_SOURCE@" in cmd
