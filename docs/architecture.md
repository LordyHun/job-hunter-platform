# Architecture and data formats

How the app is built: the containers, the code, the worker, the database and every data format that
crosses a boundary. For what the app does from a user's point of view, see
[how-it-works.md](how-it-works.md).

## Overview

```mermaid
flowchart LR
    browser["Browser on a<br/>tailnet device"] -- HTTPS --> ts["tailscale serve<br/>on the Pi"]
    ts -- "HTTP to 127.0.0.1:8000" --> api
    subgraph compose["docker compose project job-hunter"]
        api["api<br/>FastAPI and the built React app"]
        worker["worker<br/>schedules, posting checks,<br/>claude and codex CLIs"]
        db[("db<br/>Postgres 19")]
    end
    api --> db
    worker --> db
    worker -- "feeds, career boards,<br/>posting pages" --> web(("Public web"))
    worker -- "AI runs" --> providers["Anthropic and OpenAI"]
    db -.- dbvolume[["volume pgdata"]]
    worker -.- codexvolume[["volume codex<br/>ChatGPT login"]]
```

- **The api and the worker never talk to each other.** The `runs` table is the queue between them:
  the api inserts rows, the worker picks them up.
- **Only the worker has AI logins.** The Claude token is in its environment and the ChatGPT login is
  in its `codex` volume. The api container has neither.
- **Both run the same Python code** from one image base, with different start commands.

## Containers

| Service | Image target | Starts with | Notes |
|---|---|---|---|
| `db` | `postgres:19-trixie` | Postgres | Not published outside compose. Data in volume `pgdata`; a new major version needs a dump and restore |
| `api` | `api` | `alembic upgrade head`, then uvicorn on port 8000 | Published on `127.0.0.1:${PORT:-8000}` only. Healthy once `/api/health` answers |
| `worker` | `worker` | `python -m app.scout.worker` | Starts after the api is healthy, so migrations have run. Uses public DNS (1.1.1.1, 9.9.9.9) and `init: true`, so stray child processes are reaped |
| `tests` | `tests` | `pytest` | Only with `--profile tests` or `docker compose run tests` |
| `frontend-lint` | `frontend-lint` | `npm run lint`, which is Biome | Only with `--profile tests` or `docker compose run frontend-lint` |

`db`, `api` and `worker` log with Docker's `local` driver: at most five compressed files of 10 MB
each per container, so logs can't fill the disk. `docker compose logs` reads them as usual.

The Dockerfile stages:

```mermaid
flowchart LR
    source["frontend-source<br/>node 26, npm ci,<br/>frontend code"] --> frontend["frontend<br/>tsc and<br/>vite build"] --> api
    source --> lint["frontend-lint<br/>runs Biome"]
    aitools["ai-tools<br/>claude-code and codex,<br/>pinned versions"] --> worker
    base["base<br/>python 3.15, uv sync,<br/>backend code"] --> api["api<br/>adds /app/static"]
    base --> worker["worker<br/>adds node and the CLIs"]
    base --> tests["tests<br/>adds dev packages"]
```

The CLI versions are pinned in the Dockerfile. Check the flags in `backend/app/scout/runners/`
before changing them.

### Settings

| Variable | Used by | Purpose |
|---|---|---|
| `SECRET_KEY` | api | Signs the session cookie |
| `POSTGRES_PASSWORD` | all | Database password, also part of `DATABASE_URL` |
| `DATABASE_URL` | api, worker, tests | Set by compose from `POSTGRES_PASSWORD` |
| `CLAUDE_CODE_OAUTH_TOKEN` | worker | Claude subscription login from `claude setup-token` |
| `CODEX_HOME` | worker | Set in the image to `/home/app/.codex`, the `codex` volume |
| `PORT` | compose | Host port of the api, 8000 by default |

## Code layout

```text
backend/
  app/
    main.py              FastAPI app, session cookie, serves the React build
    config.py            settings from the environment
    db.py                SQLAlchemy engine and sessions
    models.py            the tables
    auth.py              login check and per-user ownership check
    jobs.py              finding jobs, timeline events, posting status rules
    identity.py          company and title keys
    links.py             link keys and removing tracking parameters
    notifications.py     what the worker tells the user
    importer.py          old tracker import
    time_limits.py       time limits for a fetch or a whole run
    cv_profile.py        the detailed profile: checks, import and export as cv-gen files,
                         the summary the scout is sent
    cv_render.py         a CV as PDF, through cv-gen
    tailoring.py         asking the AI to pick a CV's items for one job
    reading.py           reading one job's posting and scoring it, for Add job and Read with AI
    facts.py             what a job's facts may say: only what the posting says
    pay.py               pay as a range: reading pay text, euros per year, pay fit
    board_stats.py       the Statistics page's figures: watched boards and where jobs come from
    cli.py               create-user, import and import-cv commands
    api/                 HTTP routes: account, jobs, prompts, schedules and runs, companies,
                         notifications, the detailed profile, tailored CVs and statistics
    scout/
      worker.py          the worker loop and run execution
      schedule.py        cron timing and new runs
      prompt_builder.py  the prompt and its data sections
      results.py         the answer schema and how answers are saved
      runners/           the claude and codex command lines
    sources/
      __init__.py        Posting type, HTML to text, HTTP helpers
      feeds.py           job feeds
      projects.py        freelancermap and GULP, the project portals
      job_data.py        a page's schema.org JobPosting
      remote.py          leaves out postings that aren't remote from your countries
      career_boards.py   Ashby, Greenhouse, Lever, Personio, Teamtailor, Workable
      posting_check.py   checks without AI, and finding the board behind an embedded posting
      posting_reader.py  one posting from its link: its board, its page's job data or text
      application_form.py  the questions on a posting's application form
      closed_notice.py   "this job is closed" text
  migrations/            Alembic
  tests/
frontend/src/
  main.tsx, App.tsx      providers, layout and routes
  api.ts                 types and data fetching
  labels.ts              display names and date formats
  RunScout.tsx           the run buttons on the Jobs page
  ReadWithAi.tsx         the Read with AI button, and the AI and criteria a read uses
  cv.ts                  types and helpers for the detailed profile
  SelectionEditor.tsx    picking and ordering a CV's items, for templates and tailored CVs
  pages/                 one file per page
```

The API container serves the built frontend. Its page, `index.html`, is sent with
`Cache-Control: no-cache`, so a browser checks for a new one on every visit and never runs the
scripts from before a rebuild. The scripts get new names with every build. The page sets
`<meta name="referrer" content="no-referrer">`, so job sites opened from it aren't told the app's
address. The login page shows only when the API answers 401. Any other failure, such as the
database being down during a rebuild, shows the error with a **Try again** button.

## The worker

One worker process runs at a time. It holds a Postgres advisory lock on a dedicated connection, so a
second worker waits instead of running the same jobs twice.

```mermaid
flowchart TD
    start(["Start"]) --> lock{"Advisory lock<br/>8317001 free?"}
    lock -- "no" --> sleep30["Wait 30 seconds"] --> lock
    lock -- "yes" --> alive["Check the lock connection<br/>is still alive"]
    alive --> interrupted["Mark runs still 'running'<br/>as failed: they were cut off"]
    interrupted --> due["Queue a run for each due schedule<br/>and move its next_run_at"]
    due --> daily["Queue a posting check for each user<br/>not checked in 24 hours"]
    daily --> followups["Notify about follow-up<br/>dates that have arrived"]
    followups --> pick{"A queued run?"}
    pick -- "yes, the oldest" --> execute["Execute it"] --> sleep15
    pick -- "no" --> sleep15["Wait 15 seconds"] --> alive
```

If the lock connection dies, the check fails, the process exits and Docker restarts it. An error
inside one loop is logged and the loop carries on. Runs only execute inside the loop, one at a
time, so a run still marked running at the top of the loop was cut off, by a restart or by an error
while saving how it ended.

