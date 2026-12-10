"""Runs the AI command-line tools with web search as their only ability."""

import os
import signal
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.models import Run

TIMEOUT_SECONDS = 45 * 60


@dataclass
class Answer:
    text: str
    model: str | None = None  # the model the tool used, when it says
    usage: dict | None = None  # how much of the plan's limit is used afterwards, when it says


class RunnerError(Exception):
    def __init__(self, message: str, usage: dict | None = None) -> None:
        super().__init__(message)
        self.usage = usage  # what a failed run had used, when the tool said


def keep_answer(run: Run, answer: Answer) -> str:
    """Saves the answer on its run, with the model and usage the tool reported."""
    run.raw_output = answer.text
    run.model = answer.model or run.model
    run.usage_after = answer.usage or run.usage_after
    return answer.text


@contextmanager
def start_tool(
    args: list[str], folder: str, env: dict[str, str]
) -> Iterator[subprocess.Popen[str]]:
    """Runs in an empty folder and sees only `env`, so no other secrets can leak."""
    # No shell: the runners pass a list of arguments, and the prompt goes in on stdin.
    process = subprocess.Popen(  # noqa: S603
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
        with suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGKILL)  # including anything it started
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
