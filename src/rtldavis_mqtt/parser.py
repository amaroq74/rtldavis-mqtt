"""Extract Davis packets from rtldavis log output.

rtldavis logs every accepted packet with Go's ``log.Lmicroseconds`` prefix as::

    HH:MM:SS.uuuuuu <HEX> <n> <n> <n> <n> <n> msg.ID=<id>

Every other line (hops, duplicates, missed packets, init messages) is ignored.
"""

import re

_PACKET = re.compile(
    r"\s([0-9A-F]{16})(?:[0-9A-F]{4})?\s+\d+ \d+ \d+ \d+ \d+ msg\.ID=\d+"
)


def parse_line(line: str) -> bytes | None:
    """Return the 8 packet bytes of a packet line, or None for any other line."""
    match = _PACKET.search(line)
    if match is None:
        return None
    return bytes.fromhex(match.group(1))
