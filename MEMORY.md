# Project memory

Shared memory for agents working on this repository: where the project stands, the decisions behind
it, and a log of the work. `AGENTS.md` says how to keep it current. Details about the owner's own
install and data go in the git-ignored `private/MEMORY.md`.

## Current state (2026-12-05)

**Built**

- Docker compose with `db`, `api`, `worker` and `tests`. FastAPI, SQLAlchemy and Alembic on the
  backend (Python 3.15), React, Vite and Mantine on the frontend (Node 26). Postgres 19.
- Scout runs on a Claude or ChatGPT subscription through the `claude` and `codex` CLIs, with web
  search as their only tool. Job feeds and watched career boards supply postings for the AI to
  judge.
- Posting checks without AI: at the start of every run, from the Check postings button, and daily.
  Two failed checks remove a posting, one open result reopens it, and the user can mark a posting
  removed or open by hand.
- A timeline per job, application status from the timeline, duplicate detection, import of the old
  Excel tracker, and ChatGPT plan usage on each run.
- Docs in `docs/`, and these agent files.
- CI in `.github/workflows/ci.yml`: ruff, mypy, tests, Biome on the frontend, image build and a
  start-up check on arm64. No deployment step.

**Verified:** 127 backend tests, ruff, mypy, Biome and the TypeScript check pass, and CI passes on GitHub. Each
feature was also tried in the browser on a separate test copy. The owner's install runs on a Mac.

**Plan:** the milestones and issues of the GitHub repository. Close or update an issue when the work
on it changes.

**Not done or not tested yet**

- Running on the Raspberry Pi, including a reboot there, and the Claude CLI on the Pi's memory page
  size.
- A real Claude run: no Claude token is set up yet. Claude's plan limits can't be read with
  `claude setup-token` logins.
- Whether the AIs stay off the blocked sites. Claude's deny rules were written from its docs and
  have only been tested as command-line arguments.
- The work-log Stop hook has only been pipe-tested. It loads in Claude Code sessions started after
  2026-12-05. The first such session should confirm that it asks for a log entry after changing
  files.

**Known limits:** LinkedIn and levels.fyi aren't searched or checked, because their terms forbid
automated access. Codex has no setting to block them, so ChatGPT is only told. Pages that need a real
browser are left for the AI. One user until API keys are supported.

## Decisions

- Use the latest stable releases of runtimes, base images and libraries (the LTS line for Node).
  Look up what is current instead of relying on memory. The AI CLIs stay pinned.
- The AI only searches and judges. Code does the bookkeeping: duplicates, history, and never
  touching the user's own fields.
- Subscriptions through the official CLIs, not API keys. Each schedule uses one provider, with no
  fallback.
- One user for now: the providers' terms don't allow running other people's searches on one login.
- Reachable only over Tailscale, so a simple username and password login is enough.
- LinkedIn and levels.fyi jobs are added by hand. Sites whose terms forbid automated access go in
  `backend/app/sources/blocked_sites.py`. Reading LinkedIn's job-alert emails is an idea for later.
- remote-ledger (github.com/dark-matter08/remote-ledger) was one of the inspirations, and one of the
  projects checked out before work started. Inspirations are credited in the README, and their code
  isn't copied or ported.
- A posting is removed only after two failed checks in a row. Errors and unreadable pages never
  count as gone, and a removal by the user is final until they undo it.
- Later, if wanted: résumé tailoring, reading email, marking jobs as ghosted automatically,
  provider fallback, API keys and more users, backups.

## Log

Newest first.

### 2026-12-05

- **Reopening under a new link, seen working (issue 6).** On a test copy with a made-up company,
  runs went through the worker's own code, with only page fetches and the AI's answer faked. Two
  posting checks removed a job, and a staged scout answer with a new link and the title in another
  case reopened it: same job, new link, "Posting reopened" by the scout on its timeline, and the
  status, notes and follow-up date set in the browser unchanged. A job marked removed by hand
  stayed removed, with the reason on the run. A reworded title ("Sr." for "Senior") was saved as
  a second job, as the duplicate rules say. Added that to `docs/how-it-works.md`. Not seen with a
  real AI run.