### Executing a run

```mermaid
flowchart TD
    begin["status running, started_at set"] --> check["Posting check of every job<br/>check_postings"]
    check --> kind{"provider"}
    kind -- "posting check" --> summary["Summary of the outcomes,<br/>for example Still open: 40. Removed: 2."]
    kind -- "claude or codex" --> prompt["build_prompt"]
    prompt --> before["usage_before, ChatGPT only"]
    before --> ai["Run the CLI, store raw_output,<br/>and Claude's model and usage_after"]
    ai --> save["save_results"]
    summary --> ok["status succeeded"]
    save --> ok
    check & prompt & ai & save -. "any error" .-> failed["roll back, status failed,<br/>error text kept"]
    ok --> after["usage_after for ChatGPT, finished_at"]
    failed --> after
    after --> notify["Notifications for the run"]
```

Before any of this, pay saved in a currency whose exchange rate wasn't known yet gets its value in
euros (`pay.convert_missing`). An error there is logged and never fails the run.

The posting check commits after each job, so its results survive even if the AI step fails later.
So does `save_results`: each job the AI found is saved on its own, and a run that fails partway
keeps the ones before that, which its counts include. Its application form is read before
anything is written, so nothing stays locked while the app is online. If the user adds the same job
just before the scout does, the unique constraint refuses the scout's, which then looks it up again
and updates the user's. The other way round, `POST /jobs` answers 409.

When a run fails, the session is rolled back before anything else, because after a failed write
nothing can be read from it. For a database error, the run keeps the database's own message,
without the statement.

Notifications are saved after the run itself. An error while making them is logged and rolled
back, and never changes the run or stops the worker's loop.

A `website` run, from **Read website** on a company's page, skips the posting check and the AI.
It reads the home page through the same guarded fetch as posting checks (public addresses only,
blocked sites refused, 60 seconds, 2 MB), takes the page's `description` (or `og:description`)
meta tag as the summary only when the company has none, and tries the icons the page names,
apple-touch-icon first, then `/favicon.ico`. An icon is at most 1 MB and 2048 × 2048 pixels, is
decoded with Pillow only as PNG, JPEG, GIF, WebP, ICO or BMP (never SVG), and is saved as a
128-pixel PNG drawn by the app. The fetched file itself is never kept or served.

### Time limits

| Step | Limit | Then |
|---|---|---|
| The whole run, from the posting check to saving the answer | 90 minutes, `RUN_SECONDS` | The run fails |
| The AI command-line tool | 45 minutes | Its process group is killed and the run fails |
| Reading ChatGPT's plan limit | 30 seconds | The command is killed and no usage is shown |
| A page fetch with its redirects, a feed or a career board | 60 seconds, `FETCH_SECONDS` | Like any other timeout: unclear, or the feed or board is skipped |

httpx's own timeouts only limit each wait for data, so a page that sends a byte every few seconds
would never time out. `time_limits.time_limit` uses the process's alarm signal instead, which
interrupts whatever the worker is waiting for. It only works in the main thread, where the worker
runs. Nested limits share the alarm and the earliest deadline wins. The run's error, `RunTooLong`,
is a `BaseException`, so code that catches `Exception`, such as the feed reader, can't swallow it.

### Run states

```mermaid
stateDiagram-v2
    [*] --> queued: schedule due, Run now, Check postings, or the daily check
    queued --> running: the worker picks it up
    running --> succeeded
    running --> failed: an error, a time limit, or being cut off
```

Queueing rules:

- A partial unique index allows one queued or running run per schedule. Run now on a busy schedule
  gets a 409.
- A prompt run by hand gets a 409 if the same prompt is already queued or running.
- A manual posting check gets a 409 if any run of the user's is queued or running, because that run
  checks postings too.
- `users.last_posting_check_at` is set when a daily check is queued, not only when it finishes, so
  a check that keeps failing isn't queued again every 15 seconds. Every posting check, including
  the one inside a scout run, sets it again when it finishes.
- After downtime, a due schedule gets one run, and its `next_run_at` moves to the next future time.

### Notifications

`app/notifications.py` makes them, in the worker only. The API only lists them and marks them read.

| `kind` | Made | `dedupe_key` | Links to |
|---|---|---|---|
| `run_failed` | When a run fails, including one cut off and failed at the next tick. The body is the first 500 characters of the error | none | `run_id` |
| `new_jobs` | When a run that succeeded has `jobs_new > 0`. The body lists up to three of them with their profile and pay fits, best profile fit first: jobs with a `found` event by the scout since the run started | none | `run_id`, and `job_id` when there is only one |
| `plan_limit` | When `usage_after.used_percent` is 80 or more | `plan_limit:<provider>:<reset day>`, or today when the reset time is unknown | `run_id` |
| `run_failed` (website) | When reading a company's website fails, titled "Reading <company>'s website failed". A website run that succeeds tells nothing: the company's page shows the result | none | `run_id` |
| `job_read` | When a read run succeeds. The body is the profile fit, the pay fit and the profile fit's reasons. A failed read run is a `run_failed` instead | none | `job_id` |
| `follow_up` | At every tick, for jobs whose `follow_up_on` is from 7 days ago to today in the user's timezone, except `rejected`, `withdrawn` and `not_proceeding` ones | `follow_up:<job id>:<date>` | `job_id` |

A notification with a `dedupe_key` is made only if the user has none with that key, so read ones
still count.

## Database

All timestamps are `timestamptz` in UTC. `posted_on` and `follow_up_on` are plain dates. Value sets
are stored as plain text, not Postgres enums. Defaults are set by the app, except for
`runs.jobs_removed` and `jobs.removed_by_user`, which were added later and also have database
defaults so that existing rows got a value.

