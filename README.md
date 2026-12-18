# Job hunter

A self-hosted job scout for a Raspberry Pi 5. It searches for roles on a schedule using your own
Claude and ChatGPT subscriptions, reads public job feeds and company career boards, checks daily
whether saved postings are still open, and keeps a timeline for every job. It tells you in the
app when a run fails, new jobs turn up, a plan limit is nearly used or a follow-up is due.

![The Jobs page: jobs sorted by profile fit, with pay fit, pay, posting status and your status](docs/images/jobs.png)

The screenshots on this page come from a test copy filled with made-up data. Every company,
person, job and figure in them is invented.

- **Finds jobs for you.** An AI searches the web and judges postings from seven job feeds, two
  contract-project portals and the careers boards of companies you watch, against a prompt you
  write. Code throws out the clear misses first, such as roles that aren't remote from where
  you can be hired.
- **Scores every job twice.** The AI's profile fit says how well your skills and experience
  match. Pay fit is worked out by the app from the advertised range, in euros per year, and the
  minimum and target pay you set, which never go to the AI.
- **Keeps track without AI.** Saved postings are checked every day, a posting gone twice in a row
  is marked removed, duplicates are caught, and every job has a timeline. The AI never touches
  your status, notes or follow-up dates.
- **Tailors your CV.** From your own prepared highlights and bullet points, an AI picks what
  suits a posting, and [cv-gen](https://github.com/LordyHun/cv-gen) makes the PDF. Nothing is
  reworded.
- **Uses the subscriptions you already have,** through the official `claude` and `codex`
  command-line tools, and shows how much of each plan's limit a run used.
- **Stays on your own machine,** reachable only from your devices over Tailscale.

## A tour

- [Jobs](#jobs)
- [A job's page](#a-jobs-page)
- [Adding a job from a link](#adding-a-job-from-a-link)
- [Tailored CVs](#tailored-cvs)
- [Prompts and schedules](#prompts-and-schedules)
- [Runs](#runs)
- [Notifications](#notifications)
- [Companies](#companies)
- [Statistics](#statistics)
- [Profile](#profile)
- [On a phone](#on-a-phone)

### Jobs

The page at the top: every job, best profile fit first. **To review** holds new jobs whose
posting is still open, **In progress** your applications, **Closed** the rest, and **All**
everything. Any column sorts, **Updated** brings what the last runs changed to the top, and
**Hide pay below my minimum** leaves out jobs that publish lower pay while keeping those that
publish none. The **Posting** badge says whether the job's ad is still up (**live**), and
**Your status** where your application stands.

**Run scout now** queues a search with the prompt and AI you pick, and **Check postings**
visits every saved posting without AI. Under them: what the last scout run found and how much
of the plan's limits is used, and what the last posting check saw.

### A job's page

![A job's page: badges, posting buttons, notes, a tailored CV and the timeline](docs/images/job.png)

Everything about one job:

- **Your notes, follow-up date and status.** The status is the timeline's latest status entry,
  so an interview added with last Tuesday's date counts from last Tuesday.
- **The timeline,** with who made each entry: you, the scout, a posting check, an AI read or the
  import. Entries made by a run link to it.
- **Posting buttons.** **Mark as removed** for a page that stays up after the role is filled,
  and **Mark as open** to undo it. Checks and scout runs leave your word alone.
- **The facts:** pay and pay notes, how the pay fit was worked out, remote rules, contract, what
  the application form says about hiring contractors, and where the job came from.
- **Exclude company,** so the scout never brings its jobs again, and **Watch careers board**
  (below, under [Companies](#companies)).

Every profile fit a job gets is kept, with the AI, its model and its reasons, so you can compare
how Claude and ChatGPT judge the same role:

<img src="docs/images/profile-fit-history.png" width="620" alt="Profile fit history: ChatGPT gave 88 with Read with AI, Claude gave 84 in a scout run">

### Adding a job from a link

<img src="docs/images/add-job.png" width="380" align="right" alt="The Add a job form: a recruiter's link, the posting's text pasted in, and the company and title">

Found a role yourself? **Add job** takes a link alone. The app reads the posting without AI
where it can: through the careers board's API, from the job data many pages carry for search
engines, or from the page's text. Then an AI pulls out the facts, each with a quote, and scores
the fit. A fact replaces a saved one only when its quote really is in the posting.

Some postings can't be read: one on LinkedIn, say, whose only other link is a recruiter's
application form. Paste the posting's text into **Posting text**, with the company and title. The
AI then reads your text instead of the link, without searching the web, and later readings never
replace it. A job's page has a **Posting text** card for pasting or changing it later.

**Read with AI** does the same for a job you already have, with the AI and prompt you choose,
and the timeline lists every change with the old value.

<br clear="right">

![Read with AI on a job's page: pick the AI and the prompt whose criteria judge the fit](docs/images/read-with-ai.png)

### Tailored CVs

**Tailor CV** on a job's page starts from one of your CV templates and asks Claude or ChatGPT,
without any tools, to pick and order your prepared highlights and bullet points for this
posting, and to say what the posting asks for that none of them show. You can change the picks,
then **Make PDF** renders it with cv-gen, adding your contact details, which no AI ever sees. The
tailored CV card is in the job page screenshot above, and the same editor shapes your templates
under [Profile](#profile).

### Prompts and schedules

![A prompt: what to look for, the feed keywords and the countries you can be hired from](docs/images/prompts.png)

A prompt says what you want in your own words. Its **feed keywords** decide which postings from
feeds and watched boards are worth the AI's time, and **Remote from** lists the countries an
employer can hire you in, so postings that are clearly on-site, hybrid or remote only elsewhere
are left out before the AI sees them. The app adds the rest: your preferences and a summary of
your profile, the companies you excluded, the jobs you already have, and up to 60 new postings.

<img src="docs/images/schedule.png" width="420" align="right" alt="A schedule: prompt, AI subscription, model and cron timing">

Schedules run a prompt on Claude or ChatGPT at set times, in your own timezone, from presets
such as "Every day at 08:17" or a cron line. A schedule that missed several runs while the
machine was off runs once, not for each one it missed.

<br clear="right">

### Runs

![The Runs page: scout runs, posting checks, CV tailoring and job reads, with plan limit used](docs/images/runs.png)

Every scout run, posting check, job read, CV pick and website read, with its result and the
plan limit it used: before and after for ChatGPT, and after, with the 5-hour limit, for Claude.
A run's window lists the jobs it found, removed, reopened or updated, the exact prompt it sent
and the AI's raw answer.

<img src="docs/images/run.png" width="620" alt="A run's window: the jobs it changed and the prompt it sent">

### Notifications

![Notifications: a follow-up due, a plan limit nearly used, new jobs, a failed run and jobs read](docs/images/notifications.png)

Failed runs with their error, new jobs with the three best fits, a plan limit 80% used,
follow-up dates that have arrived, and jobs read or CVs picked. They are shown only in the app,
and the header counts the unread ones.

### Companies

![The Companies page: every company saved or seen on a job, with its board, rating and counts](docs/images/companies.png)

Every company you saved or have a job from, with logos read from their websites. Watch a
company's careers board on Ashby, Greenhouse, Lever, Personio, Teamtailor or Workable, and every
scout run sends the AI its new roles that name a feed keyword. Exclude a company, and the scout
never saves its jobs.

![A company's page: what you keep about it, a hand-entered rating, and statistics from its jobs' timelines](docs/images/company.png)

A company's page keeps what you know about it, and a rating you look up yourself through its
**Look it up** link, since review sites such as Glassdoor forbid automated access. Its figures
come from its jobs' timelines: how long postings stay up, how often and how fast the company
replied to your applications, and how often it ghosted you.

When a job's posting is on a careers board the app reads, its page offers to watch that board:

<img src="docs/images/watch-board.png" width="620" alt="Watch careers board on a job's page">

### Statistics

![Statistics: how each watched careers board does, and boards that need a look](docs/images/statistics.png)

How each watched careers board does: how many roles it lists, how many are for you, how many the
AI was sent and how many became jobs, the best fit and your applications. Boards that can't be
read or list nothing are flagged, so a renamed board doesn't go unnoticed. Below, where all your
jobs come from:

![Where jobs come from: watched boards, each feed, each AI's own search, jobs you added and the old tracker](docs/images/statistics-sources.png)

### Profile

![The Profile page: your preferences, minimum and target pay, and timezone](docs/images/profile.png)

Your preferences go with every prompt. Your pay expectations never leave the app. The detailed
profile keeps your experience in cv-gen's format: a summary, skills and highlights, past jobs
with their bullet points, and CV templates that pick which items go on a CV and in what order.
Import it from cv-gen's folder as a zip and export it back. Contact details are kept apart, and
a hidden job never goes on a CV or to an AI.

![A CV template: highlights on page 1 and each job's bullet points, ticked and ordered](docs/images/cv-templates.png)

### On a phone

<img src="docs/images/job-phone.png" width="300" alt="A job's page on a phone">

Every page works on a small screen, so you can check a new job or set a status from your phone
over Tailscale.

## How it works

```mermaid
flowchart LR
    subgraph sources["Where jobs come from"]
        feeds["Job feeds and<br/>project portals"]
        boards["Career boards of<br/>companies you watch"]
        ai["AI web search<br/>Claude or ChatGPT"]
        you["You, with Add job"]
        tracker["Old Excel tracker,<br/>imported once"]
    end
    feeds -- "new postings to judge" --> ai
    boards -- "new postings to judge" --> ai
    ai -- "jobs that fit" --> jobs[("Your jobs")]
    you --> jobs
    tracker --> jobs
    checks["Posting checks,<br/>no AI"] -- "still open or gone" --> jobs
    jobs --> pages["Jobs page and<br/>a timeline per job"]
```

The AI only searches and judges. Plain code does the bookkeeping: leaving out clear misses,
spotting duplicates, keeping history and checking postings. Web content is treated as hostile:
the AI tools get web search and nothing else, data from the web is escaped in prompts, and
posting checks never open private addresses. LinkedIn and levels.fyi are never opened, as their
terms forbid automated access.

| Container | What it does |
|---|---|
| `db` | Postgres |
| `api` | FastAPI, plus the React app |
| `worker` | Runs the scouts and posting checks. Only this one sees your AI logins |

More in the docs:

- [How the app works](docs/how-it-works.md): finding jobs, scout runs, posting checks, the timeline
  and duplicates.
- [Architecture and data formats](docs/architecture.md): containers, the worker, the database, the
  AI's answer format and the HTTP API.

## Set up

You need Docker and Tailscale on the Pi.

1. Create your settings file and fill in the first two values:

   ```bash
   cp .env.example .env
   ```

2. Check that the AI tools run on the Pi. Both should print a version:

   ```bash
   docker compose run --rm --build --no-deps worker sh -c "claude --version && codex --version"
   ```

   If one crashes with a message about page size, add `kernel=kernel8.img` to
   `/boot/firmware/config.txt` and reboot.

3. Start everything:

   ```bash
   docker compose up -d --build
   ```

4. Create your login. It asks for a password:

   ```bash
   docker compose exec api python -m app.cli create-user YOUR_NAME --timezone Europe/Athens
   ```

5. Make it reachable from your Tailscale devices. This prints the address:

   ```bash
   sudo tailscale serve --bg 8000
   ```

## Log in to the AI tools

You only need the ones you plan to use.

**Claude:** run `claude setup-token` on any computer, paste the result into `.env` as
`CLAUDE_CODE_OAUTH_TOKEN`, then run `docker compose up -d`. The token lasts a year.

**ChatGPT:** turn on device code login in ChatGPT's security settings, then run this while no scout
is running:

```bash
docker compose exec worker codex login -c 'cli_auth_credentials_store="file"' --device-auth
```

Scouts count towards your normal plan limits. The Runs page shows how much of the limit was used:
before and after each run for ChatGPT, and after each run for Claude, which only reports it with an
answer. Both logins are for your own searches only, so the app allows one user until it supports
API keys.

## Import an old tracker

Put the `.xlsx` tracker and `.md` prompt in `old_stuff/`, which git ignores. Running it twice is safe.

```bash
docker compose run --rm -v "$PWD/old_stuff:/import:ro" api python -m app.cli import /import --feed-keywords python
```

## Import a cv-gen profile

The Profile page imports a zip of [cv-gen](https://github.com/LordyHun/cv-gen)'s data folder. To
import the folder itself instead, mount it read-only. `--dry-run` checks it and saves nothing:

```bash
docker compose run --rm -v "/path/to/cv_source:/import:ro" api python -m app.cli import-cv /import --dry-run
```

## Logs

```bash
docker compose logs --since 1h worker
```

Docker keeps at most five files of 10 MB for each container, set in `compose.yaml`.

## Back up

```bash
docker compose exec -T db pg_dump -U jobhunter jobhunter > backup.sql
```

## Develop

Run the tests, which use their own empty database:

```bash
docker compose run --rm --build tests
```

Lint the backend with ruff, whose rules are in `backend/pyproject.toml`:

```bash
docker compose run --rm --build tests sh -c "ruff check . && ruff format --check ."
```

Type-check the backend with mypy:

```bash
docker compose run --rm --build tests mypy
```

Lint the frontend and check its formatting with Biome:

```bash
docker compose run --rm --build frontend-lint
```

After `npm install` in `frontend/`, `npm run format` there applies the formatting and the safe fixes.

On pushes to `main` and on pull requests, [GitHub Actions](.github/workflows/ci.yml) runs these
checks and the tests, builds the images and checks that the app starts. It runs on arm64, like the
Pi, and needs no secrets.

GitHub's own security checks are turned on in the repository's settings, with no files here:
CodeQL's default setup scans the Python, TypeScript and workflow code on pushes to `main`, on pull
requests and once a week, and Dependabot alerts on known vulnerabilities in the packages locked in
`backend/uv.lock` and `frontend/package-lock.json` and in the workflow's actions. The base images
and the two AI tools installed in the `Dockerfile` aren't covered. Secret scanning and push
protection are on too.

For live frontend changes, run `npm install` and `npm run dev` in `frontend/` while the containers
are up. After changing `backend/app/models.py`, create a migration:

```bash
docker compose run --rm --build -v "$PWD/backend:/app" tests alembic revision --autogenerate -m "what changed"
```

The tests fail while the models differ from the migrations.

## Credits

[remote-ledger](https://github.com/dark-matter08/remote-ledger) was one of the inspirations for this
project, and one of the things I checked out before starting work on it.

CVs are rendered by [cv-gen](https://github.com/LordyHun/cv-gen), the author's own CV generator,
installed as a library. The detailed profile uses its JSON format.

This project is licensed under the GPL-3.0.
