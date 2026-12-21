# rtldavis-mqtt Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A public, pre-built Docker image (`ghcr.io/amaroq74/rtldavis-mqtt`) that runs the rtldavis SDR receiver for Davis ISS weather stations and publishes decoded readings to MQTT, replacing `/amaroq/hass/docker/rtldavis/` (`pyrtldavis.py` + a 1 GB golang image).

**Architecture:** A Python package supervises the `rtldavis` Go binary as a subprocess, parses its packet log lines, decodes the 8-byte Davis packets with a pure decoder, and publishes per-field topics (backward compatible), a JSON message per packet, a retained availability topic, and optional Home Assistant MQTT discovery. A multi-stage Dockerfile builds rtldavis from the user's fork at a pinned commit and ships only the binary + Python runtime.

**Tech Stack:** Python 3.14, paho-mqtt 2.x, pytest, ruff; Go 1.27 (build stage only); Debian trixie (`golang:1.27-trixie` builder, `python:3.14-slim-trixie` runtime, `librtlsdr0`); GitHub Actions + buildx → GHCR (amd64, arm64).

**Spec:** Decisions from the 2026-12-20 discussion, recorded in "Decisions" below. Legacy behaviour to preserve is `/amaroq/hass/docker/rtldavis/pyrtldavis.py` (git: amaroq74/hass).

## Decisions

