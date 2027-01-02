# rtldavis-mqtt

Get a Davis Instruments wireless weather station (Vantage Pro2 or Vantage Vue) into
Home Assistant over MQTT, using a cheap RTL-SDR dongle. It is a ready-to-run Docker
image that receives the station's outdoor sensor suite (ISS) directly, so no Davis
console, WeatherLink subscription or data logger is needed.

It wraps [rtldavis](https://github.com/lheijst/rtldavis) (the frequency-hopping Davis
receiver), decodes its packets and publishes every field the ISS sends:

- one topic per value (`rtldavis/<id>/temperature_f`, …), easy to use from
  Home Assistant, Node-RED or anything that speaks MQTT,
- a JSON message per packet on `rtldavis/<id>`,
- a retained availability topic `rtldavis/availability` (`online` / `offline`, with LWT),
- optional [Home Assistant MQTT discovery](https://www.home-assistant.io/integrations/mqtt/#mqtt-discovery).

A watchdog restarts the receiver if the dongle stops producing packets, and the
container shuts down cleanly on `docker stop`.

See the [project page](https://amaroq.com/ryan/rtldavis-mqtt/) for a write-up of how it works.

## Quick start

```yaml
services:
  rtldavis:
    image: ghcr.io/amaroq74/rtldavis-mqtt:latest
    restart: unless-stopped
    devices:
      - /dev/bus/usb
    environment:
      RTLDAVIS_DEVICE: "00000020"   # dongle serial (or index)
      RTLDAVIS_TRANSMITTERS: "1"    # Davis channel(s) of your ISS
      RTLDAVIS_REGION: US
      MQTT_HOST: 192.168.1.10
      HA_DISCOVERY: "true"
```

The first packets arrive after rtldavis has synchronised with the ISS hop pattern,
which can take a couple of minutes.

Images are published for `linux/amd64` and `linux/arm64` (Raspberry Pi 4/5 with a
64-bit OS).

The container runs as an unprivileged user and needs read/write access to the USB
device. If you run it as a different user, add the group that owns the dongle
(e.g. `group_add: [plugdev]`, or your distribution's `rtlsdr` group).

## Configuration

| Variable | Default | Description |
|---|---|---|
| `RTLDAVIS_DEVICE` | `0` | RTL-SDR dongle serial number or index |
| `RTLDAVIS_TRANSMITTERS` | `1` | Comma-separated Davis transmitter channels (1–8) to receive |
| `RTLDAVIS_REGION` | `US` | Frequency plan: `US`, `EU` or `NZ` |
| `RTLDAVIS_GAIN` | `0` | Tuner gain in tenths of dB; `0` = automatic |
| `RTLDAVIS_PPM` | `0` | Dongle frequency correction in ppm |
| `RTLDAVIS_STATION` | `pro2` | `pro2` or `vue` (wind-direction encoding differs) |
| `MQTT_HOST` | `localhost` | Broker host |
| `MQTT_PORT` | `1883` | Broker port |
| `MQTT_USERNAME` / `MQTT_PASSWORD` | — | Broker credentials |
| `MQTT_TLS` | `false` | Use TLS to the broker |
| `MQTT_PREFIX` | `rtldavis` | Topic prefix |
| `MQTT_CLIENT_ID` | `rtldavis-mqtt` | MQTT client id |
| `HA_DISCOVERY` | `false` | Publish Home Assistant discovery configs |
| `HA_DISCOVERY_PREFIX` | `homeassistant` | Discovery prefix |
| `WATCHDOG_SYNC_S` | `150` | Restart rtldavis if no packet arrives this many seconds after starting |
| `WATCHDOG_DATA_S` | `90` | Restart rtldavis if packets stop for this many seconds |
| `LOG_LEVEL` | `INFO` | `DEBUG` also logs rtldavis' own output |
| `RTLDAVIS_BIN` | `/usr/local/bin/rtldavis` | Path to the rtldavis binary |

## Topics

`<id>` is the transmitter ID from the packet, which is the Davis **channel minus one**
(an ISS on channel 3 publishes under `rtldavis/2/…`).

Every packet publishes `last_msg` (raw hex), `battery_low` (`0`/`1`),
`wind_speed_mph` and `wind_dir` (degrees, 1–360). Depending on the packet type it
also publishes one of:

| Topic | Unit | Notes |
|---|---|---|
| `temperature_f` | °F | |
| `humidity` | % | |
| `wind_gust_mph` | mph | |
| `rain_tips` | tips | bucket-tip counter, wraps at 128 |
| `rain_rate_mmph` | mm/h | published with `rain_interval_s` (seconds between tips) |
| `uv_index` | UV index | stations with a UV sensor |
| `solar_radiation` | W/m² | stations with a solar sensor |
| `scap_volt` | V | Vue supercapacitor voltage |

### Home Assistant without discovery

```yaml
mqtt:
  sensor:
    - name: Outside Temperature
      state_topic: rtldavis/0/temperature_f
      unit_of_measurement: "°F"
      device_class: temperature
      state_class: measurement
      availability_topic: rtldavis/availability
```

## Development

```bash
pip install -e ".[dev]"
ruff check . && ruff format --check . && pytest
```

## Credits and license

The receiver is [rtldavis](https://github.com/bemasher/rtldavis) by Douglas Hall
(bemasher), extended with multi-transmitter support by
[Luc Heijst](https://github.com/lheijst/rtldavis); this image builds the
[amaroq74 fork](https://github.com/amaroq74/rtldavis), which fixes dongle selection
by serial number. Packet format per the
[DavisRFM69 protocol notes](https://github.com/dekay/DavisRFM69/wiki/Message-Protocol).

GPL-3.0-only, like rtldavis.
