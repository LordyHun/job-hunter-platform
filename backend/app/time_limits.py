"""Time limits for whole steps, such as fetching a page or a whole run.

httpx's timeouts only limit each wait for data, so a page that sends a byte every few seconds
never times out. These limits use the process's one alarm signal, which interrupts whatever the
worker is waiting for. They only work in the main thread, which is where the worker runs.
"""

import signal
import time
from collections.abc import Iterator
from contextlib import contextmanager
from types import FrameType


class RunTooLong(BaseException):
    """A BaseException, so that code catching Exception, such as a feed reader that carries on
    after any failure, can't swallow it."""


# Limits in force, as (deadline, error to raise), innermost last. The earliest one wins.
_limits: list[tuple[float, BaseException]] = []


@contextmanager
def time_limit(seconds: float, error: BaseException) -> Iterator[None]:
    """Raises `error` if the block takes longer than `seconds`."""
    limit = (time.monotonic() + seconds, error)
    previous = signal.signal(signal.SIGALRM, _expired)
    _limits.append(limit)
    _arm()
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        _limits.remove(limit)
        signal.signal(signal.SIGALRM, previous)
        _arm()  # An outer limit that has already passed fires at once.


def _arm() -> None:
    if _limits:
        deadline = min(deadline for deadline, _ in _limits)
        signal.setitimer(signal.ITIMER_REAL, max(deadline - time.monotonic(), 0.001))


def _expired(_signal: int, _frame: FrameType | None) -> None:
    if _limits:
        raise min(_limits, key=lambda limit: limit[0])[1]