```mermaid
erDiagram
    users ||--o{ prompts : owns
    users ||--o{ schedules : owns
    users ||--o{ runs : owns
    users ||--o{ companies : owns
    users ||--o{ jobs : owns
    prompts ||--o{ schedules : "run by"
    prompts |o--o{ runs : "used by"
    schedules |o--o{ runs : "started"
    jobs ||--o{ job_events : "timeline"
    runs |o--o{ job_events : "made"
    jobs ||--o{ job_scores : "profile fits"
    users ||--o{ sent_postings : "sent to the AI"
    runs |o--o{ sent_postings : "first sent by"
    companies |o--o{ sent_postings : "board listed"
    companies ||--o{ board_reads : "board read"
    runs |o--o{ board_reads : "read by"
    users ||--o{ notifications : owns
    runs |o--o{ notifications : "about"
    jobs |o--o{ notifications : "about"
    users ||--o| cv_profiles : owns
    users ||--o{ cv_jobs : owns
    users ||--o{ cv_roles : owns
    jobs ||--o{ tailored_cvs : "CVs for"
    runs |o--o{ tailored_cvs : "picked by"

    users {
        int id PK
        text username UK
        text password_hash
        text timezone "IANA name"
        text preferences "added to every prompt"
        int pay_minimum "gross euros per year"
        int pay_target
        timestamptz last_posting_check_at
    }
    prompts {
        int id PK
        int user_id FK
        text name
        text body
        text feed_keywords "comma-separated"
        text remote_from "comma-separated countries"
    }
    schedules {
        int id PK
        int user_id FK
        int prompt_id FK
        text provider "claude or codex"
        text model "null for the default"
        text cron "in the user's timezone"
        bool enabled
        timestamptz next_run_at
    }
    runs {
        int id PK
        int user_id FK
        int schedule_id FK "null if run by hand"
        int prompt_id FK "null for posting checks"
        text provider
        text model "Claude's answer replaces it with the full name"
        text trigger
        text status
        timestamptz created_at
        timestamptz started_at
        timestamptz finished_at
        text prompt_text
        text raw_output
        text summary
        text error
        int jobs_new
        int jobs_updated
        int jobs_removed
        jsonb usage_before
        jsonb usage_after
        int job_id FK "a read run's job"
        text url "a read run's link, before its job exists"
        int company_id FK "a website run's company"
    }
    companies {
        int id PK
        int user_id FK
        text name
        text name_key
        text board_kind
        text board_slug
        bool excluded
        text excluded_reason
        text website
        text summary
        text headquarters
        text size
        text notes
        float rating "0 to 5, entered by hand"
        int review_count
        date rating_checked_on
        text rating_note
        bytea logo "deferred, a PNG the app drew"
        timestamptz website_read_at
        timestamptz created_at
    }
    jobs {
        int id PK
        int user_id FK
        text company
        text company_key
        text title
        text title_key
        text url
        text link_key
        text source
        text source_url
        text remote_rules
        int pay_minimum "as advertised"
        int pay_maximum
        text pay_currency "ISO 4217"
        text pay_period "year, month, week, day or hour"
        int pay_minimum_eur "euros per year"
        int pay_maximum_eur
        text pay_notes
        text contract_type
        date posted_on
        int profile_fit "0 to 100"
        text profile_fit_rationale
        text posting_status
        int failed_checks
        bool removed_by_user
        timestamptz last_checked_at
        jsonb details
        text application_status
        date follow_up_on
        text notes
        text posting_text "read from a feed, board or page, or pasted"
        timestamptz posting_pasted_at "when you pasted posting_text"
        text board_url "the posting on the board an embedded page shows"
        timestamptz created_at
        timestamptz updated_at "any change but last_checked_at"
    }
    job_events {
        int id PK
        int job_id FK
        text type
        text actor
        timestamptz occurred_at
        text note
        int run_id FK "the run that made it, if any"
    }
    sent_postings {
        int id PK
        int user_id FK
        text link_key UK "with user_id"
        int run_id FK
        timestamptz sent_at
        text source "feed name or <company> careers; null for feeds before cd5d05fef7c7"
        int company_id FK "the watched company whose board listed it"
    }
    board_reads {
        int id PK
        int user_id FK
        int company_id FK
        int run_id FK
        timestamptz read_at
        text board_kind "the board read"
        text board_slug
        int roles "null when it couldn't be read"
        int for_you "roles naming a feed keyword, not left out by Remote from"
        text error
    }
    job_scores {
        int id PK
        int job_id FK
        timestamptz scored_at
        int profile_fit "0 to 100"
        text rationale
        text source "scout, read, import or earlier"
        text provider "claude, codex or null"
        text model "Claude's full name, or null for ChatGPT's default"
        text prompt_name
        int run_id FK
        jsonb details
    }
    notifications {
        int id PK
        int user_id FK
        text kind
        text title
        text body
        int run_id FK "null if not about a run"
        int job_id FK "null if not about one job"
        text dedupe_key "null, or unique per user"
        timestamptz created_at
        timestamptz read_at "set only by the user"
    }
    cv_profiles {
        int id PK
        int user_id FK "unique"
        jsonb contact "name, address, phone, email, links"
        jsonb candidate "cv-gen's candidate, without contact details"
        timestamptz updated_at
    }
    cv_jobs {
        int id PK
        int user_id FK
        text slug "cv-gen's job ID"
        int sort_order "newest first"
        bool hidden "left off CVs and out of prompts"
        jsonb content "cv-gen's job file"
        timestamptz updated_at
    }
    cv_roles {
        int id PK
        int user_id FK
        text name "a CV template"
        text style "a bundled stylesheet, or null"
        jsonb selection "cv-gen's role file, without paths"
    }
    tailored_cvs {
        int id PK
        int user_id FK
        int job_id FK
        int run_id FK "null once the run is deleted"
        text template
        text style
        text posting_text "what the AI was sent"
        jsonb selection
        text ai_note "its reasons and gaps"
        jsonb warnings
        bytea pdf "deferred, null until made"
        timestamptz pdf_made_at
        timestamptz created_at
    }
```

### Constraints and deletes

| Rule | Effect |
|---|---|
| `jobs` unique on `(user_id, company_key, title_key)` | One job per company and title for each user |
| `companies` unique on `(user_id, name_key)` | Saving a company with a known name updates it |
| Jobs and companies | Joined by `jobs.company_key = companies.name_key`, without a foreign key: a company that only appears on jobs has no row. Renaming a company rewrites its jobs' `company` and `company_key`, and is refused (409) when the new name is another saved company's or a job there has the same title. Deleting a company keeps its jobs unless `?jobs=delete` |
| `runs.company_id` | `ON DELETE SET NULL` |
| `runs` partial unique index on `schedule_id` where status is queued or running | One active run per schedule |
| `job_events.job_id` index | Fast timelines |
| `user_id` foreign keys | `ON DELETE CASCADE`: deleting a user deletes everything of theirs |
| `schedules.prompt_id` | `ON DELETE CASCADE`: deleting a prompt deletes its schedules |
| `runs.schedule_id`, `runs.prompt_id` | `ON DELETE SET NULL`: run history is kept |
| `job_events.job_id` | `ON DELETE CASCADE` |
| `job_events.run_id` | Indexed, `ON DELETE SET NULL`. Set for entries made by scout, posting check and read runs |
| `notifications` unique on `(user_id, dedupe_key)` | A follow-up date or plan limit period is told once. Rows without a key don't collide |
| `notifications.run_id`, `notifications.job_id` | `ON DELETE SET NULL`: notifications are kept |
| `sent_postings` unique on `(user_id, link_key)` | A posting is sent to the AI once. `run_id` is `ON DELETE SET NULL` |
| `sent_postings.company_id` | Indexed, `ON DELETE SET NULL` |
| `board_reads.company_id` | Indexed with `read_at`, `ON DELETE CASCADE`: a deleted company's reads go with it. `run_id` is `ON DELETE SET NULL` |
| `cv_profiles` unique on `user_id`, `cv_jobs` on `(user_id, slug)`, `cv_roles` on `(user_id, name)` | One profile per user, and IDs as cv-gen needs them |
| `tailored_cvs.job_id` | Indexed, `ON DELETE CASCADE`: a job's CVs go with it |
| `tailored_cvs.run_id` | `ON DELETE SET NULL` |

### Who writes which job columns

| Columns | Written by |
|---|---|
| `company`, `title`, `url`, `source`, `source_url`, `remote_rules`, the `pay_*` columns, `contract_type`, `posted_on`, `profile_fit`, `profile_fit_rationale`, `details` | the scout, Add job and the import. Read runs write all but `company`, `title`, `url` and the sources of a saved job |
| `board_url` | posting checks and read runs |
| `posting_text` | the scout and read runs, when they read a longer text, unless `posting_pasted_at` is set. Then only you, with Add job or the job page's Posting text card |
| `posting_pasted_at` | you, when you paste or remove the posting's text |
| `posting_status`, `failed_checks`, `last_checked_at` | posting checks, the scout, the import and the posting buttons |
| `removed_by_user` | the posting buttons only |
| `application_status` | never directly: it is recalculated from the timeline whenever an event is added or deleted |
| `follow_up_on`, `notes` | you, or the import for a job it creates |
| `updated_at` | a `before_flush` listener in `models.py`, whenever any other column but `last_checked_at` changes value, or a timeline entry or profile fit is added or deleted. Renaming a company sets it in its bulk update |

