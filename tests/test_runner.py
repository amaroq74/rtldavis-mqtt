import logging
import os
import signal
import sys
import threading
import time
import tomllib
from pathlib import Path

import pytest

from rtldavis_mqtt.config import load_config
from rtldavis_mqtt.parser import parse_line
from rtldavis_mqtt.runner import Runner, main

HERE = Path(__file__).parent
FIXTURE = HERE / "fixtures" / "rtldavis_sample.log"
PACKET = "02:35:59.123456 8200002EE0000000 1 0 0 0 0 msg.ID=2\n"


class FakePublisher:
    def __init__(self):
        self.calls = []
        self.readings = []

    def start(self):
        self.calls.append("start")

    def set_available(self, online):
        self.calls.append(f"available:{online}")

    def publish_reading(self, reading):
        self.calls.append("reading")
        self.readings.append(reading)

    def stop(self):
        self.calls.append("stop")


@pytest.fixture
def fake_bin(tmp_path):
    script = tmp_path / "rtldavis"
    script.write_text(
        f'#!/bin/sh\nexec {sys.executable} {HERE / "fake_rtldavis.py"} "$@"\n'
    )
    script.chmod(0o755)
    return str(script)


@pytest.fixture
def env(fake_bin, monkeypatch, tmp_path):
    for key in (
        "FAKE_LOG",
        "FAKE_STDERR",
        "FAKE_DELAY",
        "FAKE_HANG_S",
        "FAKE_EXIT",
        "FAKE_RAW_HEX",
        "FAKE_CLOSE_STDOUT",
        "FAKE_SIGINT_FILE",
    ):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("FAKE_PIDFILE", str(tmp_path / "pids"))
    return {"RTLDAVIS_BIN": fake_bin, "WATCHDOG_SYNC_S": "5", "WATCHDOG_DATA_S": "5"}


def _stop_after(runner, n):
    sleeps = []

    def sleep(seconds):
        sleeps.append(seconds)
        if len(sleeps) >= n:
            runner.request_stop()

    return sleeps, sleep


def _pids(tmp_path):
    return [int(p) for p in (tmp_path / "pids").read_text().split()]


def _alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def test_publishes_every_fixture_packet(env, monkeypatch):
    monkeypatch.setenv("FAKE_LOG", str(FIXTURE))
    pub = FakePublisher()
    runner = Runner(load_config(env), pub)
    _, runner._sleep = _stop_after(runner, 1)
    assert runner.run() == 0
    expected = sum(1 for line in FIXTURE.read_text().splitlines() if parse_line(line))
    assert len(pub.readings) == expected
    first = pub.calls.index("reading")
    assert "available:True" not in pub.calls[:first]
    assert pub.calls[first + 1] == "available:True"
    assert pub.calls[-1] == "stop"


def test_restarts_after_child_exit(env, monkeypatch, tmp_path):
    monkeypatch.setenv("FAKE_EXIT", "1")
    pub = FakePublisher()
    runner = Runner(load_config(env), pub)
    sleeps, runner._sleep = _stop_after(runner, 7)
    assert runner.run() == 0
    assert sleeps == [5, 10, 20, 40, 60, 60, 60]
    assert len(_pids(tmp_path)) == 7


def test_backoff_resets_after_packets(env, monkeypatch, tmp_path):
    log = tmp_path / "one.log"
    log.write_text(PACKET)
    monkeypatch.setenv("FAKE_LOG", str(log))
    monkeypatch.setenv("FAKE_EXIT", "1")
    pub = FakePublisher()
    runner = Runner(load_config(env), pub)
    sleeps, runner._sleep = _stop_after(runner, 3)
    runner.run()
    assert sleeps == [5, 5, 5]
    # offline is published each time the receiver goes away after being online
    assert pub.calls.count("available:False") >= 3


def test_watchdog_restarts_silent_child(env, monkeypatch, tmp_path):
    monkeypatch.setenv("FAKE_HANG_S", "999")
    env = env | {"WATCHDOG_SYNC_S": "1"}
    pub = FakePublisher()
    runner = Runner(load_config(env), pub)
    _, runner._sleep = _stop_after(runner, 2)
    start = time.monotonic()
    runner.run()
    assert time.monotonic() - start < 10
    pids = _pids(tmp_path)
    assert len(pids) == 2
    assert not any(_alive(p) for p in pids)


def test_watchdog_after_data_uses_data_timeout(env, monkeypatch, tmp_path):
    log = tmp_path / "one.log"
    log.write_text(PACKET)
    monkeypatch.setenv("FAKE_LOG", str(log))
    monkeypatch.setenv("FAKE_HANG_S", "999")
    env = env | {"WATCHDOG_SYNC_S": "60", "WATCHDOG_DATA_S": "1"}
    pub = FakePublisher()
    runner = Runner(load_config(env), pub)
    _, runner._sleep = _stop_after(runner, 1)
    start = time.monotonic()
    runner.run()
    assert time.monotonic() - start < 10
    assert pub.calls[:4] == ["start", "reading", "available:True", "available:False"]


