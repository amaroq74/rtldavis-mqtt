"""Stand-in for the rtldavis binary.

Env: FAKE_LOG (file to replay to stdout), FAKE_STDERR (one line written to stderr
first), FAKE_DELAY (seconds between lines), FAKE_HANG_S (sleep after replay),
FAKE_EXIT (exit code), FAKE_PIDFILE (append own PID). argv is ignored.
"""

import os
import sys
import time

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
time.sleep(float(os.environ.get("FAKE_HANG_S", "0")))
sys.exit(int(os.environ.get("FAKE_EXIT", "0")))
