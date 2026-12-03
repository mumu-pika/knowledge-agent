"""Per-run deadline propagated to model calls without shared mutable gateway state."""

import time
from contextvars import ContextVar

deadline: ContextVar[float | None] = ContextVar("question_deadline", default=None)


class RunDeadlineExceeded(TimeoutError):
    pass


def remaining_seconds() -> float | None:
    value = deadline.get()
    if value is None:
        return None
    remaining = value - time.monotonic()
    if remaining <= 0:
        raise RunDeadlineExceeded("question run deadline exceeded")
    return remaining
