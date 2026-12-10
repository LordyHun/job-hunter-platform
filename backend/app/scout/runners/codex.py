import json
import os
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import IO, cast

from app.scout.results import SCHEMA
from app.scout.runners import Answer, RunnerError, failure, run_tool, start_tool

# Everything except web search, which is switched on separately.
DISABLED = [
    "apps", "browser_use", "browser_use_external", "computer_use", "hooks", "image_generation",
    "multi_agent", "plugins", "remote_plugin", "shell_tool", "unified_exec", "view_image",
]  # fmt: skip


def run(prompt: str, model: str | None, schema: str = SCHEMA, web: bool = True) -> Answer:
    """Without `web`, ChatGPT has no tools at all."""
    if not Path(os.environ["CODEX_HOME"], "auth.json").exists():
        raise RunnerError("ChatGPT is not logged in: see 'Log in to the AI tools' in README.md")
    with tempfile.TemporaryDirectory() as folder, tempfile.TemporaryDirectory() as files:
        schema_file, answer = Path(files, "schema.json"), Path(files, "answer.json")
        schema_file.write_text(schema)
        args = [
            "codex", "exec",
            "--ephemeral",
            "--ignore-user-config",
            "--skip-git-repo-check",
            "--sandbox", "read-only",
            "--config", f'web_search="{"live" if web else "disabled"}"',
            "--config", 'cli_auth_credentials_store="file"',
            "--output-schema", str(schema_file),
            "--output-last-message", str(answer),
        ]  # fmt: skip
        for feature in DISABLED:
            args += ["--disable", feature]
        if model:
            args += ["--model", model]
        env = {"CODEX_HOME": os.environ["CODEX_HOME"]}
        result = run_tool([*args, "-"], prompt, folder, env)
        if result.returncode != 0 or not answer.exists():
            raise failure(result)
        return Answer(answer.read_text())  # its usage is asked for separately: plan_usage


def plan_usage() -> dict:
    """How much of the ChatGPT plan's limit is used. Asking doesn't use any of it."""
    client = {"name": "cli", "version": "1"}
    requests = [
        {"id": 1, "method": "initialize", "params": {"clientInfo": client}},
        {"method": "initialized"},
        {"id": 2, "method": "account/rateLimits/read"},
    ]
    args = [
        "timeout", "--signal=KILL", "30",
        "codex", "app-server",
        "--config", 'cli_auth_credentials_store="file"',
    ]  # fmt: skip
    env = {"CODEX_HOME": os.environ["CODEX_HOME"]}
    with tempfile.TemporaryDirectory() as folder, start_tool(args, folder, env) as process:
        # Codex stops without answering if its input is closed, so this can't use run_tool.
        stdin, stdout = cast("IO[str]", process.stdin), cast("IO[str]", process.stdout)  # pipes
        stdin.write("".join(json.dumps(r) + "\n" for r in requests))
        stdin.flush()
        for line in stdout:
            answer = json.loads(line)
            if answer.get("id") == 2:
                return _longest_limit(answer)
    raise RunnerError("Codex did not answer")


def _longest_limit(answer: dict) -> dict:
    """Some plans have a short limit of a few hours next to the weekly or monthly one."""
    if "result" not in answer:
        raise RunnerError(answer["error"]["message"])
    limits = answer["result"]["rateLimits"]
    windows = [w for w in (limits["primary"], limits["secondary"]) if w]
    longest = max(windows, key=lambda w: w["windowDurationMins"] or 0)
    resets_at = longest["resetsAt"]
    return {
        "used_percent": longest["usedPercent"],
        "window_minutes": longest["windowDurationMins"],
        "resets_at": resets_at and datetime.fromtimestamp(resets_at, UTC).isoformat(),
    }
