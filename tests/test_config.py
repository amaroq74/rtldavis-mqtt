import pytest

from rtldavis_mqtt.config import Config, load_config, rtldavis_argv


def test_defaults():
    assert load_config({}) == Config(
        rtldavis_bin="/usr/local/bin/rtldavis",
        rtldavis_device="0",
        rtldavis_transmitters=(1,),
        rtldavis_region="US",
        rtldavis_gain=0,
        rtldavis_ppm=0,
        rtldavis_station="pro2",
        mqtt_host="localhost",
        mqtt_port=1883,
        mqtt_username=None,
        mqtt_password=None,
        mqtt_tls=False,
        mqtt_prefix="rtldavis",
        mqtt_client_id="rtldavis-mqtt",
        ha_discovery=False,
        ha_discovery_prefix="homeassistant",
        watchdog_sync_s=150.0,
        watchdog_data_s=90.0,
        log_level="INFO",
    )


def test_user_station_argv():
    cfg = load_config(
        {
            "RTLDAVIS_DEVICE": "00000020",
            "RTLDAVIS_TRANSMITTERS": "3",
            "RTLDAVIS_REGION": "US",
            "RTLDAVIS_GAIN": "0",
            "RTLDAVIS_PPM": "38",
        }
    )
    assert rtldavis_argv(cfg) == [
        "/usr/local/bin/rtldavis",
        "-tf",
        "US",
        "-gain",
        "0",
        "-d",
        "00000020",
        "-tr",
        "4",
        "-ppm",
        "38",
    ]


def test_multiple_transmitters_mask():
    cfg = load_config({"RTLDAVIS_TRANSMITTERS": "1, 3"})
    assert cfg.rtldavis_transmitters == (1, 3)
    argv = rtldavis_argv(cfg)
    assert argv[argv.index("-tr") + 1] == "5"


def test_region_case_insensitive():
    assert load_config({"RTLDAVIS_REGION": "eu"}).rtldavis_region == "EU"


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("RTLDAVIS_TRANSMITTERS", "9"),
        ("RTLDAVIS_TRANSMITTERS", "0"),
        ("RTLDAVIS_TRANSMITTERS", ""),
        ("RTLDAVIS_REGION", "XX"),
        ("RTLDAVIS_GAIN", "x"),
        ("MQTT_PORT", "abc"),
        ("RTLDAVIS_STATION", "foo"),
        ("MQTT_TLS", "maybe"),
        ("WATCHDOG_DATA_S", "-1"),
        ("LOG_LEVEL", "verbose"),
    ],
)
def test_bad_values_name_the_variable(name, value):
    with pytest.raises(ValueError, match=name):
        load_config({name: value})


@pytest.mark.parametrize("value", ["true", "1", "YES", "On"])
def test_bool_true(value):
    cfg = load_config({"MQTT_TLS": value, "HA_DISCOVERY": value})
    assert cfg.mqtt_tls is True and cfg.ha_discovery is True


@pytest.mark.parametrize("value", ["false", "0", "no", "OFF"])
def test_bool_false(value):
    cfg = load_config({"MQTT_TLS": value, "HA_DISCOVERY": value})
    assert cfg.mqtt_tls is False and cfg.ha_discovery is False


def test_empty_credentials_are_none():
    cfg = load_config({"MQTT_USERNAME": "", "MQTT_PASSWORD": ""})
    assert cfg.mqtt_username is None and cfg.mqtt_password is None


def test_log_level_case_insensitive():
    assert load_config({"LOG_LEVEL": "debug"}).log_level == "DEBUG"
