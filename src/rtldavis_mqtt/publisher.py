"""Publish readings to MQTT."""

import json
import logging
import threading

import paho.mqtt.client as mqtt

from .config import Config
from .decoder import Reading
from .discovery import discovery_messages

_LOGGER = logging.getLogger(__name__)


class Publisher:
    def __init__(self, cfg: Config, client: mqtt.Client | None = None) -> None:
        self._cfg = cfg
        self._client = client or mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2, client_id=cfg.mqtt_client_id
        )
        self._availability_topic = f"{cfg.mqtt_prefix}/availability"
        self._online = False
        self._lock = threading.Lock()  # paho's network thread vs. the main thread

    def start(self) -> None:
        cfg, client = self._cfg, self._client
        client.will_set(self._availability_topic, "offline", qos=1, retain=True)
        if cfg.mqtt_username:
            client.username_pw_set(cfg.mqtt_username, cfg.mqtt_password)
        if cfg.mqtt_tls:
            client.tls_set()
        client.reconnect_delay_set(1, 60)
        client.on_connect = self._on_connect
        client.connect_async(cfg.mqtt_host, cfg.mqtt_port)
        client.loop_start()

    def _on_connect(self, client, userdata, flags, reason_code, properties) -> None:
        _LOGGER.info(
            "Connected to MQTT %s:%s (%s)",
            self._cfg.mqtt_host,
            self._cfg.mqtt_port,
            reason_code,
        )
        # The broker may have published our LWT, or lost retained messages,
        # while we were away: restate availability and discovery.
        with self._lock:
            self._publish_availability()
        if self._cfg.ha_discovery:
            for channel in self._cfg.rtldavis_transmitters:
                for topic, payload in discovery_messages(self._cfg, channel - 1):
                    self._client.publish(topic, payload, qos=1, retain=True)

    def _publish_availability(self) -> None:
        self._client.publish(
            self._availability_topic,
            "online" if self._online else "offline",
            qos=1,
            retain=True,
        )

    def set_available(self, online: bool) -> None:
        with self._lock:
            self._online = online
            self._publish_availability()

    def _publish(self, topic: str, payload: str, retain: bool = False) -> None:
        info = self._client.publish(topic, payload, qos=0, retain=retain)
        if info.rc != mqtt.MQTT_ERR_SUCCESS:
            _LOGGER.debug("Dropped %s (rc=%s)", topic, info.rc)

    def publish_reading(self, reading: Reading) -> None:
        tid = reading.transmitter_id
        base = f"{self._cfg.mqtt_prefix}/{tid}"
        for field, value in reading.fields.items():
            self._publish(f"{base}/{field}", str(value))
        self._publish(
            base, json.dumps({"id": tid, "type": reading.msg_type, **reading.fields})
        )

    def stop(self) -> None:
        self.set_available(False)
        self._client.disconnect()
        self._client.loop_stop()
