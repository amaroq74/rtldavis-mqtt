import json

from rtldavis_mqtt.config import load_config
from rtldavis_mqtt.discovery import FIELDS, discovery_messages

ALL_FIELDS = {
    "battery_low",
    "wind_speed_mph",
    "wind_dir",
    "scap_volt",
    "uv_index",
    "rain_interval_s",
    "rain_rate_mmph",
    "solar_radiation",
    "temperature_f",
    "wind_gust_mph",
    "humidity",
    "rain_tips",
}


def _messages():
    return {
        topic: json.loads(payload)
        for topic, payload in discovery_messages(load_config({}), 2)
    }


def test_one_config_per_field_except_last_msg():
    assert set(FIELDS) == ALL_FIELDS
    topics = _messages()
    assert len(topics) == len(ALL_FIELDS)
    assert "homeassistant/binary_sensor/rtldavis_2/battery_low/config" in topics
    assert "homeassistant/sensor/rtldavis_2/temperature_f/config" in topics


def test_temperature_payload():
    p = _messages()["homeassistant/sensor/rtldavis_2/temperature_f/config"]
    assert p["state_topic"] == "rtldavis/2/temperature_f"
    assert p["unique_id"] == "rtldavis_2_temperature_f"
    assert p["availability_topic"] == "rtldavis/availability"
    assert p["device"] == {
        "identifiers": ["rtldavis_2"],
        "name": "Davis ISS 2",
        "manufacturer": "Davis Instruments",
    }
    assert (p["device_class"], p["unit_of_measurement"], p["state_class"]) == (
        "temperature",
        "°F",
        "measurement",
    )


def test_units_table():
    msgs = _messages()

    def sensor(field):
        p = msgs[f"homeassistant/sensor/rtldavis_2/{field}/config"]
        return p.get("device_class"), p.get("unit_of_measurement"), p.get("state_class")

    assert sensor("humidity") == ("humidity", "%", "measurement")
    assert sensor("wind_speed_mph") == ("wind_speed", "mph", "measurement")
    assert sensor("wind_gust_mph") == ("wind_speed", "mph", "measurement")
    assert sensor("wind_dir") == ("wind_direction", "°", "measurement_angle")
    assert sensor("rain_rate_mmph") == (
        "precipitation_intensity",
        "mm/h",
        "measurement",
    )
    assert sensor("rain_tips") == (None, None, "total_increasing")
    assert sensor("uv_index") == (None, "UV index", "measurement")
    assert sensor("solar_radiation") == ("irradiance", "W/m²", "measurement")
    assert sensor("scap_volt") == ("voltage", "V", "measurement")
    assert sensor("rain_interval_s") == ("duration", "s", "measurement")


def test_battery_binary_sensor():
    p = _messages()["homeassistant/binary_sensor/rtldavis_2/battery_low/config"]
    assert p["device_class"] == "battery"
    assert (p["payload_on"], p["payload_off"]) == ("1", "0")
    assert p["state_topic"] == "rtldavis/2/battery_low"


def test_custom_discovery_prefix():
    msgs = discovery_messages(
        load_config({"HA_DISCOVERY_PREFIX": "ha", "MQTT_PREFIX": "davis"}), 0
    )
    topic, payload = msgs[0]
    assert topic.startswith("ha/")
    assert json.loads(payload)["state_topic"].startswith("davis/0/")