def test_sigterm_publishes_offline_and_exits(env, monkeypatch, tmp_path):
    monkeypatch.setenv("FAKE_HANG_S", "999")
    pub = FakePublisher()
    runner = Runner(load_config(env | {"WATCHDOG_SYNC_S": "60"}), pub)
    original = signal.getsignal(signal.SIGTERM)
    timer = threading.Timer(1, os.kill, (os.getpid(), signal.SIGTERM))
    timer.start()
    start = time.monotonic()
    try:
        assert runner.run() == 0
    finally:
        timer.cancel()
    assert time.monotonic() - start < 5
    assert pub.calls[-1] == "stop"
    assert not any(_alive(p) for p in _pids(tmp_path))
    assert signal.getsignal(signal.SIGTERM) == original


def test_child_stderr_is_logged(env, monkeypatch, tmp_path, caplog):
    log = tmp_path / "one.log"
    log.write_text(PACKET)
    monkeypatch.setenv("FAKE_LOG", str(log))
    monkeypatch.setenv(
        "FAKE_STDERR", "12:00:00.000001 Init channels: wait max 3 seconds"
    )
    pub = FakePublisher()
    runner = Runner(load_config(env), pub)
    _, runner._sleep = _stop_after(runner, 1)
    with caplog.at_level(logging.DEBUG, logger="rtldavis_mqtt.runner"):
        runner.run()
    assert len(pub.readings) == 1
    assert any("Init channels" in r.getMessage() for r in caplog.records)


def test_version_flag(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    pyproject = tomllib.loads((HERE.parent / "pyproject.toml").read_text())
    assert capsys.readouterr().out.strip() == pyproject["project"]["version"]


def test_bad_config_exits_nonzero(monkeypatch, capsys):
    monkeypatch.setenv("MQTT_PORT", "abc")
    assert main([]) == 2
    assert "MQTT_PORT" in capsys.readouterr().err


def test_bad_packet_is_logged_and_skipped(env, monkeypatch, tmp_path, caplog):
    log = tmp_path / "bad.log"
    log.write_text(PACKET + PACKET)
    monkeypatch.setenv("FAKE_LOG", str(log))
    pub = FakePublisher()
    real = pub.publish_reading
    calls = []

    def flaky(reading):
        calls.append(reading)
        if len(calls) == 1:
            raise ValueError("boom")
        real(reading)

    pub.publish_reading = flaky
    runner = Runner(load_config(env), pub)
    _, runner._sleep = _stop_after(runner, 1)
    with caplog.at_level(logging.ERROR, logger="rtldavis_mqtt.runner"):
        assert runner.run() == 0
    assert len(pub.readings) == 1
    assert any("boom" in (r.exc_text or "") or r.exc_info for r in caplog.records)


def test_invalid_utf8_output_does_not_stop_reading(env, monkeypatch, tmp_path):
    log = tmp_path / "one.log"
    log.write_text(PACKET)
    monkeypatch.setenv("FAKE_RAW_HEX", "ff fe 80 0a".replace(" ", ""))
    monkeypatch.setenv("FAKE_LOG", str(log))
    monkeypatch.setenv("FAKE_EXIT", "1")
    pub = FakePublisher()
    runner = Runner(load_config(env | {"WATCHDOG_DATA_S": "60"}), pub)
    _, runner._sleep = _stop_after(runner, 1)
    start = time.monotonic()
    runner.run()
    # EOF (child exit) must still be seen promptly, not via the 60 s watchdog
    assert time.monotonic() - start < 10
    assert len(pub.readings) == 1


def test_child_closing_stdout_but_running_is_killed(env, monkeypatch, tmp_path):
    monkeypatch.setenv("FAKE_CLOSE_STDOUT", "1")
    monkeypatch.setenv("FAKE_HANG_S", "999")
    pub = FakePublisher()
    runner = Runner(load_config(env | {"WATCHDOG_SYNC_S": "60"}), pub)
    _, runner._sleep = _stop_after(runner, 1)
    start = time.monotonic()
    runner.run()
    assert time.monotonic() - start < 15
    assert not any(_alive(p) for p in _pids(tmp_path))


def test_child_is_stopped_with_sigint_first(env, monkeypatch, tmp_path):
    marker = tmp_path / "sigint"
    monkeypatch.setenv("FAKE_SIGINT_FILE", str(marker))
    monkeypatch.setenv("FAKE_HANG_S", "999")
    pub = FakePublisher()
    runner = Runner(load_config(env | {"WATCHDOG_SYNC_S": "1"}), pub)
    _, runner._sleep = _stop_after(runner, 1)
    runner.run()
    assert marker.read_text() == "SIGINT"


def test_default_sleep_is_interrupted_by_stop(env):
    runner = Runner(load_config(env), FakePublisher())
    threading.Timer(0.5, runner.request_stop).start()
    start = time.monotonic()
    runner._sleep(30)
    assert time.monotonic() - start < 3


def test_signal_handler_only_sets_a_flag(env):
    """The handler must not take locks (it can interrupt the main thread mid-wait)."""
    runner = Runner(load_config(env), FakePublisher())
    runner._on_signal(signal.SIGTERM, None)
    assert runner.stopping