- **mypy (issue 13).** mypy 2.4.1 checks the backend, its tests and the migrations, in CI too, with
  the Pydantic plugin, `check_untyped_defs`, `strict_equality`, `warn_unreachable` and the other
  warnings in `pyproject.toml`. Added stubs for croniter and openpyxl. Fixed 25 findings with
  annotations and a few explicit checks. `get_owned` now only accepts tables with a `user_id`, and
  a watched company without a board name is skipped. Verified on a separate project: mypy, ruff and
  127 tests pass, the images build, the app and worker start, and `codex.plan_usage` read the answer
  of a stand-in command. Open: `--strict` still reports 122 errors and isn't enabled.
- **Biome (issue 12).** Biome 2.6.10, pinned, lints and formats the frontend, with its recommended
  rules and React domain, and fails on warnings too. typescript-eslint 8.74.0 still requires
  TypeScript below 6.1. CI runs it through a new `frontend-lint` image stage and compose service.
  Applied its formatting and import order (small changes in six files), and replaced the one
  non-null assertion in `main.tsx`. Verified: lint and `tsc` pass, a hook called in a condition
  makes the service fail, the image builds and the pages load in the browser on a test copy.
- **Stricter TypeScript (issue 11).** Turned on `noUncheckedIndexedAccess`, `noUnusedParameters`,
  `noImplicitReturns`, `noFallthroughCasesInSwitch` and `noImplicitOverride`. Only the first
  found anything: seven errors, fixed on the Jobs and Schedules pages without non-null assertions.
  Verified: `npx tsc --noEmit`, the image's `npm run build`, and in the browser on a test copy
  with made-up jobs: the four views, sorting, an unknown stored sort column and the schedule
  form's timing.
- **More ruff rules (issue 10).** Added `ASYNC`, `C4`, `C901`, `DTZ`, `FURB`, `G`, `LOG`, `PERF`,
  `PIE`, `PT`, `PTH`, `RET`, `RUF`, `S` and `SIM`, with `S101` ignored in tests. Fixed the ten
  findings. Three are `noqa` comments: two curly apostrophes that are meant (`RUF001`) and the
  AI tools' `Popen`, which gets a list of arguments and no shell (`S603`). A skipped feed entry is
  now logged at debug level, and the import's fallback date says it is UTC, as it already was in
  the containers. Verified on a separate project: lint, format check and 127 tests pass.
- **Test warnings (issue 14).** Added `httpx2` to the dev dependencies, which Starlette's test
  client asks for. The app still uses `httpx`. FastAPI 0.165.1, the latest release, imports the
  deprecated `opentelemetry._logs`. FastAPI fixed that on its main branch on 2026-12-05 (pull
  request 16881 there) but hasn't released it, so `pyproject.toml` filters that one warning.
  Verified on a separate project: 127 tests pass with no warnings, and with the filter cleared only
  that warning comes back. Open: remove the filter after the FastAPI upgrade that has the fix.
- **Migration check (issue 8).** A new test, `tests/test_migrations.py`, runs `alembic check` on the
  empty database the tests migrate, so CI fails when a model changes without a migration. A test
  rather than a CI step, so it also runs locally and never touches a real database. Verified on a
  separate project: 127 tests pass, and the new one failed for an added column, a column made
  required, a new table, a dropped unique constraint, a changed type and a changed `ondelete`.
  Alembic let a changed partial-index condition and an added server default through. Not seen
  failing on GitHub.
- **Blocked sites.** The app no longer opens LinkedIn or levels.fyi pages, because their terms
  forbid automated access, and levels.fyi's name AI agents. Posting checks skip their links ("Not
  checked: 2."), redirects to them aren't followed, they aren't sent to the AI to recheck, the
  prompt tells the AI to find the employer's own posting, and Claude gets `WebFetch` deny rules.
  Verified: lint and 126 tests on a separate project. Not tried: a real AI run or the UI.
  Open: searching both sites by hand from the app is issue 20, in the Later milestone.
  LinkedIn's User Agreement restricts deep links without its consent (read in a third-party copy
  dated 2025-11-03). No such clause was in the part of levels.fyi's terms that was read in full.
- **Plan on GitHub.** Posted 4 milestones and 19 issues covering the Pi, what isn't tested, code
  checks and later ideas. Checked on GitHub that every issue has a milestone.
