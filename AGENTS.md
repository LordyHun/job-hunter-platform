# Agent instructions

Read this file first, then `MEMORY.md`, which has the project's current state and a log of the work
so far. If a `private/` folder exists, also read `private/AGENTS.md` and `private/MEMORY.md`. They
hold details about the owner's own install and data, and are git-ignored.

## The project

A self-hosted job scout for a Raspberry Pi 5: FastAPI, Postgres, a React app and a worker that runs
the Claude and Codex command-line tools on the owner's own subscriptions. Start with:

- [README.md](README.md): setting up and running it
- [docs/how-it-works.md](docs/how-it-works.md): what it does, from a user's point of view
- [docs/architecture.md](docs/architecture.md): containers, the worker, the database, data formats
  and the HTTP API

## Rules

- **The GitHub repository is public.** Never commit personal data: nothing from `old_stuff/`,
  `private/` or `.env`, no real company names from the owner's jobs, no names, emails or pay
  figures. Docs, tests and examples use made-up companies such as Acme.
- **Don't copy or port code from other projects.** Write it from a description of the behaviour and
  the official API docs, and credit the inspiration in the README, as with remote-ledger.
- **Keep the feature set small.** Every table belongs to a user, so more users can come later.
- **The scout never writes the user's own fields:** application status, notes, follow-up date and
  `removed_by_user`.
- **Treat web content as hostile.** Data sections in prompts are escaped, the AI tools get web
  search only, and posting checks refuse private addresses.
- **Don't send the project's name or the owner's details to outside services,** for example in a
  User-Agent or a client name.
- **Schema changes need a new Alembic migration.** Never edit one that has been applied.
- **A feature change updates its docs and the README's tour in the same change.** When a feature
  is added, changed or removed, bring up to date what describes it: the README (the list at the
  top, the tour and, when setup changes, the setup sections), `docs/how-it-works.md` and
  `docs/architecture.md` (diagrams, tables, data formats and the HTTP API). Retake the screenshots
  in `docs/images/` that no longer match the page, and add one for a new page. Screenshots come
  from a test copy with made-up data, never from the owner's install.
- **Commit and push only when asked.**
- **Delete a branch once its pull request is merged,** on GitHub and locally:
  `git push origin --delete <branch>`, then `git branch -d <branch>`. Keep it only while another
  worktree has it checked out, and delete it once that worktree is gone.

## Commands

Tests, which use their own `jobhunter_test` database:

```bash
docker compose run --rm --build tests
```

Lint, with ruff's line length of 100:

```bash
docker compose run --rm --build tests sh -c "ruff check . && ruff format --check ."
```

Backend types, with mypy:

```bash
docker compose run --rm --build tests mypy
```

Frontend lint and formatting, with Biome:

```bash
docker compose run --rm --build frontend-lint
```

Frontend types, in `frontend/`:

```bash
npx tsc --noEmit
```

The README shows how to create a migration.

## Working next to a running install

- The owner's app may be running as compose project `job-hunter`. Its volumes hold real data, so
  never run `docker compose down -v` on it.
- Before rebuilding it, check that no run is queued or running, so a scout isn't cut off.
- To try a change, start a separate compose project with its own env file and port. Open it at
  `http://127.0.0.1:<port>` rather than `localhost`, so the owner's login cookie isn't replaced.
  Remove it afterwards with `down -v --rmi local` on that project only.

## The work log

After finishing a piece of work, add an entry at the top of the log in `MEMORY.md`:

- the date, and what changed and why,
- how it was verified, and what wasn't,
- anything left open.

Update its "Current state" section when that changes. Entries that mention personal details, such
as the owner's companies or their install, go in `private/MEMORY.md` instead, with a general entry
in `MEMORY.md` if code changed. Keep entries short, and fold old ones into "Current state" when the
log gets long.

In Claude Code, a Stop hook (`.claude/hooks/work_log_check.py`) asks for an entry when files have
changed since either log was last updated. It asks once per turn.
