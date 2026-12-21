"""Test doubles shared by publisher and runner tests."""

from dataclasses import dataclass, field

import paho.mqtt.client as mqtt


@dataclass
class _Info:
    rc: int


@dataclass
class FakeClient:
    """Records what Publisher does with a paho client."""

    connected: bool = True
    published: list[tuple[str, str, int, bool]] = field(default_factory=list)
    will: tuple | None = None
    calls: list[str] = field(default_factory=list)
    on_connect: object = None

    def will_set(self, topic, payload, qos=0, retain=False):
        self.will = (topic, payload, qos, retain)

    def username_pw_set(self, username, password=None):
        self.calls.append(f"auth:{username}")

    def tls_set(self, *args, **kwargs):
        self.calls.append("tls")

    def reconnect_delay_set(self, min_delay, max_delay):
        self.calls.append(f"reconnect:{min_delay}-{max_delay}")

    def connect_async(self, host, port=1883, *args, **kwargs):
        self.calls.append(f"connect:{host}:{port}")

    def loop_start(self):
        self.calls.append("loop_start")

    def loop_stop(self):
        self.calls.append("loop_stop")

    def disconnect(self):
        self.calls.append("disconnect")

    def publish(self, topic, payload=None, qos=0, retain=False):
        if not self.connected and qos == 0:
            return _Info(mqtt.MQTT_ERR_NO_CONN)
        self.published.append((topic, payload, qos, retain))
        return _Info(mqtt.MQTT_ERR_SUCCESS)

    def topics(self):
        return [p[0] for p in self.published]
