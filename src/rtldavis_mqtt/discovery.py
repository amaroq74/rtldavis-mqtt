"""Home Assistant MQTT discovery payloads."""

import json

from .config import Config

# field -> (name, device_class, unit, state_class)
FIELDS: dict[str, tuple[str, str | None, str | None, str | None]] = {
    "battery_low": ("Battery", "battery", None, None),
    "wind_speed_mph": ("Wind speed", "wind_speed", "mph", "measurement"),
    "wind_dir": ("Wind direction", "wind_direction", "°", "measurement_angle"),
    "wind_gust_mph": ("Wind gust", "wind_speed", "mph", "measurement"),
    "temperature_f": ("Temperature", "temperature", "°F", "measurement"),
    "humidity": ("Humidity", "humidity", "%", "measurement"),
    "rain_rate_mmph": ("Rain rate", "precipitation_intensity", "mm/h", "measurement"),
    "rain_interval_s": ("Rain interval", "duration", "s", "measurement"),
    "rain_tips": ("Rain bucket tips", None, None, "total_increasing"),
    "uv_index": ("UV index", None, "UV index", "measurement"),
    "solar_radiation": ("Solar radiation", "irradiance", "W/m²", "measurement"),
    "scap_volt": ("Supercap voltage", "voltage", "V", "measurement"),
}


def discovery_messages(cfg: Config, transmitter_id: int) -> list[tuple[str, str]]:
    """(topic, JSON payload) for every field of one transmitter."""
    node = f"rtldavis_{transmitter_id}"
    device = {
        "identifiers": [node],
        "name": f"Davis ISS {transmitter_id}",
        "manufacturer": "Davis Instruments",
    }
    messages = []
    for field, (name, device_class, unit, state_class) in FIELDS.items():
        component = "binary_sensor" if field == "battery_low" else "sensor"
        payload = {
            "name": name,
            "unique_id": f"{node}_{field}",
            "state_topic": f"{cfg.mqtt_prefix}/{transmitter_id}/{field}",
            "availability_topic": f"{cfg.mqtt_prefix}/availability",
            "device": device,
            "device_class": device_class,
            "unit_of_measurement": unit,
            "state_class": state_class,
        }
        if component == "binary_sensor":
            payload |= {"payload_on": "1", "payload_off": "0"}
        payload = {k: v for k, v in payload.items() if v is not None}
        topic = f"{cfg.ha_discovery_prefix}/{component}/{node}/{field}/config"
        messages.append((topic, json.dumps(payload, ensure_ascii=False)))
    return messages
