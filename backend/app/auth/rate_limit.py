"""Small single-process failed-login limiter for local deployments."""

import os
import threading
import time
from collections import defaultdict, deque

_lock = threading.Lock()
_failures: dict[tuple[str, str, str], deque[float]] = defaultdict(deque)
WINDOW_SECONDS = int(os.getenv("LOGIN_WINDOW_SECONDS", "60"))
MAX_FAILURES = int(os.getenv("LOGIN_MAX_FAILURES", "5"))
MAX_SOURCE_FAILURES = max(30, MAX_FAILURES * 6)


def retry_after(key: tuple[str, str, str]) -> int:
    now = time.monotonic()
    with _lock:
        waits = []
        for lookup, threshold in ((key, MAX_FAILURES), (("source", "", key[2]), MAX_SOURCE_FAILURES)):
            recent = _failures.get(lookup)
            if not recent:
                continue
            while recent and now - recent[0] >= WINDOW_SECONDS:
                recent.popleft()
            if not recent:
                _failures.pop(lookup, None)
            elif len(recent) >= threshold:
                waits.append(max(1, int(WINDOW_SECONDS - (now - recent[0]))))
        return max(waits, default=0)


def record_failure(key: tuple[str, str, str]) -> None:
    with _lock:
        now = time.monotonic()
        _failures[key].append(now)
        _failures[("source", "", key[2])].append(now)
        if len(_failures) > 10000:
            stale = [name for name, times in _failures.items()
                     if not times or now - times[-1] >= WINDOW_SECONDS]
            for name in stale:
                _failures.pop(name, None)


def clear_failures(key: tuple[str, str, str]) -> None:
    with _lock:
        _failures.pop(key, None)
