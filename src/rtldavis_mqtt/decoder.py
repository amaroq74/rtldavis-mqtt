"""Decode 8-byte Davis ISS packets.

Layout per https://github.com/dekay/DavisRFM69/wiki/Message-Protocol :
byte 0 = message type (high nibble), battery-low flag (bit 3), transmitter ID
(bits 0-2); byte 1 = wind speed (mph); byte 2 = wind direction; bytes 3-4
carry the type-specific value.
"""

from dataclasses import dataclass

STATIONS = ("pro2", "vue")


@dataclass(frozen=True)
class Reading:
    transmitter_id: int
    msg_type: int
    fields: dict[str, float | int | str]


def _wind_dir(raw: int, station: str) -> int:
    if raw == 0:
        return 360
    if station == "vue":
        return round(raw * 360 / 255)
    return int(9 + raw * 342.0 / 255.0)


def _rain(b3: int, b4: int) -> tuple[float, float]:
    """Return (interval_s, rate_mmph) for a type-5 rain-rate message."""
    if b3 == 0xFF:
        return 0, 0
    ticks = ((b4 & 0x30) / 16.0) * 250.0 + b3
    if ticks == 0:  # corrupt packet; avoid dividing by zero
        return 0, 0
    if (b4 & 0x40) == 0:  # light rain
        return ticks, 720.0 / ticks
    return ticks / 16.0, 11520.0 / ticks  # strong rain


def _typed_fields(msg_type: int, b3: int, b4: int) -> dict[str, float | int]:
    match msg_type:
        case 2:
            return {"scap_volt": (b3 * 4 + (b4 & 0xC0) / 64.0) / 100.0}
        case 4:
            return {"uv_index": 0 if b3 == 0xFF else (((b3 << 8) + b4) >> 6) / 50.0}
        case 5:
            interval, rate = _rain(b3, b4)
            return {"rain_interval_s": interval, "rain_rate_mmph": rate}
        case 6:
            return {
                "solar_radiation": 0
                if b3 == 0xFF
                else (((b3 << 8) + b4) >> 6) * 1.757936
            }
        case 8:
            return {
                "temperature_f": int.from_bytes(bytes((b3, b4)), "big", signed=True)
                / 160.0
            }
        case 9:
            return {"wind_gust_mph": b3}
        case 10:
            return {"humidity": (((b4 >> 4) << 8) + b3) / 10.0}
        case 14:
            return {"rain_tips": b3 & 0x7F}
    return {}


def decode_packet(data: bytes, station: str = "pro2") -> Reading:
    """Decode one packet. ``station`` selects the wind-direction formula."""
    if len(data) != 8:
        raise ValueError(f"Davis packet must be 8 bytes, got {len(data)}")
    if station not in STATIONS:
        raise ValueError(f"station must be one of {STATIONS}, got {station!r}")

    msg_type = data[0] >> 4
    fields: dict[str, float | int | str] = {
        "last_msg": data.hex().upper(),
        "battery_low": (data[0] >> 3) & 0x1,
        "wind_speed_mph": data[1],
        "wind_dir": _wind_dir(data[2], station),
    }
    for key, value in _typed_fields(msg_type, data[3], data[4]).items():
        fields[key] = round(value, 2) if isinstance(value, float) else value
    return Reading(transmitter_id=data[0] & 0x7, msg_type=msg_type, fields=fields)