The `*_key` columns are derived from `company`, `title` and `url` when a job is created or its link
changes (see [Matching](#matching)).

### Value sets

| Column | Values |
|---|---|
| `jobs.posting_status` | `open`, `unverified`, `removed` |
| `jobs.application_status` | `new`, `interested`, `applied`, `screening`, `interviewing`, `offer`, `rejected`, `ghosted`, `withdrawn`, `not_proceeding` |
| `jobs.source` | `Added by you`, `Old tracker`, a feed name such as `Remotive`, `<company> careers` for a career board, or `claude` / `codex` when the AI found the job itself |
| `job_events.type` | `found`, `note`, `posting_removed`, `posting_reopened`, `cv_made`, `details_updated`, or any application status |
| `job_events.actor` | `you`, `scout`, `posting check`, `import`, `AI` |
| `runs.provider` | `claude`, `codex`, `posting check`, `website` |
| `runs.trigger` | `schedule`, `manual`, `tailor` (picking a CV's items, with `prompt_id` null), `read` (reading one job, with `prompt_id` the criteria or null), `website` (reading a company's home page, with `url` the address and `company_id` the company) |
| `runs.status` | `queued`, `running`, `succeeded`, `failed` |
| `notifications.kind` | `run_failed`, `new_jobs`, `plan_limit`, `follow_up`, `cv_picked`, `job_read` |
| `companies.board_kind` | `ashby`, `greenhouse`, `lever`, `personio`, `teamtailor`, `workable`, or null for a company whose board isn't watched |

"Not found once" and "removed by you" are only labels in the frontend. The first means
`failed_checks > 0` on a job that isn't removed, the second means `removed_by_user`.

### Migrations

Alembic migrations live in `backend/migrations/versions/`, and the api applies them on every start.

| Revision | File | Change |
|---|---|---|
| `1b5539d75c68` | `20261204_initial.py` | All tables |
| `7c0e4b9a2f13` | `20261204_plan_usage.py` | `runs.usage_before`, `runs.usage_after` |
| `e15d3a86c7b2` | `20261204_removed_jobs.py` | `runs.jobs_removed` |
| `3b9d51f0c8a4` | `20261205_removed_by_user.py` | `jobs.removed_by_user` |
| `976904993ceb` | `20261205_notifications.py` | `notifications` |
| `5d2c8e7a41b9` | `20261206_remote_from.py` | `prompts.remote_from` |
| `c00fd8a6babc` | `20261207_cv_profile.py` | `jobs.posting_text`, `cv_profiles`, `cv_jobs`, `cv_roles`, `tailored_cvs` |
| `a7e3f19c0d52` | `20261208_read_jobs.py` | `runs.job_id`, `runs.url`, `jobs.board_url` |
| `f3a9c1d7e5b8` | `20261209_sent_postings.py` | `sent_postings` |
| `cd5d05fef7c7` | `20261210_board_statistics.py` | `board_reads`, `sent_postings.source` and `company_id`, filled in for postings already sent from a watched board |
| `730f659342cb` | `20261218_pasted_posting_text.py` | `jobs.posting_pasted_at` |

The README shows how to generate a new one after changing `models.py`. A test runs `alembic check`
after upgrading an empty database, so a model change without its migration fails CI. Alembic
doesn't compare server defaults or the condition of a partial index, so check those by hand.

## Data formats

### `jobs.details`

A flat JSON object of strings, shown as extra facts on the job page. New keys are merged in, never
replacing the whole object.

| Key | Written by |
|---|---|
| `Evidence` | the scout: what it verified, and on which pages |
| `Application form` | the scout and read runs: what the application form says about how you'd be hired, word for word. Shown under Contract |
| `Matched skills`, `Missing`, `Seniority` | the scout and read runs: the latest profile fit's details |
| `Level`, `Must have`, `Nice to have` | read runs |
| any other key | the import: tracker columns without a column of their own, by their header |

```json
{ "Evidence": "Opened the Greenhouse posting: remote within the EU, salary published" }
```

### `runs.usage_before` and `runs.usage_after`

How much of the plan's longest limit was used. Claude runs have only `usage_after`, from the
answer, with the 5-hour limit in `short_limit`. Null for posting checks and when the limit couldn't
be read.

```json
{
  "used_percent": 31, "window_minutes": 10080, "resets_at": "2026-12-12T09:00:00+00:00",
  "short_limit": { "used_percent": 7, "window_minutes": 300, "resets_at": "2026-12-10T11:40:00+00:00" }
}
```

| Field | Meaning |
|---|---|
| `used_percent` | Share of the limit used, 0 to 100 |
| `window_minutes` | Length of the limit's period. 300 is 5 hours, 10080 a week, 43200 a month |
| `resets_at` | When the limit resets, ISO 8601 in UTC, or null |
| `short_limit` | Claude only: its 5-hour limit, with the same fields |

### The prompt (`runs.prompt_text`)

`build_prompt` fills one template. The first parts are prose and the last four are data sections in
XML-style tags:

```text
<your prompt>

# About the candidate
<your preferences>

## Experience and skills          only when a detailed profile exists
<headline, summary, skills, highlights, visible jobs with their items, education>

# How to work and what to return
Today is <date>. Search the web for roles posted since <date> ...
- rules for the answer

<excluded_companies>   one JSON string per line: a company name
<known_jobs>           one JSON object per line: company, title and link, newest first, at most 150
<jobs_to_recheck>      one JSON object per line, at most 10
<new_postings>         one JSON object per line, at most 60
```

Every line in the data sections is one JSON value, and every `<` in it is written as `\u003c`. So
text from the web can't close its section, and a line break can't make one entry look like several.
Lines look like this:

```json
"Acme"
{"company": "Acme", "title": "Senior Engineer", "url": "https://jobs.ashbyhq.com/acme/..."}
{"job_id": 42, "title": "Senior Engineer", "url": "https://boards.greenhouse.io/acme/jobs/1234567"}
{"number": 1, "company": "Acme", "title": "Senior Engineer", "url": "https://jobs.lever.co/acme/...", "location": "Remote; Berlin", "pay": "EUR 70,000 - 85,000 (annual)", "description": "first 500 characters"}
```

| Limit | Value |
|---|---|
| `MAX_KNOWN_JOBS` | 150 |
| `MAX_RECHECKS` | 10 |
| `MAX_POSTINGS` | 60 |
| Feed keywords used for feed searches | the first 3 |
| Search window start | two days before the prompt's last successful run, or 7 days ago. Feeds' postings must be published after it; watched boards' postings needn't |

### The AI's answer (`runs.raw_output`)

Both CLIs are given the same JSON Schema, generated from the Pydantic models in
`backend/app/scout/results.py`. It follows OpenAI's strict structured-output rules: every field is
required, unknown facts are `null` rather than missing, and extra fields are rejected. Fields are
ordered so the model writes its evidence before its score.

```json
{
  "summary": "Searched remote backend roles since 2026-12-01 and judged 14 new postings.",
  "jobs": [
    {
      "company": "Acme",
      "title": "Senior Backend Engineer",
      "url": "https://boards.greenhouse.io/acme/jobs/1234567",
      "listed_posting": 3,
      "remote_rules": "Remote within the EU",
      "pay": { "low": 70000, "high": 85000, "currency": "EUR", "period": "year", "notes": "Plus equity" },
      "contract_type": "Permanent",
      "posted_on": "2026-12-02",
      "evidence": "Opened the Greenhouse posting. It is open and lists EU countries.",
      "matched_skills": ["Python", "PostgreSQL"],
      "missing_requirements": ["Go"],
      "seniority_fit": "matches",
      "profile_fit_rationale": "The stack matches the profile.",
      "profile_fit": 82
    }
  ],
  "rechecks": [
    { "job_id": 42, "evidence": "The page says the role has been filled.", "status": "removed" }
  ]
}
```

| Field | Rules when saved |
|---|---|
| `jobs[].url` | Must be http or https. Checked once more without AI, and skipped if gone |
| `jobs[].listed_posting` | The posting's `number` in `new_postings`. Gives the job that feed's name and link as its source |
| `jobs[].contract_type` | Parts that only say what the posting leaves out, such as "not specified", are dropped (`facts.stated`) |
| `jobs[].posted_on` | `YYYY-MM-DD`. Anything else is ignored |
| `jobs[].pay` | Figures, an ISO 4217 currency and a period make the advertised range, saved with its value in euros per year. Anything less, such as figures without a currency, goes into `pay_notes` with the notes. Known pay is never replaced with none. When the AI gives no pay, a `new_postings` pay text is read instead |
| `jobs[].profile_fit` | Clamped to 0 to 100. Only skills, experience and seniority: pay, location and the company don't count |
| `jobs[].evidence` | Saved as `details.Evidence` |
| `jobs[].matched_skills`, `missing_requirements`, `seniority_fit` | Saved as `details["Matched skills"]`, `details.Missing` and `details.Seniority` |
| `rechecks[].status` | `open`, `removed` or `unclear`. Only for job IDs that were in `jobs_to_recheck`, and each one counts once |

Items are validated one at a time. Problems are collected in `runs.error` on a run that still
succeeds, one line each, such as `Skipped Acme: excluded company`.

For Claude, `raw_output` is the `structured_output` field of the CLI's JSON result. For Codex, it is
the file written by `--output-last-message`.

### Tailoring a CV

A `tailor` run sends one prompt, made by `tailoring.build_prompt`: your preferences, the base
template, the posting's text (at most 20,000 characters), and every visible highlight and bullet
point with its ID, in data sections escaped like the scout's. Contact details are never in it. The
AI gets no tools: `--tools ""` for Claude, and web search switched off for Codex. Its answer
follows `tailoring.SCHEMA`:

```json
{
  "reasons": "The posting asks for Kafka and mentoring.",
  "gaps": "No Go experience.",
  "variant": "data",
  "pages": [
    {"number": 1, "highlights": [{"job_id": null, "id": "uptime"}], "jobs": []},
    {"number": 2, "highlights": [], "jobs": [
      {"id": "acme-rockets", "bullet_points": ["streams", "mentor"], "highlight_bullet_positions": []}
    ]}
  ]
}
```

Every CV is rendered in cv-gen's compact layout when it can be: when the profile has
`compact_earlier_experience` and the template has a page titled "Earlier Experience", which that
summary replaces. The prompt then tells the AI to leave that page empty, and `clean_choice` keeps
the template's version of it. Otherwise the PDF is full length, with a "Not compact" warning.

`clean_choice` turns it into a cv-gen role. Page numbers and section titles come from the template,
an unknown variant falls back to the template's, and unknown or hidden items are left out with a
warning. The result is then checked by cv-gen. Warnings go to `tailored_cvs.warnings` and the run's
`error`, and the reasons to its `summary`.

The posting's text is the one you pasted, else `jobs.posting_text` if it has at least 200
characters, else the job's page read once through the same address checks as posting checks.

### Reading one job

A `read` run (`reading.read_job`) first reads the posting without AI through
`posting_reader.read_posting`: a board link through the board's API, a GULP project through
GULP's API (its page only works in a browser), an embedded board through
`posting_check.find_on_board`, else the page's schema.org `JobPosting` JSON-LD, else its text if
it has at least 500 characters. A run for a link that isn't saved yet creates the job from the
company and title read, or from the AI's answer when only text was read. Code-read facts only fill
empty fields.

The AI reads `jobs.posting_text`, which a longer text read now replaces first, when it has at least
200 characters. A text you pasted (`posting_pasted_at` set) is never replaced, by `fill_in` or by
the scout's `_save_job`, and is read whatever its length. As with any saved text, problems reading
the page then stay out of the run's `error`.

The prompt has the chosen prompt's body, if any, the candidate sections as in a scout prompt, and
one `<posting>` data section escaped like the scout's, with at most 15,000 characters of the
posting's text and, in `application_form`, its form's questions. With text the AI gets no tools;
without it, web search and the blocked-site rules. The answer follows `reading.SCHEMA`: `company`,
`title`, the facts `remote_rules`, `contract_type`, `posted_on` and `level` as `{value, quote}`,
`pay` as the scout's with a `quote`, `must_have`, `nice_to_have`, and the scout's `evidence`,
`matched_skills`, `missing_requirements`, `seniority_fit`, `profile_fit_rationale` and
`profile_fit`. Pay's figures and its notes are each a fact.

A fact replaces a saved value only when its quote, compared without case, spacing or curly quotes,
is in the posting's text or its form. `level`, `must_have` and `nice_to_have` go into `details` as
`Level`, `Must have` and `Nice to have`. Changes are listed in one `details_updated` event by `AI`.
A company or title that differs from the saved one is a warning in the run's `error`.

### Application forms

`sources/application_form.py` reads the questions on one posting's application form, and the notes
under them, as plain text with one per line, at most 5,000 characters. A scout run reads it for
each job it saves, and a read run for the posting it reads.

| Board | Read from |
|---|---|
| Greenhouse | The board API's job, with `questions=true` |
| Ashby | The GraphQL address its own application page uses, as the job board API has no form. `robots.txt` disallows `/api/` there, so it is asked only once per saved or read job |

`hiring_terms` keeps the sentences that name contractors, freelancers, B2B, direct or permanent
employment or an employer of record, without questions, as `details["Application form"]`. A form
that can't be read is logged and leaves the job as it was.

`app/facts.py` has the rule both prompts give for `remote_rules`, `contract_type` and the pay notes:
only what the posting says, the same for any reader, and nothing about the candidate.

### Profile fit history

Every profile fit is kept in `job_scores`, through `jobs.record_score`, which also sets
`jobs.profile_fit` and `profile_fit_rationale` to the latest. A scout run adds one for each job it
returns (source `scout`), a read run one for its job (`read`), and the tracker import one for a
row with a fit score (`import`). Each records the run's provider, its model (Claude's full model
name, as its answer reports it; for ChatGPT the name asked for, or null for the CLI's default), the
prompt's name at the time, the run and the
`Matched skills`, `Missing` and `Seniority` it gave. Migration `c6e2f8a1d935` made each job's
existing score its first entry: from the job's latest successful read run when it has one, else
`import` for the old tracker's jobs and `earlier`, with no AI, for the rest. Job pages list them
newest first under **Profile fit history**. Pay fit has no history, since code works it out.

### Pay

`app/pay.py`. A job's pay is the advertised range as published (`pay_minimum`, `pay_maximum`,
`pay_currency`, `pay_period`), the same range in euros per year (`pay_minimum_eur`,
`pay_maximum_eur`), and `pay_notes` for remarks such as equity, or pay text without figures. A
single figure is both the minimum and the maximum.

- **From text** (feeds, boards, a posting's job data, the tracker import): `parse_pay` needs a
  currency (an ISO code or a symbol such as € or $) next to a figure. It reads `60,000`,
  `60.000`, `60 000`, `60k` and ranges joined by a dash, "to" or "and", in either order of
  currency and figures. With several ranges separated by `;`, one per place, the one in euros
  wins. Without a period word, figures from 20,000 are yearly, from 2,000 monthly, from 200 daily,
  and smaller ones hourly. Text that says more than its figures is also kept as pay notes.
- **Euros per year:** a month counts 12, a week 44, a day 220 and an hour 8 × 220. Rates are the
  European Central Bank's daily reference rates
  (`https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml`), read at most twice a day
  and kept in memory. While the ECB can't be reached the last rates read are used, and before
  any have been read the euro columns stay empty until the worker's next run fills them.
- **Pay fit** is worked out when jobs are read through the API, never stored: from the midpoint
  of the range in euros and the user's `pay_minimum` and `pay_target`, 100 at or above the
  target, 0 below the minimum, and a straight line between. With only one of them set it is 100
  or 0, and without published pay or expectations it is null. Expectations are never put in a
  prompt.

### Postings from feeds and boards

Feed and board readers turn every source's own format into one internal type, `Posting` in
`backend/app/sources/__init__.py`. It isn't stored; the useful parts become the `new_postings` lines.

| Field | Meaning |
|---|---|
| `source` | Feed name, or `<company> careers` |
| `company`, `title` | Plain text, HTML removed |
| `url` | The feed's own page for feeds, the posting's page for boards |
| `location` | Free text, `Remote` added when the board says so |
| `salary` | Such as `EUR 50,000 - 60,000 (annual)`, or empty |
| `description` | Plain text |
| `board_id` | The posting's ID on its career board, used by posting checks |
| `published_at` | UTC datetime, or null |
| `remote` | True when the source only lists remote roles, such as RemoteOK |
| `work_mode` | `remote`, `hybrid` or `onsite` from Ashby's and Lever's `workplaceType` and Teamtailor's `remoteStatus`, else empty. Hybrid and on-site postings fail Remote from |
| `contract` | True for a project portal's freelance or contract project |
| `skills` | A project portal's skill tags. A contract project must name a feed keyword in its title or these |

Postings sent to the AI are remembered in `sent_postings` by `link_key` (or the lowercased link
when it has none), after the run succeeds, and later runs leave them out. Each row keeps the
posting's `source`, and for a board's own copy of a posting the watched company (`company_id`). A
feed's copy of a board posting doesn't count for the board. Rows sent before these columns have
neither: the migration links those whose key is a board's own link, and every later board read
links those it still lists, since some boards, such as some on Greenhouse, link to the company's
own site.

Each scout run with feed keywords also adds a `board_reads` row for every watched board it reads,
before asking the AI, so a run that fails later still records them: the roles listed, how many
name a feed keyword and aren't left out by Remote from, or a short error, which is also logged.
`board_stats.py` reads the last row for each company's current board, the first, and the failed
reads since the last good one. A job counts for the sent posting whose key matches its
`source_url`, which is the listed posting's link.

### Reading ChatGPT's limits

`codex app-server` speaks JSON-RPC, one JSON object per line on standard input and output. The
worker sends three lines and waits for the answer to request 2:

```json
{"id": 1, "method": "initialize", "params": {"clientInfo": {"name": "cli", "version": "1"}}}
{"method": "initialized"}
{"id": 2, "method": "account/rateLimits/read"}
```

The answer's `result.rateLimits` has a `primary` and a `secondary` limit, each with `usedPercent`,
`windowDurationMins` and `resetsAt` in Unix seconds. The one with the longer period becomes the
`usage_*` object above. Input stays open until the answer arrives, because Codex stops without
answering if it is closed. The whole call is killed after 30 seconds.

### Reading Claude's limits

A `claude setup-token` login can't ask for its limits, but the CLI reports them with each answer.
With `--output-format stream-json --verbose` it writes one JSON object per line. The worker keeps
three of them: the `system` message with subtype `init`, whose `model` is the full name of the
model used; the last `rate_limit_event`; and the `result`, which holds `structured_output`.

```json
{"type": "rate_limit_event", "rate_limit_info": {"status": "allowed", "unifiedWindows": {
  "five_hour": {"utilization": 0.07, "resetsAt": 1796902800, "status": "allowed"},
  "seven_day": {"utilization": 0.31, "resetsAt": 1797123600, "status": "allowed"}}}}
```

`utilization` is a share from 0 to 1 and `resetsAt` is in Unix seconds. `seven_day` becomes the
`usage_after` object above, with `five_hour` as its `short_limit`. Anything else, or a missing
event, leaves the usage empty and never fails the run. A failed answer keeps the usage it
reported, so a run stopped by the limit shows it.

## The AI runners

Both runners pass the prompt on standard input, run in a new empty temporary folder that is also
`HOME`. Their environment holds only `PATH`, `HOME` and their own login, plus a switch that turns
off Claude's auto-update. The whole process group is killed when they finish or after 45 minutes.

| | Claude | Codex |
|---|---|---|
| Login | `CLAUDE_CODE_OAUTH_TOKEN` | `auth.json` in `CODEX_HOME` |
| Tools | `--tools WebSearch,WebFetch`, the same in `--allowedTools`, `--permission-mode dontAsk` | `--sandbox read-only`, live web search, and `--disable` for shell, apps, plugins, browser and computer use, image tools, hooks and multi-agent |
| [Blocked sites](#blocked-sites) | `--disallowedTools` with a `WebFetch(domain:...)` rule for each domain and its subdomains | no setting for this, so only the prompt says it |
| Isolation | `--strict-mcp-config`, `--setting-sources ""`, `--no-session-persistence`, auto-update off | `--ephemeral`, `--ignore-user-config`, `--skip-git-repo-check` |
| Answer format | `--output-format stream-json --verbose --json-schema <schema>` | `--output-schema <file> --output-last-message <file>` |
| Model | `--model`, if the schedule names one | `--model`, if the schedule names one |

Model names that start with `-` are refused by the API, so a model name can't become a flag.

## Posting checks

`check_postings` in `backend/app/sources/posting_check.py` checks every job of a user that has a
link and isn't `removed_by_user`, including removed ones. Links to [blocked sites](#blocked-sites)
are skipped and counted as `not checked`. Each career board is read once per round, however many
jobs point at it.

| Link | Result |
|---|---|
| A GULP project | `open` if GULP's API has it, `removed` for a 404 or 410, `unclear` otherwise |
| A posting on a supported career board | `open` if the board's API lists its ID, `removed` if not, `unclear` if the board can't be read |
| A company page showing an Ashby or Greenhouse board (`?ashby_jid=` or `?gh_jid=`) | The first time, the page is read for the boards it loads (at most 3), and the first that lists the ID becomes `jobs.board_url`, which later checks use as above. `unclear` until one does |
| Any other page, status 404 or 410 | `removed` |
| Any other status of 400 or more, a network error, an unsafe address, or a redirect to a blocked site | `unclear` |
| A page whose text says the job is closed | `removed` |
| A freelancermap project | `removed` if the page's data says it isn't active, `open` if it is. Closed projects stay online with the same text |
| A posting link that redirects to a page that isn't a posting | `unclear` |
| A page with less than 500 characters of text | `unclear`, it probably needs a browser |
| Anything else | `open` |

Fetching is limited to http and https, at most 6 redirects, 2 MB and 60 seconds per page. Before every request,
including each redirect, the host name is resolved and refused unless every address is public. That
rules out private, loopback, link-local and Tailscale (100.64.0.0/10) addresses. httpx looks the
name up again to connect, and a name can answer differently the second time, so httpcore's `trace`
extension also checks the address each connection reached, before anything is sent on it.

### Blocked sites

`BLOCKED_DOMAINS` in `backend/app/sources/blocked_sites.py` lists sites whose terms forbid automated
access: `linkedin.com`, its short links on `lnkd.in`, and `levels.fyi`, with their subdomains. It's
used by:

- `fetch_public_page`, before every request, including each redirect,
- `check_postings` and the choice of jobs to recheck, which leave such links out,
- the prompt, which tells the AI not to open them, and
- the Claude runner's deny rules.

A job with such a link keeps it. If a scout returns one, the job is saved without a check.

### Recording a result

`record_check` in `backend/app/jobs.py` applies every result, from checks and from the AI:

| Result | Effect |
|---|---|
| any, on a job with `removed_by_user` | nothing |
| `open` | `last_checked_at` set, `failed_checks` reset to 0, status `open`. A removed job also gets a `posting_reopened` event |
| `removed` | `last_checked_at` set, `failed_checks` + 1. At 2 or more, status `removed` and a `posting_removed` event |
| `unclear` from a check | nothing, so `last_checked_at` keeps its old value |
| `unclear` from the scout | `last_checked_at` set, status `unverified` |

`mark_posting` handles the buttons. Removing sets status `removed` and `removed_by_user`, and adds a
`posting_removed` event by `you` with the optional note. Reopening clears both, resets
`failed_checks` and adds `posting_reopened`.

### Choosing jobs for the AI to recheck

Up to 10 jobs that have a link, aren't removed, and were never checked, were last checked more than
7 days ago, or failed once and weren't checked by this run's own posting check. Those that failed
once come first, then the ones checked longest ago. Links to blocked sites are left out.

## Matching

`find_job` decides whether a job is already saved: same `company_key`, plus the same `link_key` or
the same `title_key`. A link from another company never matches.

| Key | Built by | Examples |
|---|---|---|
| `company_key` | `identity.company_key`: text in brackets removed, accents folded, lower case, trailing legal forms dropped, the remaining words joined | `Acme (Rockets) Ltd.`, `Ácme GmbH` and `ACME Inc` are all `acme` |
| `title_key` | `identity.title_key`: accents folded, lower case, words of letters, digits, `+` and `#` | `Senior Engineer — Python/Go` is `senior engineer python go` |
| `link_key` | `links.link_key`, below | |

`link_key` is the same for every link to one posting, and null when a link might lead to several:

| Link | `link_key` |
|---|---|
| `https://boards.greenhouse.io/acme/jobs/1234567` | `greenhouse/acme/1234567` |
| `https://jobs.lever.co/acme/<uuid>/apply` | `lever/acme/<uuid>` |
| `https://jobs.ashbyhq.com/acme` | null, the whole board |
| `https://www.acme.com/careers/senior-backend-engineer` | `acme.com/careers/senior-backend-engineer` |
| `https://acme.com/careers/engineering` | null, a team page |
| `https://acme.com/jobs?gh_jid=4567&utm_source=x` | `acme.com/jobs?gh_jid=4567` |
| `https://example.com/jobs/view/98765?ref=feed` | `example.com/jobs/view/98765` |

For other sites, a link gets a key if its path has a posting ID after a job page (`/jobs/view/98765`),
ends in a job title on a careers site (`/careers/senior-backend-engineer`), or has a query
parameter that names a posting, such as `jobId` or `gh_jid`. Trailing `/apply` and `/application`
are ignored, and sign-in pages never get a key.

Saved links have no tracking parameters: a validator on `Job.url` and `Job.source_url` passes every
link through `links.clean_link`. It removes `utm_*` and the parameters in `TRACKING`, such as
`gclid`, `fbclid`, `gh_src` and `lever-source`. `ref`, `source`, `src`, `referer` and `referrer`
go only when their value has no digits, because some sites use them for a job's reference number.
The rest of the link is kept as it was. `link_key` ignores these parameters anyway, so cleaning
never changes which jobs match. Links whose host name can't be looked up, such as
`https://jobs..acme.com/`, aren't web links: the job form refuses them and the scout skips them.

## HTTP API

Everything is under `/api`. All routes except `login` and `health` need the session cookie, and a
row that belongs to someone else answers 404. Errors are `{"detail": "message"}`, or FastAPI's list
of validation errors with status 422. The interactive OpenAPI page is at `/api/docs`.

| Method and path | Body | Answer |
|---|---|---|
| `POST /login` | `{username, password}` | Account, and sets the session. 401 if wrong |
| `POST /logout` | | 204 |
| `GET /account` | | `{username, timezone, preferences, pay_minimum, pay_target}` |
| `PUT /account` | `{timezone, preferences, pay_minimum?, pay_target?}` | Account. Pay expectations are gross euros per year, `""` or null for none, and the target can't be below the minimum. A new timezone moves every schedule's `next_run_at` |
| `GET /jobs` | | JobSummary list, best profile fit first, then newest |
| `POST /jobs` | `{company, title, url?, posting_text?, read?: {provider, model?, prompt_id?}}` | 201 JobDetail. 409 if already tracked. `posting_text` is pasted text, at most 20,000 characters. With `read` and a link or pasted text, also queues a read run |
| `POST /jobs/from-link` | `{url, provider, model?, prompt_id?}` | 201 RunSummary of a queued read run, with `job_id` set when the link is already saved. 409 if that job or link is already being read |
| `POST /jobs/{id}/read` | `{provider, model?, prompt_id?}` | 201 RunSummary. 422 without a link or posting text, 409 if already being read |
| `GET /jobs/{id}` | | JobDetail |
| `PATCH /jobs/{id}` | `{follow_up_on, notes}` | JobDetail |
| `PUT /jobs/{id}/posting` | `{status: "open" or "removed", note?}` | JobDetail |
| `PUT /jobs/{id}/posting-text` | `{text}` | JobDetail, with `posting_text` and `posting_pasted_at`. Saves pasted text, at most 20,000 characters; empty removes it |
| `POST /jobs/{id}/events` | `{type, occurred_at?, note?}` | 201 JobDetail. `type` is an application status or `note` |
| `DELETE /jobs/{id}/events/{event_id}` | | JobDetail. 409 for posting events |
| `GET /prompts`, `POST /prompts` | `{name, body, feed_keywords, remote_from}` | Prompt list, or 201 Prompt |
| `PUT /prompts/{id}`, `DELETE /prompts/{id}` | | Prompt, or 204. Deleting also deletes its schedules |
| `GET /schedules`, `POST /schedules` | `{prompt_id, provider, model?, cron, enabled}` | Schedule list, or 201 Schedule with `next_run_at` |
| `PUT /schedules/{id}`, `DELETE /schedules/{id}` | | Schedule, or 204 |
| `POST /schedules/{id}/run` | | 201 RunSummary. 409 if already active |
| `GET /runs` | | The latest 100 RunSummary |
| `POST /runs` | `{prompt_id, provider, model?}` | 201 RunSummary, a run without a schedule. 409 if the prompt is active |
| `GET /runs/{id}` | | RunDetail, with `prompt_text`, `raw_output` and `changes`: the jobs whose timeline the run added to, each `{job_id, company, title, type, note}` |
| `POST /posting-checks` | | 201 RunSummary. 409 if any run is active |
| `GET /notifications` | | `{unread, items}`: how many of all are unread, and the latest 100, newest first |
| `POST /notifications/{id}/read` | | Notification, with `read_at` set. Reading it again keeps the first time |
| `POST /notifications/read-all` | | 204 |
| `GET /profile/cv` | | `{exists, contact, candidate, jobs, templates, styles}` |
| `PUT /profile/cv/contact`, `PUT /profile/cv/candidate` | the object | The profile. Contact fields sent with the candidate are dropped |
| `PUT /profile/cv/jobs/{slug}`, `DELETE /profile/cv/jobs/{slug}` | `{slug, hidden, content}` | The profile. A new `slug` renames the job, refused while a template uses it |
| `PUT /profile/cv/job-order` | list of slugs | The profile |
| `PUT /profile/cv/templates/{name}`, `DELETE /profile/cv/templates/{name}` | `{name, style, selection}` | The profile. A new `name` renames it |
| `GET /profile/cv/templates/{name}/pdf` | | The template as a PDF |
| `POST /profile/cv/import?dry_run=` | a zip of a cv-gen folder | `{saved, jobs, templates, notes}`. Replaces the whole profile |
| `GET /profile/cv/export` | | A zip in cv-gen's layout |
| `GET /jobs/{id}/cvs`, `POST /jobs/{id}/cvs` | `{template, provider, model?, posting_text?}` | TailoredCv list, or 201 TailoredCv with a queued `tailor` run |
| `PUT /jobs/{id}/cvs/{cv_id}` | `{selection, style}` | TailoredCv. Clears the PDF |
| `POST /jobs/{id}/cvs/{cv_id}/pdf`, `GET` the same | | TailoredCv after making the PDF, or the PDF |
| `DELETE /jobs/{id}/cvs/{cv_id}` | | 204. A queued run of it goes too |
| `GET /companies` | | CompanySummary list: saved companies and those that only appear on jobs (`saved: false`, `id: null`), with job, open posting and application counts |
| `POST /companies` | `{name, board_url?, excluded?, excluded_reason?, website?, summary?, headquarters?, size?, notes?, rating?, review_count?, rating_checked_on?, rating_note?}` | CompanyDetail. Adds a company, or updates only the fields given on the one with that name's key |
| `GET /companies/{key}` | | CompanyDetail, with `stats` and `job_list`. 404 when nothing is saved and no job has that key |
| `PUT /companies/{key}` | the same fields | CompanyDetail. Sets every field; a new name moves the jobs (see [Constraints and deletes](#constraints-and-deletes)) |
| `DELETE /companies/{key}?jobs=keep\|delete` | | 204 |
| `POST /companies/{key}/read-website` | | CompanyDetail, with a queued `website` run unless one is active. 422 without a website |
| `GET /companies/{key}/logo` | | The logo as `image/png`, with `Content-Security-Policy: default-src 'none'`. 404 without one |
| `GET /statistics` | | `{totals, boards, sources}`: the figures of every watched board that isn't excluded, with its `state` (`ok`, `not read yet`, `can't read`, `no roles`, `nothing for you`), and of every source jobs come from |
| `GET /health` | | `"ok"` |

`cron` must have five fields. `provider` is `claude` or `codex`.

### Response shapes

```json
{
  "id": 42,
  "company": "Acme",
  "title": "Senior Backend Engineer",
  "url": "https://boards.greenhouse.io/acme/jobs/1234567",
  "source": "Acme careers",
  "source_url": null,
  "remote_rules": "Remote within the EU",
  "pay_minimum": 80000,
  "pay_maximum": 100000,
  "pay_currency": "USD",
  "pay_period": "year",
  "pay_minimum_eur": 64000,
  "pay_maximum_eur": 80000,
  "pay_notes": null,
  "profile_fit": 82,
  "pay_fit": 48,
  "posting_status": "open",
  "failed_checks": 0,
  "removed_by_user": false,
  "application_status": "applied",
  "follow_up_on": "2026-12-15",
  "created_at": "2026-12-03T08:17:40Z",
  "updated_at": "2026-12-04T10:02:11Z",
  "company_excluded": false,

  "contract_type": "Permanent",
  "posted_on": "2026-12-02",
  "profile_fit_rationale": "The stack matches the profile.",
  "last_checked_at": "2026-12-05T08:17:02Z",
  "details": { "Evidence": "Opened the Greenhouse posting." },
  "notes": "Referral from a former colleague",
  "scores": [
    { "id": 3, "scored_at": "2026-12-04T10:02:11Z", "profile_fit": 82, "rationale": "The stack matches the profile.", "source": "read", "provider": "codex", "model": null, "prompt_name": "Backend roles", "run_id": 57, "details": { "Seniority": "Matches yours" } }
  ],
  "events": [
    { "id": 7, "type": "found", "actor": "scout", "occurred_at": "2026-12-03T08:17:40Z", "note": null, "run_id": 51 },
    { "id": 9, "type": "applied", "actor": "you", "occurred_at": "2026-12-04T10:00:00Z", "note": "Via their form", "run_id": null }
  ],
  "reading": false,
  "posting_board": "https://jobs.ashbyhq.com/acme",
  "company_board": null
}
```

That is a JobDetail. A JobSummary has only the fields above the blank line. `company_excluded`
says whether a company with the job's company key is excluded, and `reading` whether a read run
for the job is queued or running. `posting_board` is the link to the careers board the job's link
is on (or, for an embedded posting, the board a check found it on), and `company_board` the board
its company is watched on; either is null when there is none. Events are oldest first. The job
page's **Exclude company** sends `POST /companies` with the job's company name, and **Watch careers
board** sends the same with `board_url` set to `posting_board`.

A RunSummary has `id`, `schedule_id`, `prompt_id`, `provider`, `model`, `trigger`, `status`, the
three timestamps, `summary`, `error`, `jobs_new`, `jobs_updated`, `jobs_removed`, `usage_before`,
`usage_after` and `job_id` (a read run's job). RunDetail adds `prompt_text` and `raw_output`. For a
posting check, `jobs_updated` counts postings still open and `jobs_removed` counts postings removed by that check.

A Notification has `id`, `kind`, `title`, `body` (may be empty), `run_id`, `job_id`, `created_at`
and `read_at`. `dedupe_key` isn't sent.

## Frontend

React with Vite, TypeScript, Mantine for components, TanStack Query for data and react-router for
pages.

- **Data:** `api.ts` has the types and one `request` helper. Query keys are API paths. Every
  successful change refreshes all queries, and every failed one shows its `detail` as a red
  notification. When `/api/account` fails, the app shows the login page.
- **Live runs:** the run list is fetched every 5 seconds while a run is queued or running, and the
  jobs list refreshes when it finishes.
- **Notifications:** fetched every minute once logged in, for the unread count in the header and
  the menu, and again when a run finishes. A notification links to its job, to the Jobs page, or to
  its run as `/runs?run=<id>`, which opens that run on the Runs page.
- **Sorting:** the chosen column and direction are kept in local storage under `jobs-sort`, and
  the Statistics page's under `board-statistics-sort`.
- **Serving:** the build is copied into the api image as `/app/static`. Any path that isn't a file
  and doesn't start with `api/` gets `index.html`, so links such as `/jobs/42` work on reload.
- **Development:** `npm run dev` in `frontend/` serves the app with hot reload and forwards `/api` to
  the api container on port 8000.

## Authentication

- Passwords are hashed with `pwdlib`'s recommended algorithm. Users are created with
  `python -m app.cli create-user`, which allows only one user while scouts use personal AI logins.
- The session is Starlette's signed cookie, holding only `user_id`. It is `Secure`, `HttpOnly` and
  `SameSite=Strict`, and lasts 30 days. Browsers accept `Secure` cookies on `localhost`, so it also
  works without HTTPS on the Pi itself.
- Every query is filtered by the logged-in user's ID, so the data model already supports several
  users.

## Tests

`docker compose run --rm --build tests` runs pytest against a fresh `jobhunter_test` database next
to the real one, migrated with Alembic. Each test starts from empty tables. Nothing goes online: the
AI runners, page checks and feeds are replaced with fakes.

The test client uses `httpx2`, which Starlette asks for. The app itself uses `httpx`. One warning
is filtered in `pyproject.toml`: FastAPI 0.165.1 imports `opentelemetry._logs`, deprecated since
OpenTelemetry 1.46. FastAPI has fixed that, in its pull request 16881, but hasn't released the
fix. Pinning an older OpenTelemetry would also hide it, but the project uses current releases.
Remove the filter once an upgrade of FastAPI includes the fix.

| File | Covers |
|---|---|
| `test_api.py` | Login, ownership between users, queueing rules, status and posting changes through the API |
| `test_jobs.py` | Matching, the two-failure rule, timeline status, manual removal, refusing private addresses, also when a name changes its answer |
| `test_scout.py` | Saving answers, protecting your fields, rechecks, reopening, schedules and clock changes, plan usage, the strict schema |
| `test_identity.py`, `test_links.py` | Company, title and link keys, removing tracking parameters |
| `test_time_limits.py` | Time limits: stopping a step, nesting, and a run limit that can't be swallowed |
| `test_sources.py` | HTML to text, career board links and formats, feed failures and caching, closed notices |
| `test_remote.py` | Which postings are left out as not remote, or remote only from other places |
| `test_blocked_sites.py` | Recognising blocked links, redirects, checks, rechecks, the prompt and Claude's deny rules |
| `test_importer.py` | The tracker import |
| `test_notifications.py` | Each kind of notification, telling things once, never failing a run for them, and the API |
| `test_migrations.py` | The migrations match the models, and the preferences keep their text when their column is renamed |
| `test_companies.py` | Adding, listing, editing, renaming and deleting companies, statistics from timelines, reading a website and drawing its logo |
| `test_cv.py` | Importing and exporting cv-gen files, checks of hidden and deleted items, no contact details in prompts, the profile and tailoring APIs, the whole tailor run |
