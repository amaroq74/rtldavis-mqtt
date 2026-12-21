"""Stand-in for the rtldavis binary.

Env: FAKE_LOG (file to replay to stdout), FAKE_STDERR (one line written to stderr
first), FAKE_DELAY (seconds between lines), FAKE_HANG_S (sleep after replay),
FAKE_EXIT (exit code), FAKE_PIDFILE (append own PID), FAKE_RAW_HEX (raw bytes
line), FAKE_CLOSE_STDOUT (close stdout/stderr, keep running), FAKE_SIGINT_FILE
(on SIGINT write it and exit). argv is ignored.
"""

import os
import signal
import sys
import time

if marker := os.environ.get("FAKE_SIGINT_FILE"):

    def _on_sigint(signum, frame):
        with open(marker, "w") as f:
            f.write("SIGINT")
        sys.exit(0)

    signal.signal(signal.SIGINT, _on_sigint)

if pidfile := os.environ.get("FAKE_PIDFILE"):
    with open(pidfile, "a") as f:
        f.write(f"{os.getpid()}\n")
if msg := os.environ.get("FAKE_STDERR"):
    print(msg, file=sys.stderr, flush=True)
delay = float(os.environ.get("FAKE_DELAY", "0"))
if log := os.environ.get("FAKE_LOG"):
    with open(log) as f:
        for line in f:
            sys.stdout.write(line)
            sys.stdout.flush()
            if delay:
                time.sleep(delay)
if raw := os.environ.get("FAKE_RAW_HEX"):
    sys.stdout.buffer.write(bytes.fromhex(raw) + b"\n")
    sys.stdout.flush()
if os.environ.get("FAKE_CLOSE_STDOUT"):
    sys.stdout.flush()
    os.close(1)
    os.close(2)
time.sleep(float(os.environ.get("FAKE_HANG_S", "0")))
sys.exit(int(os.environ.get("FAKE_EXIT", "0")))
