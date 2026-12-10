# Job hunter

A self-hosted job scout for a Raspberry Pi 5. It searches for roles on a schedule using your own
Claude and ChatGPT subscriptions, reads public job feeds and company career boards, checks daily
whether saved postings are still open, and keeps a timeline for every job. It tells you in the
app when a run fails, new jobs turn up, a plan limit is nearly used or a follow-up is due.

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
