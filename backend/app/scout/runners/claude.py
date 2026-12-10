import json
import os
import tempfile
from datetime import UTC, datetime

from app.scout.results import SCHEMA
from app.scout.runners import Answer, RunnerError, failure, run_tool
from app.sources.blocked_sites import BLOCKED_DOMAINS

# A rule for a domain doesn't cover its subdomains, so each needs two.
DENIED = ",".join(
    f"WebFetch(domain:{pattern})"
    for domain in BLOCKED_DOMAINS
    for pattern in (domain, f"*.{domain}")
)
# The plan's limits Claude reports, by the length of each in minutes.
LIMITS = {"five_hour": 5 * 60, "seven_day": 7 * 24 * 60}


def run(prompt: str, model: str | None, schema: str = SCHEMA, web: bool = True) -> Answer:
    """Without `web`, Claude has no tools at all."""
    token = os.environ.get("CLAUDE_CODE_OAUTH_TOKEN")
    if not token:
        raise RunnerError("Claude is not logged in: set CLAUDE_CODE_OAUTH_TOKEN in .env")
    args = [
        "claude", "--print",
        # Streamed, as only the stream says which model was used and how much of the plan's
        # limits is used. `claude setup-token` logins can't ask for those otherwise.
        "--output-format", "stream-json", "--verbose",
        "--json-schema", schema,
        "--tools", "WebSearch,WebFetch" if web else "",
        "--allowedTools", "WebSearch,WebFetch" if web else "",
        "--disallowedTools", DENIED,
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
    answer, used_model, usage = read_stream(result.stdout)
    if answer is None:
        raise failure(result)
    if answer.get("is_error") or not answer.get("structured_output"):
        error = str(answer.get("result") or "Claude returned no result")[:2000]
        raise RunnerError(error, usage)
    return Answer(json.dumps(answer["structured_output"]), used_model, usage)


def read_stream(stdout: str) -> tuple[dict | None, str | None, dict | None]:
    """The result message, the model used, and the latest usage the stream reported."""
    answer, model, usage = None, None, None
    for line in stdout.splitlines():
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(message, dict):
            continue
        match message.get("type"), message.get("subtype"):
            case "system", "init":
                model = message.get("model")
            case "rate_limit_event", _:
                usage = plan_usage(message.get("rate_limit_info")) or usage
            case "result", _:
                answer = message
    return answer, model, usage


def plan_usage(info: object) -> dict | None:
    """The longest of the plan's limits, as ChatGPT's is kept, with the five-hour one in
    `short_limit`. None for anything unexpected: never worth failing a run for."""
    windows = info.get("unifiedWindows") if isinstance(info, dict) else None
    if not isinstance(windows, dict):
        return None
    limits = []
    for name, minutes in LIMITS.items():
        window = windows.get(name, {})
        try:
            used = round(float(window["utilization"]) * 100)  # a share, 0 to 1
            resets_at = datetime.fromtimestamp(window["resetsAt"], UTC).isoformat()
        except KeyError, TypeError, ValueError, OverflowError, OSError:
            continue
        limits.append({"used_percent": used, "window_minutes": minutes, "resets_at": resets_at})
    if not limits:
        return None
    *shorter, longest = limits
    return {**longest, "short_limit": shorter[0]} if shorter else longest
