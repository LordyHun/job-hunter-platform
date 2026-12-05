#!/usr/bin/env python3
"""Claude Code Stop hook: asks for a work-log entry when files changed after the last one.

A file counts as changed if git shows it as modified or new (ignored files don't count) and it
was saved after MEMORY.md or private/MEMORY.md, whichever was updated last. The hook asks once per
turn: when Claude is already continuing because of it, it lets the turn end.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path(__file__).resolve().parents[2])
LOGS = [ROOT / "MEMORY.md", ROOT / "private" / "MEMORY.md"]
SHOWN = 5


def changed_since(moment: float) -> list[str]:
    listed = subprocess.run(
        ["git", "ls-files", "--modified", "--others", "--exclude-standard", "-z"],
        capture_output=True, text=True, cwd=ROOT, check=True,
    ).stdout.split("\0")  # fmt: skip
    newer = []
    for name in dict.fromkeys(filter(None, listed)):
        path = ROOT / name
        if path.is_file() and path.stat().st_mtime > moment:
            newer.append(name)
    return sorted(newer, key=lambda name: (ROOT / name).stat().st_mtime, reverse=True)


def main() -> None:
    event = json.loads(sys.stdin.read().strip() or "{}")
    if event.get("stop_hook_active"):
        return
    logged = max((log.stat().st_mtime for log in LOGS if log.exists()), default=0)
    newer = changed_since(logged)
    if not newer:
        return
    files = ", ".join(newer[:SHOWN])
    if len(newer) > SHOWN:
        files += f" and {len(newer) - SHOWN} more"
    reason = (
        f"Files changed since the last work-log entry: {files}. Add a short entry at the top of "
        "the log in MEMORY.md, as AGENTS.md describes, and update its Current state if that "
        "changed. Put anything that mentions personal details in private/MEMORY.md instead. If "
        "the changes aren't worth an entry, say so briefly and finish."
    )
    print(json.dumps({"decision": "block", "reason": reason}))


if __name__ == "__main__":
    main()
