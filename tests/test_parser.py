from pathlib import Path

import pytest

from rtldavis_mqtt.parser import parse_line

FIXTURE = Path(__file__).parent / "fixtures" / "rtldavis_sample.log"


def test_parses_packet_line():
    line = "02:35:59.123456 A00604C1A2B0FFFF 12 0 0 0 0 msg.ID=2"
    assert parse_line(line) == bytes.fromhex("A00604C1A2B0FFFF")


@pytest.mark.parametrize(
    "line",
    [
        "02:35:59.1 duplicate packet: A00604C1A2B0FFFF",
        "02:35:59.1 Hop: {ChannelIdx:3 ChannelFreq:911285000 FreqError:0 Transmitter:2}",
        "02:35:59.1 ID:2 packet missed (3), missed per freq: [0 1]",
        "02:35:59.1 Init channels: wait max 3 seconds for a message of each transmitter",
        "",
        "garbage",
    ],
)
def test_ignores_non_packet_lines(line):
    assert parse_line(line) is None


def test_fixture_packet_count():
    lines = FIXTURE.read_text().splitlines()
    expected = sum(1 for line in lines if "msg.ID=" in line)
    assert expected >= 200
    assert sum(1 for line in lines if parse_line(line) is not None) == expected
