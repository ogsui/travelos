"""Time-sortable, monotonic UUIDv7 identifiers (RFC 9562)."""

from __future__ import annotations

import secrets
import threading
import time
from uuid import UUID

_MAX_RANDOM_B = (1 << 62) - 1
_MAX_RAND_A = (1 << 12) - 1
_LOCK = threading.Lock()
_LAST_MS = -1
_LAST_INPUT_MS = -1
_RAND_A = 0


def uuid7(now_ns: int | None = None) -> UUID:
    """Return a UUIDv7 whose lexicographic order follows creation order.

    Uses RFC 9562's monotonic ``rand_a`` counter for IDs generated within the
    same millisecond, so consecutive audit rows or events never sort backwards
    when written in the same transaction. On millisecond rollover the counter
    is reseeded; if the counter overflows, the millisecond advances by one and
    later calls whose requested millisecond has caught up continue that
    counter instead of reseeding it backwards. An explicitly earlier timestamp
    (for example a backfill) starts a fresh millisecond.
    """

    global _LAST_INPUT_MS, _LAST_MS, _RAND_A
    with _LOCK:
        milliseconds = (time.time_ns() if now_ns is None else now_ns) // 1_000_000
        if _LAST_INPUT_MS <= milliseconds <= _LAST_MS:
            # The clock caught up with a millisecond advanced by counter
            # overflow, or stayed on the same requested millisecond: keep the
            # counter moving forward without reseeding.
            _LAST_INPUT_MS = milliseconds
            if _RAND_A >= _MAX_RAND_A:
                _LAST_MS += 1
                _RAND_A = 0
            else:
                _RAND_A += 1
        else:
            _LAST_INPUT_MS = milliseconds
            _LAST_MS = milliseconds
            _RAND_A = secrets.randbits(12)
        rand_a = _RAND_A
        milliseconds = _LAST_MS
    value = (milliseconds & ((1 << 48) - 1)) << 80
    value |= 0b0111 << 76
    value |= rand_a << 64
    value |= 0b10 << 62
    value |= secrets.randbits(62) & _MAX_RANDOM_B
    return UUID(int=value)


def uuid7_from_timestamp(milliseconds: int) -> UUID:
    """Return a UUIDv7 with a fixed timestamp (test/backfill helper)."""

    return uuid7(milliseconds * 1_000_000)
