"""rtldavis-mqtt: Davis ISS receiver (rtldavis) to MQTT bridge."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("rtldavis-mqtt")
except PackageNotFoundError:  # running from a source tree without install
    __version__ = "0.0.0"