- Repo `amaroq74/rtldavis-mqtt` (public), local checkout `~/projects/rtldavis-mqtt`. License GPL-3.0 (same as rtldavis and all the user's repos).
- rtldavis source: `github.com/amaroq74/rtldavis` pinned to `4d94c69f53d8abf33d51df4a1c11de8f77d39c12` (carries the `-d <serial>` fix). **No upstream PR** to lheijst.
- Publish **every** field the ISS sends.
- Keep legacy per-field topics `<prefix>/<id>/<field>` so `/amaroq/hass/config/mqtt.yaml` keeps working unchanged. HA discovery is **optional, off by default**.
- Configuration by environment variables only (Docker is the use case).

## Global Constraints

- Python `>=3.14`; runtime dependency `paho-mqtt>=2.1,<3` only. Dev: `pytest`, `ruff` (`target-version = "py314"`, matching hass-satpasses).
- Package `rtldavis_mqtt` under `src/`, console script `rtldavis-mqtt = rtldavis_mqtt.runner:main`, version `0.1.0` in `pyproject.toml` (single source; `rtldavis_mqtt.__version__` reads it via `importlib.metadata`).
- Topic field names are exactly the legacy ones: `last_msg, battery_low, wind_speed_mph, wind_dir, scap_volt, uv_index, rain_interval_s, rain_rate_mmph, solar_radiation, temperature_f, wind_gust_mph, humidity, rain_tips`.
- `<id>` in topics is the 0-based transmitter ID from the packet (`byte0 & 0x7`); Davis "channel N" = ID N−1 (the user's ISS is channel 3 → ID 2).
- Payloads: numbers as plain text (`str(value)`; floats rounded to 2 dp), `battery_low` as `0`/`1`, `last_msg` as upper-case hex. Not retained, except availability.
- Container runs as a non-root user; the compose file sets `user: 990:990` + `group_add: [961]`, so nothing may require writing outside `/tmp`.
- No secrets in the repo; MQTT credentials only via env.

## Review Focus

1. **rtldavis exits or the dongle is unplugged** → the wrapper restarts rtldavis with backoff (5 s, doubling to 60 s), publishes `offline` while it's down, and never exits on its own. Test: Task 5 `test_restarts_after_child_exit`.
2. **Broker unreachable at start or drops mid-run** → no crash; paho reconnects (`reconnect_delay_set(1, 60)`), readings published while disconnected are dropped, not queued forever. Test: Task 4 `test_publish_while_disconnected_does_not_raise`.
3. **Non-packet lines that contain hex** (`duplicate packet: …`, `undefined: …`, `TESTFREQ …`, `Hop: …`) → ignored, never decoded. Test: Task 1 `test_ignores_non_packet_lines`.
4. **Sub-zero temperatures** → signed decoding (legacy bug: −10 °F decoded as ~409 °F). Test: Task 2 `test_temperature_negative`.
5. **`docker stop` (SIGTERM)** → child killed, `offline` published, exit code 0 well inside Docker's 10 s grace. Test: Task 5 `test_sigterm_publishes_offline_and_exits`.

---

## File Structure

```
pyproject.toml                    package metadata, deps, ruff/pytest config
LICENSE                           GPL-3.0 text
README.md                         usage, env vars, topics, HA example
Dockerfile, .dockerignore         multi-stage image
src/rtldavis_mqtt/__init__.py     __version__
src/rtldavis_mqtt/parser.py       rtldavis log line -> packet bytes
src/rtldavis_mqtt/decoder.py      packet bytes -> Reading
src/rtldavis_mqtt/config.py       env -> Config, rtldavis argv
src/rtldavis_mqtt/publisher.py    Reading -> MQTT (topics, JSON, availability)
src/rtldavis_mqtt/discovery.py    HA discovery payloads
src/rtldavis_mqtt/runner.py       subprocess supervision, watchdog, signals, main()
tests/fixtures/rtldavis_sample.log   real rtldavis output captured from the user's station
tests/legacy_decode.py            legacy pyrtldavis decoding, verbatim logic, for golden tests
tests/fake_rtldavis.py            stub binary that replays a log file
tests/test_*.py
.github/workflows/ci.yml, release.yml, .github/dependabot.yml
```

---

### Task 1: Scaffold + line parser

**Files:**
- Create: `pyproject.toml`, `LICENSE`, `.gitignore`, `src/rtldavis_mqtt/__init__.py`, `src/rtldavis_mqtt/parser.py`, `tests/fixtures/rtldavis_sample.log`, `tests/test_parser.py`

**Interfaces:**
- Produces: `parse_line(line: str) -> bytes | None` — returns the 8 packet bytes for a normal packet line, else `None`.

- [ ] **Step 1: Capture real output.** Ask the user to run `!sudo docker logs rtldavis --since 30m > /tmp/rtldavis.log` (the legacy wrapper prints rtldavis lines as `Got Extra: …` and packets as `Got Bytes: … Data: <HEX>`). Build `tests/fixtures/rtldavis_sample.log` from it, keeping rtldavis' own line format `HH:MM:SS.uuuuuu <HEX16> n n n n n msg.ID=N` (reconstruct packet lines from `Got Bytes` data if needed), plus at least one each of: `Hop: …`, `duplicate packet: <HEX>`, `ID:2 packet missed (…)`, `Init channels: …`. Aim for ≥200 packet lines covering message types 2–14 seen at the station.
- [ ] **Step 2: Write failing tests** in `tests/test_parser.py`:
  - `test_parses_packet_line`: `parse_line("02:35:59.123456 A00604C1A2B0FFFF 12 0 0 0 0 msg.ID=2") == bytes.fromhex("A00604C1A2B0FFFF")`
  - `test_ignores_non_packet_lines`: `None` for `"02:35:59.1 duplicate packet: A00604C1A2B0FFFF"`, `"02:35:59.1 Hop: {...}"`, `"02:35:59.1 ID:2 packet missed (3), missed per freq: [0 1]"`, `""`, `"garbage"`.
  - `test_fixture_packet_count`: count of non-`None` over the fixture equals the number of `msg.ID=` lines in it.
- [ ] **Step 3: Run** `pytest tests/test_parser.py -v` → FAIL (module missing).
- [ ] **Step 4: Implement** `parse_line` with one regex: `r"\s([0-9A-F]{16})(?:[0-9A-F]{4})?\s+\d+ \d+ \d+ \d+ \d+ msg\.ID=\d+"` (tolerate a trailing 2-byte CRC if present; return the first 8 bytes). Scaffold `pyproject.toml` per Global Constraints (hatchling build backend, `[tool.pytest.ini_options] testpaths = ["tests"]`, `pythonpath = ["src"]`).
- [ ] **Step 5: Run** `pytest -v && ruff check .` → all pass.
- [ ] **Step 6: Commit** `git init && git add -A && git commit -m "Scaffold package and rtldavis line parser"`.

### Task 2: Packet decoder

**Files:**
- Create: `src/rtldavis_mqtt/decoder.py`, `tests/legacy_decode.py`, `tests/test_decoder.py`

**Interfaces:**
- Consumes: `parse_line` (Task 1) in the golden test.
- Produces:
  ```python
  @dataclass(frozen=True)
  class Reading:
      transmitter_id: int          # byte0 & 0x7
      msg_type: int                # byte0 >> 4
      fields: dict[str, float | int | str]   # legacy field names, see Global Constraints
  def decode_packet(data: bytes, station: str = "pro2") -> Reading   # station: "pro2" | "vue"
  ```
  Raises `ValueError` if `len(data) != 8`.

- [ ] **Step 1: Copy legacy logic** into `tests/legacy_decode.py` as `legacy_decode(hexstr: str) -> dict[str, float|int|str]`, lifting the body of the `if 'msg.ID' in line …` block from `pyrtldavis.py` verbatim, with each `client.publish(f"{PREFIX}/{deviceId}/X", v)` turned into `out["X"] = v`.
- [ ] **Step 2: Write failing tests** in `tests/test_decoder.py`:
  - `test_matches_legacy_on_fixture`: for every fixture packet, `decode_packet(b).fields` equals `legacy_decode(b.hex().upper())` with floats compared via `pytest.approx(abs=0.01)`, **except** `temperature_f` when the signed value is negative.
  - `test_common_fields_every_packet`: every reading has `last_msg`, `battery_low`, `wind_speed_mph`, `wind_dir`.
  - `test_temperature_negative`: `decode_packet(bytes([0x82,0,0,0xF9,0x80,0,0,0])).fields["temperature_f"] == pytest.approx(-10.4)` (0xF980 = −1664; /160).
  - `test_temperature_positive`: bytes `82 00 00 2E E0 …` → `75.0`.
  - `test_wind_dir_pro2_zero_is_360` and `test_wind_dir_vue`: Vue uses `round(byte2 * 360 / 255)`; byte2 = 0 → 360 for both.
  - `test_uv_solar_rain_sentinels`: byte3 == 0xFF → `uv_index == 0`, `solar_radiation == 0`, `rain_rate_mmph == 0` and `rain_interval_s == 0`.
  - `test_rejects_wrong_length`: `decode_packet(b"\x00"*7)` raises `ValueError`.
- [ ] **Step 3: Run** `pytest tests/test_decoder.py -v` → FAIL.
- [ ] **Step 4: Implement** `decode_packet`, porting the legacy formulas with two changes only: temperature is `int.from_bytes(data[3:5], "big", signed=True) / 160`; `station="vue"` switches wind direction to `round(byte2 * 360 / 255)`. Round floats to 2 dp. `last_msg = data.hex().upper()`.
- [ ] **Step 5: Run** `pytest -v && ruff check .` → pass.
- [ ] **Step 6: Commit** `"Add Davis packet decoder with legacy golden tests"`.

### Task 3: Configuration

**Files:**
- Create: `src/rtldavis_mqtt/config.py`, `tests/test_config.py`

**Interfaces:**
- Produces:
  ```python
  @dataclass(frozen=True)
  class Config: ...   # one attribute per env var below, snake_case of the name without prefix
  def load_config(environ: Mapping[str, str]) -> Config      # raises ValueError with the var name on bad input
  def rtldavis_argv(cfg: Config) -> list[str]
  ```

| Env var | Default | Notes |
|---|---|---|
| `RTLDAVIS_BIN` | `/usr/local/bin/rtldavis` | |
| `RTLDAVIS_DEVICE` | `0` | dongle serial or index → `-d` |
| `RTLDAVIS_TRANSMITTERS` | `1` | comma list of Davis channels 1–8 → `-tr` bitmask |
| `RTLDAVIS_REGION` | `US` | `US`/`EU`/`NZ` → `-tf` |
| `RTLDAVIS_GAIN` | `0` | tenths of dB, 0 = auto → `-gain` |
| `RTLDAVIS_PPM` | `0` | → `-ppm` |
| `RTLDAVIS_STATION` | `pro2` | `pro2`/`vue` (decoder) |
| `MQTT_HOST` / `MQTT_PORT` | `localhost` / `1883` | |
| `MQTT_USERNAME` / `MQTT_PASSWORD` | unset | |
| `MQTT_TLS` | `false` | |
| `MQTT_PREFIX` | `rtldavis` | |
| `MQTT_CLIENT_ID` | `rtldavis-mqtt` | |
| `HA_DISCOVERY` | `false` | |
| `HA_DISCOVERY_PREFIX` | `homeassistant` | |
| `WATCHDOG_SYNC_S` / `WATCHDOG_DATA_S` | `150` / `90` | no-packet timeout before first packet / after |
| `LOG_LEVEL` | `INFO` | |

- [ ] **Step 1: Write failing tests:**
  - `test_defaults`: `load_config({})` gives the defaults above.
  - `test_user_station_argv`: env `{RTLDAVIS_DEVICE: "00000020", RTLDAVIS_TRANSMITTERS: "3", RTLDAVIS_REGION: "US", RTLDAVIS_GAIN: "0", RTLDAVIS_PPM: "38"}` → `rtldavis_argv(cfg) == ["/usr/local/bin/rtldavis", "-tf", "US", "-gain", "0", "-d", "00000020", "-tr", "4", "-ppm", "38"]` (exactly the legacy command line).
  - `test_multiple_transmitters_mask`: `"1,3"` → `-tr 5`.
  - `test_bad_values_name_the_variable`: `RTLDAVIS_TRANSMITTERS="9"`, `RTLDAVIS_REGION="XX"`, `MQTT_PORT="abc"`, `RTLDAVIS_STATION="foo"` each raise `ValueError` whose message contains the variable name.
  - `test_bool_parsing`: `true/1/yes/on` vs `false/0/no/off` (case-insensitive) for `MQTT_TLS`, `HA_DISCOVERY`.
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run** `pytest -v && ruff check .` → pass.
- [ ] **Step 5: Commit** `"Add env configuration"`.

### Task 4: MQTT publisher + HA discovery

**Files:**
- Create: `src/rtldavis_mqtt/publisher.py`, `src/rtldavis_mqtt/discovery.py`, `tests/test_publisher.py`, `tests/test_discovery.py`

**Interfaces:**
- Consumes: `Reading` (Task 2), `Config` (Task 3).
- Produces:
  ```python
  class Publisher:
      def __init__(self, cfg: Config, client: paho.mqtt.client.Client | None = None)  # injectable for tests
      def start(self) -> None            # set LWT offline (retained) on <prefix>/availability, connect_async, loop_start
      def set_available(self, online: bool) -> None   # retained "online"/"offline"
      def publish_reading(self, r: Reading) -> None
      def stop(self) -> None             # publish offline, disconnect, loop_stop
  def discovery_messages(cfg: Config, transmitter_id: int) -> list[tuple[str, str]]   # (topic, JSON payload)
  ```

- [ ] **Step 1: Write failing tests** using a fake client that records `publish(topic, payload, qos, retain)` and `will_set(...)`:
  - `test_per_field_topics`: a reading for ID 2 with `temperature_f=58.5` publishes `("rtldavis/2/temperature_f", "58.5", retain=False)`; `battery_low` publishes `"0"`/`"1"`.
  - `test_json_message`: one publish to `rtldavis/2` whose JSON decodes to `{"id": 2, "type": <msg_type>, **fields}`.
  - `test_lwt_and_availability`: `start()` calls `will_set("rtldavis/availability", "offline", retain=True)`; `set_available(True)` publishes retained `"online"`.
  - `test_publish_while_disconnected_does_not_raise`: fake client's `publish` returns rc `MQTT_ERR_NO_CONN`; `publish_reading` logs a debug line and returns.
  - `test_discovery_published_once_per_transmitter`: with `ha_discovery=True`, first reading from ID 2 publishes retained discovery configs; a second reading from ID 2 publishes none.
  - In `test_discovery.py` — `test_discovery_payloads`: one config per field except `last_msg`, topic `homeassistant/sensor/rtldavis_2/<field>/config` (`binary_sensor` for `battery_low`), payload has `state_topic` = the legacy per-field topic, `unique_id` = `rtldavis_2_<field>`, `availability_topic` = `rtldavis/availability`, a shared `device` `{identifiers: ["rtldavis_2"], name: "Davis ISS 2", manufacturer: "Davis Instruments"}`, and `device_class`/`unit_of_measurement`/`state_class` from this table: temperature_f → temperature/°F/measurement; humidity → humidity/%/measurement; wind_speed_mph & wind_gust_mph → wind_speed/mph/measurement; wind_dir → None/°/measurement; rain_rate_mmph → precipitation_intensity/mm/h/measurement; rain_tips → None/None/total_increasing; uv_index → None/UV index/measurement; solar_radiation → irradiance/W/m²/measurement; scap_volt → voltage/V/measurement; rain_interval_s → duration/s/measurement; battery_low → binary_sensor battery (payload_on "1", payload_off "0").
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement** (paho `CallbackAPIVersion.VERSION2`, `reconnect_delay_set(1, 60)`, `tls_set()` when `mqtt_tls`). **Step 4: Run** `pytest -v && ruff check .` → pass.
- [ ] **Step 5: Commit** `"Add MQTT publisher and optional HA discovery"`.

### Task 5: Runner (supervision, watchdog, signals)

**Files:**
- Create: `src/rtldavis_mqtt/runner.py`, `tests/fake_rtldavis.py`, `tests/test_runner.py`

**Interfaces:**
- Consumes: `load_config`, `rtldavis_argv` (Task 3), `parse_line` (Task 1), `decode_packet` (Task 2), `Publisher` (Task 4).
- Produces: `main(argv: list[str] | None = None) -> int` (supports `--version`; builds `Config` from `os.environ` and a real `Publisher`); `class Runner: __init__(self, cfg: Config, publisher: Publisher, sleep: Callable[[float], None] = time.sleep)`, `run() -> int`, `request_stop() -> None`. `run()` installs the SIGTERM/SIGINT handlers itself (so it must be called from the main thread).

- [ ] **Step 1: Write `tests/fake_rtldavis.py`**: replays a log file given by env `FAKE_LOG` line by line (env `FAKE_DELAY` seconds between lines), then sleeps for env `FAKE_HANG_S` or exits with env `FAKE_EXIT` code. Ignores its argv.
- [ ] **Step 2: Write failing tests** (use `RTLDAVIS_BIN=sys.executable` + script path, a fake publisher recording calls, small watchdog values):
  - `test_publishes_every_fixture_packet`: number of `publish_reading` calls equals fixture packet count; `set_available(True)` happens after the first packet, not before.
  - `test_restarts_after_child_exit`: `FAKE_EXIT=1` → child started ≥2 times within the test; `set_available(False)` between runs; backoff starts at 5 s (patch the sleep to record durations: 5, 10, …, capped at 60).
  - `test_watchdog_restarts_silent_child`: `FAKE_LOG` empty, `FAKE_HANG_S=999`, `WATCHDOG_SYNC_S=1` → child is killed and restarted.
  - `test_sigterm_publishes_offline_and_exits`: call `Runner(cfg, fake_publisher).run()` in the test's main thread with `FAKE_HANG_S=999`; a `threading.Timer(1, os.kill, (os.getpid(), signal.SIGTERM))` fires; `run()` returns `0` in < 5 s, the fake publisher's last call is `stop()`, and the fake child's PID is no longer alive.
  - `test_version_flag`: `main(["--version"])` prints `0.1.0` and returns 0.
  - `test_child_stderr_is_logged_not_parsed_twice`: rtldavis writes everything via Go `log` (stderr); the runner merges stderr into stdout and every non-packet line is logged at DEBUG.
- [ ] **Step 3: Run** → FAIL. **Step 4: Implement**: `subprocess.Popen(argv, stdout=PIPE, stderr=STDOUT, text=True, bufsize=1)`; a reader thread feeding a queue so the main loop can enforce the watchdog with `queue.get(timeout=…)`; SIGTERM/SIGINT handlers call `request_stop()`; on stop: `terminate()`, `wait(5)`, then `kill()`; `publisher.stop()`; return 0.
- [ ] **Step 5: Run** `pytest -v && ruff check .` → pass.
- [ ] **Step 6: Commit** `"Add runner with supervision, watchdog and signal handling"`.

### Task 6: Docker image

**Files:**
- Create: `Dockerfile`, `.dockerignore`

**Interfaces:** Image entrypoint `["rtldavis-mqtt"]`; rtldavis at `/usr/local/bin/rtldavis`.

- [ ] **Step 1: Write the Dockerfile:**
  - Stage `build-go`: `FROM golang:1.27-trixie`; `apt-get install -y --no-install-recommends librtlsdr-dev`; `GOBIN=/out go install github.com/amaroq74/rtldavis@4d94c69f53d8abf33d51df4a1c11de8f77d39c12` (`ARG RTLDAVIS_REF` defaulting to that SHA).
  - Stage `build-py`: `FROM python:3.14-slim-trixie`; `pip wheel --no-deps -w /wheels .`
  - Final: `FROM python:3.14-slim-trixie`; `apt-get install -y --no-install-recommends librtlsdr0 && rm -rf /var/lib/apt/lists/*`; copy binary to `/usr/local/bin/rtldavis`; `pip install --no-cache-dir /wheels/*.whl`; `useradd -r -u 1000 rtldavis`; `USER rtldavis`; `WORKDIR /tmp`; `ENTRYPOINT ["rtldavis-mqtt"]`; OCI labels (`org.opencontainers.image.source=https://github.com/amaroq74/rtldavis-mqtt`, `licenses=GPL-3.0-only`).
- [ ] **Step 2: Verify the build** (Claude has no Docker access on this host — the user runs it, or CI in Task 7 does): `docker build -t rtldavis-mqtt:dev . && docker run --rm rtldavis-mqtt:dev --version` prints `0.1.0`; `docker run --rm --entrypoint sh rtldavis-mqtt:dev -c 'ldd /usr/local/bin/rtldavis | grep -c "not found"'` prints `0`; `docker image ls rtldavis-mqtt:dev` shows < 200 MB.
- [ ] **Step 3: Commit** `"Add multi-stage Dockerfile"`.

### Task 7: CI, release, README, publish repo

**Files:**
- Create: `.github/workflows/ci.yml`, `.github/workflows/release.yml`, `.github/dependabot.yml`, `README.md`

- [ ] **Step 1: `ci.yml`** (push + PR): job `test` (setup-python 3.14, `pip install -e . pytest ruff`, `ruff check .`, `pytest -v`); job `docker` (buildx, `push: false`, platforms `linux/amd64,linux/arm64` via qemu, then the `--version` and `ldd` smoke checks from Task 6 on amd64).
- [ ] **Step 2: `release.yml`** (tags `v*`): fail unless tag == `v` + `pyproject.toml` version (same rule as hass-satpasses' release workflow); log in to GHCR with `GITHUB_TOKEN` (`packages: write`); push tags `X.Y.Z`, `X.Y`, `latest`; create a GitHub release.
- [ ] **Step 3: `dependabot.yml`**: weekly for `docker`, `github-actions`, `pip`.
- [ ] **Step 4: README**: what it is, quick start `docker run` + compose example (the user's own service from Task 8 as the example, minus host specifics), env var table (Task 3), topic list with units, HA discovery note, mqtt.yaml example, Davis channel vs ID note, credits (bemasher → lheijst → amaroq74 fork), GPL-3.0.
- [ ] **Step 5: User creates the GitHub repo**: public `amaroq74/rtldavis-mqtt`, description "Davis weather station (ISS) SDR receiver → MQTT, packaged as a Docker image", topics `rtl-sdr, davis, weather-station, mqtt, home-assistant, docker`. Claude has no `gh` here.
- [ ] **Step 6: Push and release**: `git remote add origin https://github.com/amaroq74/rtldavis-mqtt.git && git push -u origin main`; CI green; `git tag v0.1.0 && git push --tags`; release workflow green; set the GHCR package visibility to public (user, GitHub UI — first push defaults to private).

### Task 8: Cutover in amaroq74/hass

**Files:**
- Modify: `/amaroq/hass/docker/docker-compose.yml`, `/amaroq/hass/CLAUDE.md`
- Delete: `/amaroq/hass/docker/rtldavis/` (after verification)

Only one dongle (serial `00000020`) exists, so old and new can't run side by side; the golden tests (Task 2) and the identical argv test (Task 3) are the pre-cutover proof.

- [ ] **Step 1: Record baseline**: `timeout 300 mosquitto_sub -h 172.16.20.1 -v -t 'rtldavis/#' > /tmp/rtldavis_before.txt`.
- [ ] **Step 2: Replace the service:**
  ```yaml
  rtldavis:
    container_name: rtldavis
    image: ghcr.io/amaroq74/rtldavis-mqtt:0.1.0
    restart: always
    devices: [/dev/bus/usb/]
    volumes: [/etc/localtime:/etc/localtime:ro]
    group_add: [961]
    network_mode: host
    user: 990:990
    environment:
      RTLDAVIS_DEVICE: "00000020"
      RTLDAVIS_TRANSMITTERS: "3"
      RTLDAVIS_REGION: US
      RTLDAVIS_GAIN: "0"
      RTLDAVIS_PPM: "38"
      MQTT_HOST: 172.16.20.1
  ```
- [ ] **Step 3: Deploy** (user): `!cd /amaroq/hass/docker && sudo docker compose up -d rtldavis` (never `--remove-orphans`).
- [ ] **Step 4: Verify**: after the ~135 s sync window, `timeout 300 mosquitto_sub … > /tmp/rtldavis_after.txt`; the same set of topics appears, values are in the same ranges as the baseline, `rtldavis/availability` is `online`, and HA's `rtldavis/2/temperature_f`, `humidity`, `battery_low` entities update. Rollback: `git checkout docker/` + `sudo docker compose up -d --build rtldavis`.
- [ ] **Step 5: Clean up**: `git rm -r docker/rtldavis`; in `CLAUDE.md` remove `rtldavis` from the `build:` list and note it uses `ghcr.io/amaroq74/rtldavis-mqtt`.
- [ ] **Step 6: Commit and push** `"rtldavis: switch to rtldavis-mqtt image"`.
