import signal
import time
from contextlib import suppress

import httpx
import pytest

from app.time_limits import RunTooLong, time_limit


def test_a_slow_step_is_stopped_and_leaves_no_alarm():
    started = time.monotonic()
    with pytest.raises(httpx.TimeoutException), time_limit(0.2, httpx.TimeoutException("slow")):
        time.sleep(5)
    assert time.monotonic() - started < 1
    assert signal.getitimer(signal.ITIMER_REAL) == (0.0, 0.0)


def test_an_inner_limit_leaves_the_outer_one_in_force():
    with time_limit(5, RunTooLong("run")):
        with pytest.raises(httpx.TimeoutException), time_limit(0.2, httpx.TimeoutException("page")):
            time.sleep(5)
        left, _ = signal.getitimer(signal.ITIMER_REAL)
        assert 4 < left <= 5
    assert signal.getitimer(signal.ITIMER_REAL) == (0.0, 0.0)


def test_the_earliest_limit_wins():
    with (
        pytest.raises(RunTooLong),
        time_limit(0.2, RunTooLong("run")),
        time_limit(5, httpx.TimeoutException("page")),
    ):
        time.sleep(5)


def test_a_run_limit_cannot_be_swallowed():
    def read_feeds():  # carries on after any failure, as the real one does
        with suppress(Exception):
            time.sleep(5)
        time.sleep(5)

    started = time.monotonic()
    with pytest.raises(RunTooLong), time_limit(0.2, RunTooLong("run")):
        read_feeds()
    assert time.monotonic() - started < 1
