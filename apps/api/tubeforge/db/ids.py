"""UUIDv7 identifiers (DATABASE_SCHEMA §0: time-ordered, generated in the application)."""

from __future__ import annotations

import os
import threading
import time
import uuid

_lock = threading.Lock()
_last_ms = 0
_counter = 0


def uuid7() -> uuid.UUID:
    """RFC 9562 UUIDv7: 48-bit Unix ms | version 7 | 12-bit counter | variant 10 | 62 random bits.

    Within one process the ids strictly increase (RFC 9562 §6.2, method 1): in the same millisecond,
    or if the clock goes back, the 12-bit counter goes up by one instead of being random; when it is
    full, the timestamp moves on by a millisecond. A coarse clock (Windows: about 15 ms) can no
    longer put rows made one after the other in a random order.
    """
    global _last_ms, _counter
    with _lock:
        ms = time.time_ns() // 1_000_000
        if ms > _last_ms:
            _last_ms, _counter = ms, int.from_bytes(os.urandom(2), "big") & 0x7FF  # room to count up
        else:
            _counter += 1
            if _counter > 0xFFF:
                _last_ms, _counter = _last_ms + 1, 0
        ms, rand_a = _last_ms, _counter
    rand_b = int.from_bytes(os.urandom(8), "big") & ((1 << 62) - 1)
    value = ((ms & ((1 << 48) - 1)) << 80) | (0x7 << 76) | (rand_a << 64) | (0b10 << 62) | rand_b
    return uuid.UUID(int=value)
