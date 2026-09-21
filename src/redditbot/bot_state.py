"""
Shared bot state
────────────────
Lightweight in-process state that the bot loop writes to and the
web UI / health endpoint reads from.  All access is thread-safe.
"""

import threading
import time

_lock = threading.Lock()

# Timestamp (seconds since epoch) of the last time the bot's stream
# loop processed a comment (including keep-alive None items from PRAW).
# None means the bot hasn't started iterating yet.
_last_heartbeat: float | None = None

# How long (seconds) without a heartbeat before we consider the bot stalled.
HEARTBEAT_TIMEOUT = 120  # PRAW streams emit None keep-alives every ~30 s


def tick() -> None:
    """Called by the bot loop on every stream iteration to record liveness."""
    global _last_heartbeat
    with _lock:
        _last_heartbeat = time.monotonic()


def status() -> dict:
    """
    Return a dict describing the bot's current liveness:
      - ok (bool): True if the bot is running and not stalled
      - last_heartbeat_seconds_ago (float | None): seconds since last tick
      - stale (bool): True if the heartbeat is overdue
    """
    with _lock:
        hb = _last_heartbeat

    if hb is None:
        return {"ok": False, "last_heartbeat_seconds_ago": None, "stale": True}

    age = time.monotonic() - hb
    stale = age > HEARTBEAT_TIMEOUT
    return {
        "ok": not stale,
        "last_heartbeat_seconds_ago": round(age, 1),
        "stale": stale,
    }
