import json
import threading
import time

from fakes import FakeClient

from rtldavis_mqtt.config import load_config
from rtldavis_mqtt.decoder import Reading
from rtldavis_mqtt.publisher import Publisher

READING = Reading(
    transmitter_id=2,
    msg_type=8,
    fields={
        "last_msg": "8200002EE0000000",
        "battery_low": 0,
        "wind_speed_mph": 3,
        "wind_dir": 180,
        "temperature_f": 58.5,
    },
)


def _publisher(env=None):
    client = FakeClient()
    pub = Publisher(load_config(env or {}), client=client)
    pub.start()
    return pub, client


def test_per_field_topics():
    pub, client = _publisher()
    pub.publish_reading(READING)
    assert ("rtldavis/2/temperature_f", "58.5", 0, False) in client.published
    assert ("rtldavis/2/battery_low", "0", 0, False) in client.published
    assert ("rtldavis/2/last_msg", "8200002EE0000000", 0, False) in client.published


def test_custom_prefix():
    pub, client = _publisher({"MQTT_PREFIX": "davis"})
    pub.publish_reading(READING)
    assert "davis/2/temperature_f" in client.topics()


def test_json_message():
    pub, client = _publisher()
    pub.publish_reading(READING)
    payloads = [p for t, p, _, _ in client.published if t == "rtldavis/2"]
    assert len(payloads) == 1
    assert json.loads(payloads[0]) == {"id": 2, "type": 8, **READING.fields}


def test_lwt_and_availability():
    pub, client = _publisher()
    assert client.will == ("rtldavis/availability", "offline", 1, True)
    pub.set_available(True)
    assert client.published[-1] == ("rtldavis/availability", "online", 1, True)
    pub.set_available(False)
    assert client.published[-1] == ("rtldavis/availability", "offline", 1, True)


def test_start_configures_client():
    _, client = _publisher(
        {
            "MQTT_HOST": "broker",
            "MQTT_PORT": "1884",
            "MQTT_USERNAME": "u",
            "MQTT_TLS": "true",
        }
    )
    assert client.calls == [
        "auth:u",
        "tls",
        "reconnect:1-60",
        "connect:broker:1884",
        "loop_start",
    ]


def test_reconnect_republishes_availability():
    pub, client = _publisher()
    pub.set_available(True)
    client.published.clear()
    client.on_connect(client, None, None, 0, None)
    assert client.published == [("rtldavis/availability", "online", 1, True)]


def test_publish_while_disconnected_does_not_raise():
    pub, client = _publisher()
    client.connected = False
    pub.publish_reading(READING)
    assert client.published == []


def test_discovery_off_by_default():
    pub, client = _publisher()
    pub.publish_reading(READING)
    assert not any(t.startswith("homeassistant/") for t in client.topics())


def test_discovery_sent_on_connect_for_configured_transmitters():
    _pub, client = _publisher({"HA_DISCOVERY": "true", "RTLDAVIS_TRANSMITTERS": "1,3"})
    client.on_connect(client, None, None, 0, None)
    disc = [p for p in client.published if p[0].startswith("homeassistant/")]
    assert {t.split("/")[2] for t, *_ in disc} == {"rtldavis_0", "rtldavis_2"}
    assert all(qos == 1 and retain for _, _, qos, retain in disc)


def test_discovery_resent_on_every_reconnect():
    _pub, client = _publisher({"HA_DISCOVERY": "true"})
    client.on_connect(client, None, None, 0, None)
    first = len(client.published)
    client.published.clear()
    client.on_connect(client, None, None, 0, None)
    assert len(client.published) == first


def test_readings_do_not_publish_discovery():
    pub, client = _publisher({"HA_DISCOVERY": "true"})
    pub.publish_reading(READING)
    assert not any(t.startswith("homeassistant/") for t in client.topics())


def test_connect_cannot_publish_stale_offline_after_online():
    """on_connect (network thread) must not overwrite a newer 'online'."""
    pub, client = _publisher()
    original_publish = client.publish
    fired = []

    def publish(topic, payload=None, qos=0, retain=False):
        # Simulate the main thread going online while on_connect is mid-publish.
        if topic == "rtldavis/availability" and not fired:
            fired.append(1)
            threading.Thread(target=pub.set_available, args=(True,)).start()
            time.sleep(0.2)
        return original_publish(topic, payload, qos, retain)

    client.publish = publish
    client.on_connect(client, None, None, 0, None)
    time.sleep(0.3)
    avail = [p for t, p, *_ in client.published if t == "rtldavis/availability"]
    assert avail[-1] == "online"


def test_stop_publishes_offline_then_disconnects():
    pub, client = _publisher()
    pub.stop()
    assert client.published[-1] == ("rtldavis/availability", "offline", 1, True)
    assert client.calls[-2:] == ["disconnect", "loop_stop"]
