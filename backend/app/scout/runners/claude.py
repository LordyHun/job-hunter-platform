import json
import os
import tempfile

from app.scout.results import SCHEMA
from app.scout.runners import RunnerError, failure, run_tool


def run(prompt: str, model: str | None) -> str:
    token = os.environ.get("CLAUDE_CODE_OAUTH_TOKEN")
    if not token:
        raise RunnerError("Claude is not logged in: set CLAUDE_CODE_OAUTH_TOKEN in .env")
    args = [
        "claude", "--print",
        "--output-format", "json",
        "--json-schema", SCHEMA,
        "--tools", "WebSearch,WebFetch",
        "--allowedTools", "WebSearch,WebFetch",
        "--permission-mode", "dontAsk",
        "--strict-mcp-config",
        "--setting-sources", "",
        "--no-session-persistence",
    ]  # fmt: skip
    if model:
        args += ["--model", model]
    with tempfile.TemporaryDirectory() as folder:
        result = run_tool(
            args, prompt, folder, {"CLAUDE_CODE_OAUTH_TOKEN": token, "DISABLE_AUTOUPDATER": "1"}
        )
    try:
        answer = json.loads(result.stdout)
    except json.JSONDecodeError as e:
        raise failure(result) from e
    if answer.get("is_error") or not answer.get("structured_output"):
        raise RunnerError(str(answer.get("result") or "Claude returned no result")[:2000])
    return json.dumps(answer["structured_output"])
