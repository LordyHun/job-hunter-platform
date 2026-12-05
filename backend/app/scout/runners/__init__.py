"""Runs the AI command-line tools with web search as their only ability."""

import os
import signal
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager

TIMEOUT_SECONDS = 45 * 60


class RunnerError(Exception):
    pass


@contextmanager
def start_tool(
    args: list[str], folder: str, env: dict[str, str]
) -> Iterator[subprocess.Popen[str]]:
    """Runs in an empty folder and sees only `env`, so no other secrets can leak."""
    process = subprocess.Popen(
        args,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        cwd=folder,
        env={"PATH": os.environ["PATH"], "HOME": folder, **env},
        start_new_session=True,
    )
    try:
        yield process
    finally:
        try:
            os.killpg(process.pid, signal.SIGKILL)  # including anything it started
        except ProcessLookupError:
            pass
        process.wait()


def run_tool(
    args: list[str], prompt: str, folder: str, env: dict[str, str]
) -> subprocess.CompletedProcess[str]:
    with start_tool(args, folder, env) as process:
        try:
            output, errors = process.communicate(prompt, timeout=TIMEOUT_SECONDS)
        except subprocess.TimeoutExpired as e:
            raise RunnerError(f"Stopped after {TIMEOUT_SECONDS // 60} minutes") from e
    return subprocess.CompletedProcess(args, process.returncode, output, errors)


def failure(result: subprocess.CompletedProcess[str]) -> RunnerError:
    message = result.stderr.strip() or result.stdout.strip() or "Failed without a message"
    return RunnerError(message[-2000:])
