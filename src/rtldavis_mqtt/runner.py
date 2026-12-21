"""Supervise rtldavis and feed its packets to the publisher."""

import argparse
import logging
import os
import queue
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable

from . import __version__
from .config import Config, load_config, rtldavis_argv
from .decoder import decode_packet
from .parser import parse_line
from .publisher import Publisher

_LOGGER = logging.getLogger(__name__)

BACKOFF_START_S = 5
BACKOFF_MAX_S = 60
_POLL_S = 0.25
_EOF = None


def _pump(stream, lines: queue.Queue) -> None:
    for line in stream:
        lines.put(line.rstrip("\n"))
    lines.put(_EOF)


class Runner:
    def __init__(
        self,
        cfg: Config,
        publisher: Publisher,
        sleep: Callable[[float], None] | None = None,
    ) -> None:
        self._cfg = cfg
        self._publisher = publisher
        # A plain flag: the signal handler must not take locks (Event.set does).
        self.stopping = False
        self._sleep = sleep or self._interruptible_sleep
        self._child: subprocess.Popen | None = None
        self._online = False

    def request_stop(self) -> None:
        self.stopping = True

    def _interruptible_sleep(self, seconds: float) -> None:
        end = time.monotonic() + seconds
        while not self.stopping and (remaining := end - time.monotonic()) > 0:
            time.sleep(min(_POLL_S, remaining))

    def _on_signal(self, signum, frame) -> None:
        self.stopping = True

    def _set_online(self, online: bool) -> None:
        if online != self._online:
            self._online = online
            self._publisher.set_available(online)

    def _run_child(self) -> bool:
        """Run rtldavis once until it exits, goes silent or we stop. Return True if any packet arrived."""
        argv = rtldavis_argv(self._cfg)
        _LOGGER.info("Starting %s", " ".join(argv))
        self._child = subprocess.Popen(
            argv,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
            bufsize=1,
        )
        lines: queue.Queue = queue.Queue()
        threading.Thread(
            target=_pump, args=(self._child.stdout, lines), daemon=True
        ).start()

        got_packet = False
        last_packet = time.monotonic()
        try:
            while not self.stopping:
                timeout = (
                    self._cfg.watchdog_data_s
                    if got_packet
                    else self._cfg.watchdog_sync_s
                )
                if time.monotonic() - last_packet > timeout:
                    _LOGGER.warning(
                        "No packets for %.0f s, restarting rtldavis", timeout
                    )
                    break
                try:
                    line = lines.get(timeout=_POLL_S)
                except queue.Empty:
                    continue
                if line is _EOF:
                    try:
                        code = self._child.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        code = "still running"
                    _LOGGER.warning("rtldavis output ended (exit code: %s)", code)
                    break
                packet = parse_line(line)
                if packet is None:
                    _LOGGER.debug("rtldavis: %s", line)
                    continue
                try:
                    reading = decode_packet(packet, self._cfg.rtldavis_station)
                    _LOGGER.debug(
                        "Packet %s from transmitter %d",
                        reading.fields["last_msg"],
                        reading.transmitter_id,
                    )
                    self._publisher.publish_reading(reading)
                except Exception:
                    _LOGGER.exception("Failed to handle packet line: %s", line)
                    continue
                self._set_online(True)
                got_packet = True
                last_packet = time.monotonic()
        finally:
            self._kill_child()
        return got_packet

    def _kill_child(self) -> None:
        child, self._child = self._child, None
        if child is None or child.poll() is not None:
            return
        # rtldavis handles SIGINT (closes the dongle cleanly), not SIGTERM.
        child.send_signal(signal.SIGINT)
        try:
            child.wait(timeout=5)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()

    def run(self) -> int:
        previous = {
            sig: signal.signal(sig, self._on_signal)
            for sig in (signal.SIGTERM, signal.SIGINT)
        }
        try:
            self._publisher.start()
            backoff = BACKOFF_START_S
            while not self.stopping:
                if self._run_child():
                    backoff = BACKOFF_START_S
                self._set_online(False)
                if self.stopping:
                    break
                _LOGGER.info("Restarting rtldavis in %d s", backoff)
                self._sleep(backoff)
                backoff = min(backoff * 2, BACKOFF_MAX_S)
        finally:
            self._kill_child()
            self._publisher.stop()
            for sig, handler in previous.items():
                signal.signal(sig, handler)
        return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="rtldavis-mqtt", description="Davis ISS (rtldavis) to MQTT bridge"
    )
    parser.add_argument("--version", action="version", version=__version__)
    parser.parse_args(argv)
    try:
        cfg = load_config(os.environ)
    except ValueError as err:
        print(f"Configuration error: {err}", file=sys.stderr)
        return 2
    logging.basicConfig(
        level=cfg.log_level, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    return Runner(cfg, Publisher(cfg)).run()


if __name__ == "__main__":
    sys.exit(main())