- **First commit of the app.** Committed to `main` after the personal-data check and a `gitleaks`
  scan of the files found nothing.
- **Postgres 19.** `postgres:19-trixie`, with a new volume, `pgdata`, mounted at
  `/var/lib/postgresql` as images since 18 expect. Existing data was moved by dump and restore,
  keeping the old volume. Verified on a throwaway project (110 tests, app start, data survives
  removing the containers) and on a real database: row counts, checksums, sequences and the app's
  `alembic check` matched. The only schema difference is how one partial index's casts are written.
  Not run on GitHub or the Pi.
- **Latest versions.** Python 3.13 to 3.15, Node 22 to 26 LTS, Debian bookworm to trixie for those
  images, the CI runner to `ubuntu-26.04-arm`, and `uv lock --upgrade`. The worker now installs
  `libatomic1`, without which Node 26 doesn't start there. Dropped the `opentelemetry-api<1.46`
  cap (1.46.1 works, with a deprecation warning from inside FastAPI). `ruff format` now writes
  `except A, B:` without parentheses. Verified on a separate project: lint, 110 tests,
  `alembic check`, app start, both CLIs print versions, `codex app-server` answers, one page fetch.
  Not tried: a real AI run, the Pi, GitHub.
- **CI.** Added `.github/workflows/ci.yml`, for pushes to `main` and pull requests: one job lints
  and tests, another builds the images, starts the app and checks that the worker is ready and both
  AI CLIs run. Standard runners are free for public repositories. Verified by running its steps on a
  clean copy of the files headed for git, in a separate compose project: 110 tests passed. Not run
  on GitHub yet. Open: how to deploy. GitHub can't reach an install behind Tailscale, and the worker
  image shouldn't be published, since the Claude Code in it is all rights reserved. Suggested: the
  Pi pulls and rebuilds itself once CI has passed.
- **Agent files.** Added `AGENTS.md`, `MEMORY.md`, `CLAUDE.md` (imports the other files for Claude
  Code), a git-ignored `private/` folder with its own `AGENTS.md`, `MEMORY.md` and a check for
  personal data in files headed for git, and a Stop hook (`.claude/hooks/work_log_check.py`) that
  asks for a log entry when files changed after the last one. The hook was pipe-tested. It loads in
  new Claude Code sessions.
- **Prompt escaping.** The `known_jobs` and `excluded_companies` sections now hold one JSON string
  per line, like the other data sections, so a job title can't close its section or pass for
  several entries. Added a test, and dry-ran the prompt on the owner's real data.
- **Docs.** Wrote `docs/how-it-works.md` and `docs/architecture.md` with 11 Mermaid diagrams, all
  rendered with Mermaid 11. The matching examples were run through the real code.
- **Mark as removed.** Buttons on the job page set or clear `jobs.removed_by_user` (migration
  `3b9d51f0c8a4`). Posting checks skip such jobs, and scout runs don't save them again. Needed
  because some pages stay up after a company has closed. Posting timeline entries can't be deleted;
  the buttons undo them instead.

### 2026-12-04

- **Check postings button and reopening.** Posting checks without AI became their own kind of run
  (provider `posting check`). Removed jobs are checked too and reopen when found open. A scout run
  that finds a removed role under a new link reopens the existing job with that link. The scout
  skips jobs whose link the free check says is gone.
- **Free check first.** Every run now starts with the posting check, and the AI only rechecks pages
  code can't read, at most 10. The AI had called dead listings open, and failed jobs weren't being
  rechecked. A daily check runs if none has for 24 hours.
- **Runs page.** Added "Removed" and "Limit used" columns, and listed posting checks.
- **Plan usage.** The worker reads ChatGPT's limit before and after each run through
  `codex app-server` (migration `7c0e4b9a2f13`). Added `runs.jobs_removed` (migration
  `e15d3a86c7b2`).
- **"Not found once" label** for jobs with one failed check.
- **Run scout now** button, and sortable columns on the jobs list.
- **Generic names.** Requests to job sites had carried the project's name in the User-Agent, and
  so had one test call to OpenAI. Both now use generic names.
- **First version.** Compose setup, data model and migrations, login, jobs and timeline, the Claude
  and Codex runners, feeds, career boards, posting checks, the tracker import and the React pages.
