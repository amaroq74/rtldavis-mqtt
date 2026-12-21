"""Configuration from environment variables."""

from collections.abc import Mapping
from dataclasses import dataclass

from .decoder import STATIONS

REGIONS = ("US", "EU", "NZ")
LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")
_TRUE = {"1", "true", "yes", "on"}
_FALSE = {"0", "false", "no", "off"}


@dataclass(frozen=True)
class Config:
    rtldavis_bin: str = "/usr/local/bin/rtldavis"
    rtldavis_device: str = "0"
    rtldavis_transmitters: tuple[int, ...] = (1,)
    rtldavis_region: str = "US"
    rtldavis_gain: int = 0
    rtldavis_ppm: int = 0
    rtldavis_station: str = "pro2"
    mqtt_host: str = "localhost"
    mqtt_port: int = 1883
    mqtt_username: str | None = None
    mqtt_password: str | None = None
    mqtt_tls: bool = False
    mqtt_prefix: str = "rtldavis"
    mqtt_client_id: str = "rtldavis-mqtt"
    ha_discovery: bool = False
    ha_discovery_prefix: str = "homeassistant"
    watchdog_sync_s: float = 150.0
    watchdog_data_s: float = 90.0
    log_level: str = "INFO"


def _int(env: Mapping[str, str], name: str, default: int) -> int:
    raw = env.get(name)
    if raw is None:
        return default
    try:
        return int(raw)
    except ValueError:
        raise ValueError(f"{name} must be an integer, got {raw!r}") from None


def _positive_float(env: Mapping[str, str], name: str, default: float) -> float:
    raw = env.get(name)
    if raw is None:
        return default
    try:
        value = float(raw)
    except ValueError:
        raise ValueError(f"{name} must be a number, got {raw!r}") from None
    if value <= 0:
        raise ValueError(f"{name} must be > 0, got {raw!r}")
    return value


def _bool(env: Mapping[str, str], name: str, default: bool) -> bool:
    raw = env.get(name)
    if raw is None:
        return default
    if raw.strip().lower() in _TRUE:
        return True
    if raw.strip().lower() in _FALSE:
        return False
    raise ValueError(f"{name} must be true/false, got {raw!r}")


def _choice(
    env: Mapping[str, str],
    name: str,
    default: str,
    choices: tuple[str, ...],
    upper: bool,
) -> str:
    raw = env.get(name)
    if raw is None:
        return default
    value = raw.strip().upper() if upper else raw.strip().lower()
    if value not in choices:
        raise ValueError(f"{name} must be one of {', '.join(choices)}, got {raw!r}")
    return value


def _transmitters(env: Mapping[str, str]) -> tuple[int, ...]:
    raw = env.get("RTLDAVIS_TRANSMITTERS")
    if raw is None:
        return (1,)
    try:
        channels = tuple(sorted({int(part) for part in raw.split(",")}))
    except ValueError:
        raise ValueError(
            f"RTLDAVIS_TRANSMITTERS must be a comma list of channels 1-8, got {raw!r}"
        ) from None
    if not channels or any(not 1 <= c <= 8 for c in channels):
        raise ValueError(f"RTLDAVIS_TRANSMITTERS channels must be 1-8, got {raw!r}")
    return channels


def _str(env: Mapping[str, str], name: str, default: str | None) -> str | None:
    raw = env.get(name)
    return default if raw is None or raw == "" else raw


def load_config(environ: Mapping[str, str]) -> Config:
    """Build a Config from environment variables; raise ValueError naming a bad variable."""
    d = Config()
    return Config(
        rtldavis_bin=_str(environ, "RTLDAVIS_BIN", d.rtldavis_bin),
        rtldavis_device=_str(environ, "RTLDAVIS_DEVICE", d.rtldavis_device),
        rtldavis_transmitters=_transmitters(environ),
        rtldavis_region=_choice(
            environ, "RTLDAVIS_REGION", d.rtldavis_region, REGIONS, upper=True
        ),
        rtldavis_gain=_int(environ, "RTLDAVIS_GAIN", d.rtldavis_gain),
        rtldavis_ppm=_int(environ, "RTLDAVIS_PPM", d.rtldavis_ppm),
        rtldavis_station=_choice(
            environ, "RTLDAVIS_STATION", d.rtldavis_station, STATIONS, upper=False
        ),
        mqtt_host=_str(environ, "MQTT_HOST", d.mqtt_host),
        mqtt_port=_int(environ, "MQTT_PORT", d.mqtt_port),
        mqtt_username=_str(environ, "MQTT_USERNAME", None),
        mqtt_password=_str(environ, "MQTT_PASSWORD", None),
        mqtt_tls=_bool(environ, "MQTT_TLS", d.mqtt_tls),
        mqtt_prefix=_str(environ, "MQTT_PREFIX", d.mqtt_prefix),
        mqtt_client_id=_str(environ, "MQTT_CLIENT_ID", d.mqtt_client_id),
        ha_discovery=_bool(environ, "HA_DISCOVERY", d.ha_discovery),
        ha_discovery_prefix=_str(environ, "HA_DISCOVERY_PREFIX", d.ha_discovery_prefix),
        watchdog_sync_s=_positive_float(environ, "WATCHDOG_SYNC_S", d.watchdog_sync_s),
        watchdog_data_s=_positive_float(environ, "WATCHDOG_DATA_S", d.watchdog_data_s),
        log_level=_choice(environ, "LOG_LEVEL", d.log_level, LOG_LEVELS, upper=True),
    )


def rtldavis_argv(cfg: Config) -> list[str]:
    """Command line for the rtldavis binary (same argument order as the legacy wrapper)."""
    mask = sum(1 << (c - 1) for c in cfg.rtldavis_transmitters)
    return [
        cfg.rtldavis_bin,
        "-tf",
        cfg.rtldavis_region,
        "-gain",
        str(cfg.rtldavis_gain),
        "-d",
        cfg.rtldavis_device,
        "-tr",
        str(mask),
        "-ppm",
        str(cfg.rtldavis_ppm),
    ]
