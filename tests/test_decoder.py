from pathlib import Path

import pytest
from legacy_decode import legacy_decode

from rtldavis_mqtt.decoder import Reading, decode_packet
from rtldavis_mqtt.parser import parse_line

FIXTURE = Path(__file__).parent / "fixtures" / "rtldavis_sample.log"


def _packets():
    return [p for p in map(parse_line, FIXTURE.read_text().splitlines()) if p]


def _pkt(*b):
    return bytes(b) + bytes(8 - len(b))


def test_matches_legacy_on_fixture():
    packets = _packets()
    assert packets
    for data in packets:
        new = decode_packet(data).fields
        old = legacy_decode(data.hex().upper())
        assert new.keys() == old.keys(), data.hex()
        for key, value in old.items():
            if (
                key == "temperature_f"
                and int.from_bytes(data[3:5], "big", signed=True) < 0
            ):
                continue
            if isinstance(value, float):
                assert new[key] == pytest.approx(value, abs=0.01), (key, data.hex())
            else:
                assert new[key] == value, (key, data.hex())


def test_common_fields_every_packet():
    for data in _packets():
        fields = decode_packet(data).fields
        assert {
            "last_msg",
            "battery_low",
            "wind_speed_mph",
            "wind_dir",
        } <= fields.keys()


def test_reading_header():
    r = decode_packet(_pkt(0x8A, 5, 0, 0x2E, 0xE0))
    assert r == Reading(transmitter_id=2, msg_type=8, fields=r.fields)
    assert r.fields["battery_low"] == 1
    assert r.fields["wind_speed_mph"] == 5
    assert r.fields["last_msg"] == "8A05002EE0000000"


def test_temperature_negative():
    assert decode_packet(_pkt(0x82, 0, 0, 0xF9, 0x80)).fields[
        "temperature_f"
    ] == pytest.approx(-10.4)


def test_temperature_positive():
    assert decode_packet(_pkt(0x82, 0, 0, 0x2E, 0xE0)).fields[
        "temperature_f"
    ] == pytest.approx(75.0)


def test_wind_dir_pro2_zero_is_360():
    assert decode_packet(_pkt(0x82, 0, 0)).fields["wind_dir"] == 360
    assert decode_packet(_pkt(0x82, 0, 128)).fields["wind_dir"] == 180


def test_wind_dir_vue():
    assert decode_packet(_pkt(0x82, 0, 0), station="vue").fields["wind_dir"] == 360
    assert decode_packet(_pkt(0x82, 0, 128), station="vue").fields["wind_dir"] == 181


def test_uv_solar_rain_sentinels():
    assert decode_packet(_pkt(0x42, 0, 0, 0xFF)).fields["uv_index"] == 0
    assert decode_packet(_pkt(0x62, 0, 0, 0xFF)).fields["solar_radiation"] == 0
    rain = decode_packet(_pkt(0x52, 0, 0, 0xFF)).fields
    assert rain["rain_rate_mmph"] == 0
    assert rain["rain_interval_s"] == 0


def test_rejects_wrong_length():
    with pytest.raises(ValueError):
        decode_packet(b"\x00" * 7)


def test_rejects_unknown_station():
    with pytest.raises(ValueError):
        decode_packet(_pkt(0x82), station="foo")


def test_rain_zero_ticks_does_not_raise():
    fields = decode_packet(bytes.fromhex("5200000000000000")).fields
    assert fields["rain_rate_mmph"] == 0
    assert fields["rain_interval_s"] == 0
