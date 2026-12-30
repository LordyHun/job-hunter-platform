# Project memory

Shared memory for agents working on this repository: where the project stands, the decisions behind
it, and a log of the work. `AGENTS.md` says how to keep it current. Details about the owner's own
install and data go in the git-ignored `private/MEMORY.md`.

## Current state (2026-12-18)

**Built**

- Docker compose with `db`, `api`, `worker` and `tests`. FastAPI, SQLAlchemy and Alembic on the
  backend (Python 3.15), React, Vite and Mantine on the frontend (Node 26). Postgres 19.
- Scout runs on a Claude or ChatGPT subscription through the `claude` and `codex` CLIs, with web
  search as their only tool. Job feeds and watched career boards supply postings for the AI to
  judge: seven feeds, two project portals for contract work (freelancermap and GULP, issue 50),
  and boards on Ashby, Greenhouse, Lever, Personio, Teamtailor and Workable.
  A prompt's **Remote from** countries leave out, without AI, postings that clearly aren't remote
  roles open to someone there.
- Posting checks without AI: at the start of every run, from the Check postings button, and daily.
  Two failed checks remove a posting, one open result reopens it, and the user can mark a posting
  removed or open by hand.
- A timeline per job, application status from the timeline, duplicate detection, import of the old
  Excel tracker, and plan usage on each run: ChatGPT's before and after, Claude's weekly and
  5-hour limits after, read from its streamed answer, with the full name of the model it used.
- A detailed profile in cv-gen's structure, imported and exported as cv-gen files, sent to the
  scout without contact details, and **Tailor CV** on a job's page, which picks prepared items
  and makes a PDF through cv-gen (2026-12-07, pull request 44).
- Notifications in the app, with read tracking: failed runs, new jobs, a plan limit 80% used,
  and follow-up dates. Docker's logs are limited to 50 MB per container.
- Jobs from a link alone, and **Read with AI** on any job (issue 46, 2026-12-08): the posting is
  read without AI where its board or page allows, then an AI pulls out its facts with quotes and
  scores it. Embedded Ashby and Greenhouse boards (`?ashby_jid=`, `?gh_jid=`) are found and
  checked through the board's API. A posting that can't be read, such as one on LinkedIn, can
  have its text pasted on Add job or the job's page (issue 68, 2026-12-18), which readings never
  replace.
- Pay as an advertised range with its value in euros per year at the ECB's reference rates, and
  pay notes (issue 28), and two scores per job: **profile fit** from the AI and **pay fit** from
  code, against the minimum and target pay on the Profile page (issue 45, 2026-12-09). Every
  profile fit is kept with its AI, model and time, for comparing the AIs.
- Companies (issues 26 and 27, 2026-12-09): every company saved or seen on a job, each with a
  page for its details, a hand-entered rating, a logo and summary read from its website without
  AI, statistics from its jobs' timelines, renaming that moves its jobs, and deleting with or
  without its jobs. A **Statistics** page (2026-12-10) shows how each watched careers board does
  and where all jobs come from, and a job whose posting is on a supported careers board offers
  **Watch careers board** on its page (2026-12-10).
- What a saved job's application form says about contractors, on Ashby and Greenhouse (issue 64,
  2026-12-16), shown under its contract. Facts say only what the posting says.
- A README with a tour of every page and screenshots of a made-up copy, docs in `docs/`, and
  these agent files.
- CI in `.github/workflows/ci.yml`: ruff, mypy, tests, Biome on the frontend, image build and a
  start-up check on arm64. No deployment step. In the repository's settings: CodeQL's default
  setup (Python, TypeScript, Actions), Dependabot alerts, secret scanning and push protection.

**Verified:** 438 backend tests, ruff, mypy, Biome and the TypeScript check pass, and CI passes on
GitHub. Each feature was also tried in the browser on a separate test copy. The owner's install
runs on a Mac.

**Plan:** the milestones and issues of the GitHub repository. Close or update an issue when the work
on it changes.

**Not done or not tested yet**

- Running on the Raspberry Pi, including a reboot there, and the Claude CLI on the Pi's memory page
  size.
- A Claude scout run with the streamed output (2026-12-10): its reading was only tried on a short
  real answer, not on a run with web searches.
- Whether the AIs stay off the blocked sites. Claude's deny rules were written from its docs and
  have only been tested as command-line arguments.
- Monitoring and log viewing for the machine and containers: issue 37. The app's notifications
  can't say that the worker or the machine is down.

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
- The Raspberry Pi is a temporary host, so deployment work such as monitoring shouldn't depend on
  it.
- Notifications are only shown in the app. Nothing is sent to an outside service.
- Later, if wanted: résumé tailoring, reading email, marking jobs as ghosted automatically,
  provider fallback, API keys and more users, backups.

## Log

Newest first.

### 2026-12-29

- **A scout no longer loses its jobs when one is added while it saves (issue 71).** The whole answer
  was saved in one transaction, so a job the user added in between broke the unique constraint and
  took the scout's other jobs with it. The error handler then failed too, since it read `run.id`
  before rolling back, and the run ended as "Stopped before it finished". Now each job is committed
  on its own, its application form is read before anything is written, and a job added in the
  meantime is updated like any saved one. `execute` rolls back first and keeps the database's own
  message without the statement, and `POST /jobs` answers 409 instead of 500 when a scout was first.
  A scout that fails partway now keeps the jobs it had saved. No migration. Verified: ruff, mypy and
  438 tests pass (4 new), and seven checks each undid one piece and saw a test fail. The issue's
  reproduction, with a request from another thread during the save, ends right in both orders. That
  was outside Docker (Python 3.15.0b4, Postgres 16); ruff, mypy and the 438 tests then passed on the
  real images too. Not tried: a real AI run. Open: a read run that adds a job from its link can
  still fail if the user adds the same one in the moment between its look-up and its insert. That
  matters more with a second worker (issue 67).

### 2026-12-18

- **An open posting shows as "live".** At the owner's request, after they took the Posting
  column's "Open" badge for their application status and set three jobs' status again. The Jobs
  list's badge and the company page's job table now say live; the data and API still say `open`,
  and the Companies and Statistics columns that count postings still say Open. `how-it-works.md`
  and the README's Jobs tour say what the Posting column shows, and `jobs.png` and `company.png`
  were retaken from a test copy with made-up data. Verified: Biome, and the image build's `tsc`
  and Vite build, pass, and on the test copy both pages showed Live. Not tried: sorting by
  Posting, whose order is unchanged. No backend change, so the backend tests weren't run.

- **Pull requests 69 and 66 deployed.** On the deployed api and worker, migrations `730f659342cb`
  and `2333666243a2` are applied, `jobs.posting_pasted_at` and `users.preferences` exist, and the
  preferences text came through. The served page has the Posting text card, and a job's detail has
  `posting_text` and `posting_pasted_at`. Not tried: pasting a posting on the install, or a read run
  on pasted text with a real AI. Going back to earlier code now needs
  `alembic downgrade cd5d05fef7c7` first.

- **Pull request 66 brought up to date with `main` and merged.** Pull request 69 had been merged
  first, and its migration `730f659342cb` and this one, `2333666243a2`, both followed
  `cd5d05fef7c7`. Merged `main` into the branch, kept both log entries, and pointed
  `2333666243a2`'s `down_revision` at `730f659342cb`, which is allowed because it had only been
  applied to test copies. The migration test now goes down to `730f659342cb`. Verified on a
  separate project: ruff, mypy, Biome, `tsc` and 434 tests pass, with one migration head.

- **Pasted posting text (issue 68).** At the owner's request, after a job whose posting was only on
  LinkedIn and whose application link was a recruiter's form on a hiring system: that page has the
  title, a place and the form's questions, no description, and its text loads only in a browser.
  Such a job got web search and a fit from its title alone. Now **Add job** has a **Posting text**
  box (company and title are then needed, and no link is), and the job page has a **Posting text**
  card to paste, edit or remove it. Migration `730f659342cb` adds `jobs.posting_pasted_at`. Pasted
  text is read whatever its length and without web search, quotes are checked against it, and
  neither read runs nor the scout replace it; `PUT /jobs/{id}/posting-text` saves it, and
  `POST /jobs` takes `posting_text`. Read with AI now shows for a job with text but no link.
  Verified: ruff, mypy, Biome, `tsc` and 433 tests pass (4 new), six checks each undid one piece and
  saw a test fail, and the migration went down and up. In the browser on a made-up copy: a
  recruiter-style job added with pasted text, its queued read run through the worker's own code with
  only the page and the AI's answer staged (no web search, "Read from the text you pasted", facts
  and pay from the text), edit, remove, pasting on a job without a link, and a phone-sized screen.
  Retook `add-job.png` and `read-with-ai.png`; the other shots still match. Not tried: a real AI
  run. Open: pull request 66's migration `2333666243a2` also follows `cd5d05fef7c7`, so whichever
  merges second must point its `down_revision` at the other's.

### 2026-12-16

- **`users.profile` is now `users.preferences`.** At the owner's request, after a diagram of the
  tables made it look as if the profile didn't follow cv-gen. The column is the free text the
  Profile page already calls Preferences; the profile in cv-gen's structure is in `cv_profiles`,
  `cv_jobs` and `cv_roles`. Migration `2333666243a2` renames the column, and `GET` and
  `PUT /account` now say `preferences`. The prompts are worded as before. The tracker import now
  reports "Preferences imported". Verified on a separate project: ruff, mypy, Biome, `tsc` and 430
  tests pass (1 new: the text survives the migration both ways). On a test copy with made-up data
  on the old schema, starting the new api migrated it, the Profile page showed the text, saved an
  edit and kept it after a reload, and a scout prompt built from it had the new text and no pay
  figures. Not tried: a real AI run. Not deployed. Once it is, going back to earlier code also needs
  `alembic downgrade 730f659342cb`, since that code looks for the old column.

- **Application forms, and facts that are only about the posting (issue 64).** The owner found a
  job whose contract read "Full-time employee; arrangement for ... B2B contracting not specified",
  while its application form says there are no B2B contracts. Two causes. The form is in neither
  Ashby's job board API nor the page's HTML. And nothing told the AI to keep the candidate out of
  the facts. `sources/application_form.py` now reads the form's questions for each job a scout
  run saves and each posting a read run reads, never for whole boards: from Greenhouse's board
  API (`questions=true`), and for Ashby from the GraphQL address its own application page uses.
  Ashby's `robots.txt` disallows `/api/`; its terms, privacy and security pages say nothing about
  automated access, and the owner chose to read the forms unless that is outright forbidden. The
  form's statements about contractors, B2B or direct employment are kept word for word in
  `details["Application form"]`, shown under Contract. Read with AI gets the whole form and can
  quote it. `app/facts.py` has the rule both prompts now give (remote rules, contract and pay
  notes are only what the posting says, nothing about the candidate or their countries), and
  `stated` drops "not specified" parts from a contract, whatever the AI answers. No migration.
  Verified: ruff, mypy, Biome, `tsc` and 429 tests pass (32 new), and twelve checks each undid one
  piece and saw a test fail. One real Ashby form and one real Greenhouse form were read by the new
  code. The same two postings went to Codex three times with the old scout prompt and three times
  with the new one, without web search: the old one wrote that the candidate's country "is listed
  as eligible" in remote rules once, the new one never did, though its evidence named the country
  once. In the browser on a made-up copy, the job page showed "Full-time employee" and the form's
  words under it. Not tried: a whole scout run, or Read with AI with a real AI. Saved jobs keep
  their old facts until Read with AI is used on them.

### 2026-12-12

- **Dependabot alerts and CodeQL on (issue 9, pull request 63).** At the owner's request, turned on
  through the API in the repository's settings, with no files here: Dependabot alerts, which also
  turned on the dependency graph (185 packages from `uv.lock`, `package-lock.json` and the
  workflow's actions), and CodeQL's default setup (Python, JavaScript/TypeScript and Actions, on
  pushes to `main`, pull requests and weekly). Dependabot's own pull requests (security and version
  updates) stay off. Not covered: the base images and the two AI CLIs the `Dockerfile` installs.
  First findings on `707dfaa`: no Dependabot alerts, and five CodeQL alerts, all Python. Four were
  real: the `\(.*?\)` in `company_key` and links' job-page pattern took time growing with the square
  of the length (32,000 "(" took 2.4 s, "job-" repeated to 32,000 characters 0.5 s), and both read
  company names and links from feeds. Both are now linear and give the same results as the old
  patterns, so saved company and link keys still match. The fifth is a test asserting that the
  prompt names linkedin.com, not a URL check: dismissed as used in tests, at the owner's go. The
  README says what the checks cover. Verified: ruff, mypy and 397 tests pass (28 new: both helpers
  checked against the old patterns, and long hostile input under a 2-second limit), and with the old
  patterns back the two speed tests fail. Merged as `30ec605` on 2026-12-16, where CodeQL's scan of
  `main` closed the four alerts, and deployed: on the install, every saved company key still
  matches, the old and new job-page checks agree on every saved link, and 200,000 "(" take 0.01 s.

- **The work-log hook asks in a real session (issue 7, pull request 62).** In a Claude Code session
  (2.1.345) started in the main checkout, changing `.claude/settings.json` and ending the turn
  brought the hook's request, which this entry answers. Before that, the transcripts on the owner's
  Mac show it ran at about 200 stops in 25 sessions and never asked: those sessions had logged
  first, or changed files only in worktrees under `.claude/worktrees/`, which the main checkout's
  git ignores, so the hook can't see them. A request is recorded in the transcript's
  `stop_hook_summary` under `hookErrors`. The command now runs the script only when it exists, so a
  session whose project folder is a desktop-app scratch workspace (one on 2026-12-09 got "Hook
  script appears to be missing") stops quietly; such a session gets no request at all. Verified by
  piping input to the new command in sh, bash and zsh: it asks for an unlogged change, stays quiet
  when the hook is already active or the script is missing (a path with a space), and still exits 1
  when the script fails. Not known: whether this session ran the new command or the one it loaded at
  start. Not tried: a scratch-workspace session with the new command.

### 2026-12-11

- **Issues tidied after a review of the open ones.** At the owner's request, closed issue 2 (the
  data moved to the Pi on 2026-12-07), 15 and 24 (pull request 44; how a longer profile changes
  plan usage was never measured) and 22 (a comment lists the sources added and those left out,
  with reasons); their cards moved to Done. Commented on issue 3 (no copies off the Pi yet), 7
  (no real firing in this Mac's transcripts, and one "Hook script appears to be missing" in a
  session whose project folder was a scratch workspace) and 23 (its text doesn't match the work
  done). Still open from the review: issue 9 is off (Dependabot alerts disabled, code scanning
  not set up), and issues 45, 46 and 50 aren't on the project board. The personal-term scan of
  the comments found nothing.

- **Rule: a feature change updates its docs and the README's tour.** At the owner's request,
  added to `AGENTS.md`'s rules: the README (its list, tour and setup sections), `how-it-works.md`,
  `architecture.md` and the screenshots in `docs/images/` change with the feature they describe,
  and screenshots come from a test copy with made-up data. Not checked: whether the docs match the
  code today.

### 2026-12-10

- **A tour of the app in the README, with screenshots (pull request 61).** At the owner's request,
  the README now opens with what the app does and a tour of every page: Jobs, a job's page, Add job
  and Read with AI, tailored CVs, prompts and schedules, runs, notifications, companies, statistics,
  the profile and a phone-sized screen, then the docs' big-picture diagram. The setup sections are
  unchanged. The 18 screenshots in `docs/images/` (2.1 MB, 256-colour PNGs with no metadata) come
  from a test copy filled through the app's own models with made-up companies (sample names such as
  Acme Rockets and Contoso), a made-up person, figures, runs and notifications; date fields are
  shown as dd/mm/yyyy. The scripts that fill and photograph it aren't in the repository. Verified:
  every claim in the text was checked against the code (four were reworded), every image and anchor
  resolves, gitleaks found nothing, and the text and the data behind the screenshots were scanned
  for the owner's company names and personal terms; two made-up pay ranges and one company name that
  matched were changed and four screenshots retaken. On GitHub, on the pushed branch: all 18 images
  load, every section link works, and the right-aligned images and the Mermaid diagram render;
  looked at in a narrow window only.

- **Pull request 60 merged and deployed.** Both CI checks passed; merged as `0a17dcf` with the
  same files as `9676e4a`, and the branch deleted on GitHub and locally. On the deployed api and
  worker, cv-gen has the fix. With a real profile, a template whose job places two highlights
  ahead of its bullet point, and page 1 also showing the first, kept the second before the
  bullet point through `clean_choice` and cv-gen's markdown; both templates still render as
  before. Not tried: a real tailoring run.

- **Tailored CVs keep highlights' places among the bullet points (pull request 60).** cv-gen's
  fix (its pull request 3, `c93146a`): a highlight placed among a job's bullet points that page
  1 also shows used to be skipped before it was placed, so the bullets after it moved up one
  place. The app now pins `c93146a` (`uv.lock` regenerated with uv 0.13.13, which also wrote lock revision 5;
  nothing else changed). `tailoring._later_page` dropped those highlights' positions itself, which
  caused the same shift whatever cv-gen did, so it now keeps every position for a highlight that
  exists and lets cv-gen leave out what page 1 shows. The tailoring prompt says so, so the AI can
  keep the base template's positions. Verified: ruff, mypy and 367 tests pass (1 new: two
  positioned highlights, page 1 showing the first, checked in cv-gen's markdown), and the new
  test failed both with `main`'s `tailoring.py` and with the old cv-gen pin. Not tried: a real
  tailoring run, or a PDF in the browser. Moved onto main after pull request 59, where ruff,
  mypy and 369 tests pass. Not deployed.

- **Watch a company's careers board from a job's page.** At the owner's request, after a
  read-only look at their install showed that the boards added the day before gave little, and
  that the week's best roles were on Ashby boards of companies nobody watched. Job details now
  have `posting_board`, the link to the board the job's link is on (for an embedded posting, the
  board a check found), and `company_board`, the board its company is watched on. The job page
  shows **Watch careers board** when the posting is on a supported board and the company is
  neither watched nor excluded: it sends `POST /companies` with the job's company name and that
  board, and then reads **Board watched**, opening the company's page. No migration. Verified:
  ruff, mypy, Biome, the image build's `tsc` and 350 tests pass (2 new), and three checks each
  undid one piece (the embedded posting's board ignored, other users' companies counted, the
  posting's link kept instead of its board's) and saw a test fail. In the browser on a made-up
  copy: the offer on an Ashby job, watching it (the company page then showed the board as
  watched), no offer on a plain link or for an excluded company, Board watched for a company
  already watching a Lever board, the offer on an embedded Greenhouse posting, and the popover on
  a phone-sized screen. Not tried: a scout run reading a board watched this way, though it is the
  same company row the Companies page saves. Moved onto main after pull request 58, where
  ruff, mypy, Biome, `tsc` and 368 tests pass.

- **Boards claim their earlier sends.** The Statistics page's first real run showed a watched
  Greenhouse board with roles for you and 0 sent: its postings link to the company's own site,
  so the migration's link-key backfill couldn't match the 12 sent earlier. Now every board read
  links sent postings with no source or company whose key the board still lists
  (`_claim_earlier_sends`). A feed's send, which has a source, and other users' sends stay as
  they were. Verified: ruff, mypy and 366 tests pass (1 new), and three checks each undid one
  piece (the claim, the source condition, the user condition) and saw the test fail. A
  read-only dry run on a real install read every watched board: 12 of 46 unlinked sends would
  be linked, all that board's; the rest came from feeds.

- **Statistics page for watched careers boards.** At the owner's request, after a look at their
  install showed newly watched boards gave few jobs and nothing said which boards were worth it,
  or that some couldn't be read (a failed read was only logged). Migration `cd5d05fef7c7` adds
  `board_reads` (one row per watched board per scout run: roles listed, roles "for you", which
  name a feed keyword and pass Remote from, or a short error) and `sent_postings.source` and
  `company_id`, filled in for postings already sent from a board by matching their link keys.
  Board reads are added in `build_prompt`, which commits before the AI runs, so a failed run
  still records them; they're a table of their own since the scout never writes a company. A
  job counts for the sent posting matching its `source_url`. `board_stats.py` works out the
  figures, `GET /statistics` serves them, and the new **Statistics** page (menu, and a link on
  Companies) shows totals, a sortable table per board with a state (can't read, no roles,
  nothing for you, not read yet) and filters, and **Where jobs come from**: the boards together,
  each feed, the AI's own search, added by hand and the tracker, with sent, saved of sent, open,
  median and best fit, applied. A board's figures count only reads of its current board.
  Verified: ruff, mypy, Biome, `tsc` and 365 tests pass (5 new, incl. the migration both ways),
  after moving the branch onto pull request 55. Five checks each undid one piece (the board on
  sent postings, Remote from in "for you", reads of an earlier board, the migration's link match,
  the failed-reads streak) and saw a test fail; the streak test was added after the first check
  missed it. In the browser on a test copy with three staged scout runs and made-up companies,
  before the rebase: totals, states with a 404 error shown, the filters, sorting with unknowns
  last, the sources table, the Companies link, and a phone-sized screen, where the filter
  became wrapping chips. Not tried: a real run, and the page on the owner's data. Feeds' sent
  postings before the deploy have no source, so feeds' "sent" starts at the deploy.

- **Rule: delete a branch once its pull request is merged.** At the owner's request, added to
  `AGENTS.md`'s rules: on GitHub and locally, unless another worktree still has it checked out.
  Applied to pull request 55's branch. Branches merged before the rule are still there (12 on
  GitHub, 17 locally). GitHub's "Automatically delete head branches" setting is off and was left
  alone.

- **Pull request 55 merged and deployed.** Both CI checks passed; merged as `e3c6f59` with the same
  files as `acf0e50`. On the deployed worker, `claude.run` with Haiku and no tools returned the
  answer, `claude-haiku-5-5` and both limits from the real CLI.

- **Claude's plan usage and model on its runs (pull request 55).** The owner saw no usage on Claude
  runs. The worker never asked, on the belief that `claude setup-token` logins can't read their
  limits. That was wrong: the CLI reports them in its streamed output. The Claude runner now uses
  `--output-format stream-json --verbose` and keeps three messages: `system`/`init` (the full model
  name, which replaces `runs.model`, so profile fit history names it), the last `rate_limit_event`
  (its `unifiedWindows`, `utilization` a share from 0 to 1), and the `result`. The weekly window
  becomes `usage_after` in the usual format, with the 5-hour one in `short_limit`. Claude can't be
  asked before a run, so its runs have no `usage_before`. A failed answer keeps its usage through
  `RunnerError.usage`, so a run stopped by the limit shows it and the 80% notification works for
  Claude too. Runners now return an `Answer` (text, model, usage), saved by `runners.keep_answer`.
  The Runs page shows "31%" with "5-hour limit: 7%" under it, and the scout line on the Jobs page
  names both. No migration. Verified: ruff, mypy, Biome, `tsc` and 360 tests pass (12 new), and
  seven checks each undid one piece (last report, model, the worker's overwrite, a failed run's
  usage, the ×100, the short limit, the output format) and saw a test fail. The parser read a real
  stream captured from the pinned CLI (2.1.336). In the browser on a test copy with made-up runs:
  the Runs column, the scout line and "Claude, claude-opus-5-5" in a job's history. Not tried: a
  whole Claude scout run with web searches. Open: the 5-hour limit doesn't notify, and ChatGPT's
  short limit, where a plan has one, isn't shown.

### 2026-12-09

- **Watched boards' older roles, postings judged once, and contract projects (issue 42).** At
  the owner's request, after a read-only dry run on their install showed where scout runs lost
  roles: 78% of fetched postings were older than the search window, so a newly watched company's
  open roles never reached the AI, while project portals' postings (mostly not Python roles)
  filled a third of the 60 places and runs a few hours apart re-sent the same postings. Now a
  new table `sent_postings` (migration `f3a9c1d7e5b8`) remembers each posting sent, by link
  key, once a run succeeds, and later runs leave it out; watched boards' postings skip the date
  window (feeds keep it); a contract project must name a feed keyword in its title or skill
  tags (freelancermap's `skills`, GULP's JSON-LD skills); `Posting.work_mode` from Ashby's and
  Lever's `workplaceType` and Teamtailor's `remoteStatus` leaves hybrid and on-site roles out
  under Remote from; `known_jobs` lines carry the job's link (blocked links as null) and the
  prompt says a posting under another link is judged on its own, and that listed postings are
  judged whatever their date. Verified: ruff, mypy and 341 tests pass (12 new; 348 after merging pull request 53), six checks each
  undid one piece and saw a test fail, and the migration went down and up. Run outside Docker
  (Python 3.15.0b4, Postgres 16). freelancermap's live list was looked at in a browser: all 22
  "python" projects named Python in their text, 2 in their titles, and most had no skill tags.
  The two watched boards that returned nothing (a Lever and a Workable board) were checked in a
  browser and really list no roles. Not tried: a real run; the first one after deploying has a
  backlog of old board roles, which the 60 places spread over several runs. Pull request 53 merged
  first, so this migration follows its `e2b7c4d9f160`.

- **When each job last changed, and the jobs each run changed.** At the owner's request: a run
  that removed a job didn't say which. Runs never delete jobs; they mark the posting removed, so
  the job was in Closed or All with nothing pointing to it. Migration `e2b7c4d9f160` adds
  `jobs.updated_at` and `job_events.run_id`. A `before_flush` listener in `models.py` moves
  `updated_at` whenever any other column but `last_checked_at` changes value, or a timeline entry or
  profile fit is added or deleted, so a check finding a posting as it was doesn't count, and a
  re-scoring scout run does. Renaming a company sets it in its bulk update. Existing jobs got their
  latest entry or score, never later than the migration. Scout, posting check and read runs record
  their run on the entries they make; `GET /runs/{id}` lists them as `changes`, and the Runs
  page's run window shows them with links. The Jobs list has a sortable **Updated** column, and
  the job page shows "Last updated" and links each run-made entry to its run. Verified: ruff, mypy,
  Biome, `tsc` and 320 tests pass (7 new, incl. the migration), and four checks each undid one
  piece and saw a test fail. Run outside Docker (Python 3.15.0b4, Postgres 16; the PDF tests need
  Pango, so CI covers them). In the browser on a made-up copy: Updated sorted a job removed by
  two posting checks first, the run window listed it as "Posting removed", and its timeline linked
  to the run. Not tried: a real scout run.

- **Contract projects from freelancermap and GULP (issue 50).** At the owner's request, following
  the issue's plan. `sources/projects.py` reads both like feeds, for the first three keywords,
  every six hours, with the generic User-Agent. freelancermap: its list page's
  `ProjectSearch` React data (`remoteInPercent=100`, all countries, newest first), keeping only
  `contracting` projects at 100% remote; its `remote` filter value returns onsite roles, `100`
  works. GULP's list is a browser-only app, so its own search API is asked (POST, `remote: true`,
  20 newest) and each project's details once per process for the full text and rate, never the
  contact person. Postings get `contract` (the prompt marks them `"kind": "contract project"`, and
  a saved job without the AI's contract type gets "freelance or contract") and `remote_share`
  (from "remote 90%" text; below 100 is "not remote" for Remote from). Rates are read from the
  text into pay ("EUR 82 (hour)"). Posting checks: freelancermap keeps closed projects online
  with the same text and only its page data's `active` says so; GULP projects are asked of its
  API (404 removed). Read with AI reads GULP projects through the API. The JSON-LD helpers moved
  to `sources/job_data.py`. Verified: ruff, mypy and 329 tests pass (22 new, made-up pages), and
  six checks each undid one piece and saw a test fail. Run outside Docker (Python 3.15.0b4,
  Postgres 16). The pages and API answers were looked at in a browser on 2026-12-09, but neither
  this environment nor the Mac's could reach the sites from code, so the readers haven't run
  against the live sites with the app's User-Agent, and no closed GULP project was seen (only that
  unknown ones answer 404). Open: issue 50's question of an account on either portal.

- **Prompts page warns about scoring rules in a prompt.** Since issue 45 the app owns scoring,
  so a prompt that sets its own weighting contradicts the profile fit rules the prompt builder
  adds. The Prompts form now shows a yellow note while the text mentions a pay fit, has a line
  with two or more percentages and mentions scores or weights, or gives scores out of 100. It
  only warns; saving still works. Verified: Biome and `tsc` pass; the check was run in Node
  against an old-style weighted Scoring section (warned), the new wording with pay floors and an
  equity percentage (no warning), "Weight skills 60% and seniority 40%" and "80/100" (warned).
  Not tried in the browser. Also looked into contract project sites: freelancermap's and GULP's
  terms forbid passing listings on to others but say nothing against automated access, and their
  robots.txt allows the project lists, so neither went into `blocked_sites.py`; Malt has no public
  project list. Reading them is planned in issue 50.

- **Company data and a page per company (issues 26 and 27).** At the owner's request. Migration
  `d8f3a5b2c417` adds to `companies`: website, summary, headquarters, size, notes, a rating with
  review count, date checked and note, a logo and `website_read_at`; and `runs.company_id`. Jobs
  still join companies by key, with no foreign key, so a company only on jobs has no row: the API
  addresses companies by key (`/companies/{key}`) and lists both kinds. Any company can be saved
  without a board or exclusion; `POST /companies` now only changes the fields given; `PUT` sets
  all, and a new name rewrites its jobs' `company` and `company_key`, refused (409) rather than
  merging when the name is another saved company's or a title clashes. `DELETE ?jobs=keep|delete`.
  **Read website** queues a `website` run (no AI): the home page through posting checks' guarded
  fetch (now `fetch_public`, returning bytes), its description as summary only when empty, and its
  icon redrawn by Pillow (now a direct dependency) as a 128 px PNG, never SVG, served with
  `default-src 'none'`. Stats (median days live, reply rate and median reply time from Applied to
  Screening/Interviewing/Offer/Rejected, waiting, ghosted) are worked out when read. Defaults
  chosen without the owner: the rating is typed in, with a "Look it up" Google search link, as
  issue 41 plans; extra fields kept are headquarters, size and notes; the summary isn't AI-written
  or sent to the AI. Verified: ruff, mypy, Biome, `tsc` and 307 tests pass (14 new), migration
  down and up. Run outside Docker (Python 3.15.0b4, Postgres 16). In the browser on a made-up
  copy, with only the website's pages staged: the list (5 companies, filters, logo and initials),
  a company page with stats checked by hand, editing and renaming (the job page followed), adding
  by name, deleting a company only on jobs with its jobs, and a phone-sized screen. Open: issue
  41's blocking of Glassdoor and giving ratings to the AI; no logo fetched from a real site yet.

- **Profile fit history, to compare the AIs (added to pull request 48).** At the owner's request,
  scores are a timestamped list of which AI scored a job and when. New table `job_scores`
  (migration `c6e2f8a1d935`); `jobs.record_score` appends one entry per scoring (scout, read,
  import) with provider, model (null = the CLI's default; its actual name isn't recorded yet),
  prompt name, run and the judged details, and keeps `jobs.profile_fit` as the latest. Existing
  scores became first entries, attributed to the job's latest successful read run when there is
  one (a later scout re-score would be misattributed), else `import` or `earlier` with no AI. The
  job page shows **Profile fit history**. Verified: ruff, mypy, Biome, `tsc` and 293 tests pass
  (4 new, incl. the migration), and two checks on the migration's run choice each failed a test.
  In the browser on a test copy: three entries (Claude opus, ChatGPT default, before history),
  newest first. Open: no view comparing providers across jobs yet.

- **Pay as a range, and profile fit split from pay fit (issues 28 and 45).** At the owner's
  request, following the decisions in both issues. Migration `b4d1c9e7a206`: `jobs.compensation`
  becomes `pay_minimum`, `pay_maximum`, `pay_currency`, `pay_period`, `pay_minimum_eur`,
  `pay_maximum_eur` and `pay_notes`; `fit_score` and `fit_rationale` are renamed `profile_fit` and
  `profile_fit_rationale`; `users` gets `pay_minimum` and `pay_target` (gross euros per year). The
  migration reads the saved pay text with `app/pay.py`'s parser and keeps any text that says more
  than its figures as pay notes, and its downgrade gives the text back. Non-euro ranges get their
  euros from the worker at the start of the next run, since the migration doesn't go online. The
  AI answers (scout and Read with AI) now give pay as figures, currency, period and notes, and a
  profile fit that leaves out pay, location and the company. Pay fit is never stored: the API
  works it out from the range's midpoint (100 at the target, 0 below the minimum, linear between,
  null without published pay). Expectations are never sent to an AI. Day rates count 220 days, a
  month 12, an hour 8 × 220. Rates: the ECB's daily XML, read at most twice a day in memory; its
  terms allow reuse with the ECB named as source, which the Profile page does. The Jobs list has
  Profile and Pay fit badges, a Pay column sorted by midpoint, and **Hide pay below my minimum**
  (jobs without pay stay); the job page explains the pay fit. Existing fit scores became profile
  fits as they were, though some may have weighed pay: **Read with AI** re-scores one job, and a
  bulk re-score isn't built. Verified: ruff, mypy, Biome, `tsc` and 289 backend tests pass (30
  new, including the migration both ways on saved text), and six checks each undid one piece
  (midpoint, 220 days, notes kept, later conversion, unknown never replacing known, the quote
  rule) and saw a test fail. Run outside Docker this time (Docker Hub refused pulls): Python
  3.15.0b4 and Postgres 16, so CI is the check on the real images. In the browser on a test copy
  with made-up jobs: expectations saved, pay fits and the euro and original amounts shown, ties
  ordered by pay fit, the filter hid one job and kept those without pay, sorting by pay, the job
  page's explanation, and the list on a phone-sized screen. Not tried: a real AI run with the new
  answer format, or the ECB from the worker (blocked here).

### 2026-12-08

- **Read and score a job from its link, and Read with AI (issue 46).** At the owner's request,
  after a job added by link stayed almost empty. **Add job** takes a link alone (company and title
  optional), and the job page has **Read with AI**. Both queue a `read` run (migration
  `a7e3f19c0d52`: `runs.job_id`, `runs.url`, `jobs.board_url`). The worker reads the posting
  without AI first (`sources/posting_reader.py`: the board's API, an embedded board, the page's
  JSON-LD `JobPosting`, else its text), then the AI returns facts with quotes and a fit score
  (`reading.py`), with web search only when no text could be read. Decided with the owner: an AI
  fact replaces a saved one only when its quote is found in the posting's text, otherwise it
  fills empty fields only; company, title and the user's fields never change; each change goes on
  the timeline. The AI and criteria prompt are chosen in the form and remembered in the browser,
  defaulting to ChatGPT and the first prompt (the owner hadn't answered those questions; easy to
  change in `ReadWithAi.tsx`). Embedded boards (`?ashby_jid=`, `?gh_jid=`): posting checks read
  the page once for the board it loads, keep the posting's board link if that board lists it,
  and are unclear until then, never open. A read run with a prompt doesn't count as that prompt's
  search or block its runs. Verified on a separate project: ruff, mypy, Biome, `tsc` and 256
  backend tests pass, and seven checks each undid one piece and saw a test fail. The three PDF
  tests couldn't run there (no Pango; Debian's mirror was blocked), so CI covers them. In the
  browser on a test copy with made-up data, through the worker's own code with only the board read
  and the AI's answer staged: a link alone showed "Reading the posting" and opened the new job
  with its facts, fit and a "Details updated" entry; Read with AI on a feed job replaced its
  quoted remote rules, kept its pay (the quote wasn't in the posting) and filled the contract;
  the form fit a phone-sized screen. Not tried: a real AI run, or a real embedded page (this
  environment couldn't reach the owner's example site). Open: the owner's three open questions in
  issue 46 (criteria, AI, scoring on add) were built with the recommended answers.

### 2026-12-07

- **Pull request 44 merged and deployed.** cv-gen's library API was merged there first (its pull
  request 2, with a merge commit, so the commit `uv.lock` pins is on its `main`). CI passed on
  44, which was merged as `ac7a3c3` with the same files as the branch, and the owner's install
  was rebuilt from `main`. Their own data is noted in `private/MEMORY.md`.

- **Every CV is compact.** The owner saw 3-page CVs: compact was an
  off-by-default setting on each template, and an import set it off. cv-gen's compact layout
  replaces an "Earlier Experience" section with `compact_earlier_experience`; CVs now always use
  it when the profile has the summary and the template has that section, and otherwise say "Not
  compact". The setting is gone from the tables (the unmerged migration `c00fd8a6babc` was
  edited; it had only been applied to test copies), the API and the pages. A compact tailoring
  prompt tells the AI to leave that page empty, and the template's version is kept. New
  templates get an Earlier Experience page. Verified: ruff, mypy, Biome, `tsc` and 235 tests
  pass, with tests for both cases; on the owner's test copy their two templates and a tailored
  CV went from 3 pages to 2.

- **Detailed profile from cv-gen, and Tailor CV (pull request 44).** At the owner's request the
  app now holds a profile in cv-gen's structure (migration `c00fd8a6babc`: `cv_profiles`,
  `cv_jobs`, `cv_roles`, `tailored_cvs` and `jobs.posting_text`). The database is the master copy;
  a cv-gen folder or zip is imported (`import-cv` or the Profile page) and exported back. Contact
  details are kept apart and never sent to an AI. The Profile page has tabs for summary and skills,
  experience (with hiding a job), CV templates with a PDF preview, contact details, and import and
  export. The scout prompt gets a summary of the profile, postings naming more of its skills go
  first, and the answer adds `matched_skills`, `missing_requirements` and `seniority_fit`. A job's
  page has **Tailor CV**: a `tailor` run, with the AI chosen each time and no tools, picks and
  orders prepared highlights, bullet points and a wording variant from a template, never rewording;
  the picks can be changed before **Make PDF**, rendered by cv-gen, which is now a dependency
  (a library API on its branch `claude/library-api`, `07a05cb`). Verified on a separate project:
  ruff, mypy, Biome, `tsc`, the frontend build and 233 tests pass. In the browser on the test copy
  with made-up data: a zip import, a saved headline, hiding a job, a template PDF, and a tailor run
  through the worker's own code with only the AI's answer staged. The prompt had the posting and
  none of the contact details or the hidden job, the card showed reasons, gaps and warnings, a
  "CV picked" notification came, an unticked bullet point left the PDF, and an export imported
  again. The cv-gen commit is pushed and `uv.lock` points at its GitHub tarball; the images built
  from these files passed the tests, started, and ran both AI tools. Open: a job's hidden flag isn't in the export, as cv-gen has none;
  no real AI run; keyword suggestions and rescoring jobs on demand aren't built.

### 2026-12-06

- **Exclude company from a job's page (pull request 43).** At the owner's request, the job page has
  an **Exclude company** button next to **Mark as removed**: a popover with an optional reason,
  which sends the existing `POST /companies` with the job's company name. Afterwards the button
  reads **Company excluded** and links to the Companies page, where the exclusion is undone. Every
  job endpoint now fills in `company_excluded` (before, only `GET /jobs` did), so the job page
  knows. A watched company that is excluded keeps its board in the database but is no longer read.
  Verified on a separate project: ruff, mypy, Biome, `tsc` and 219 tests pass, and two checks each
  undid one piece (the job page not told, another user's exclusion counting) and saw a test fail. In
  the browser on the test copy: excluding "Acme Rockets" with a reason turned the button into
  **Company excluded**, the Companies page listed it under Excluded with the reason, To review hid
  the job, and the buttons wrapped well on a phone-sized screen. Deployed to the owner's install.

- **Fairer places for the AI, and descriptions no longer keep foreign-only roles (pull request
  40).** The first real run with Remote from sent 60 postings
  and the AI took none: one watched board had 22 of the places, and many postings limited to
  other countries got through because their descriptions named a welcome place. Now every board
  and feed takes turns, each newest first, with watched boards first in each turn; before, all
  watched boards went ahead of the feeds, so one company's board could fill a third of the
  places. And a posting whose location or title names only other places is left out whatever its
  description says: in a dry run, all 26 that descriptions had kept were wrong, kept by "anywhere
  in Poland", "anytime, anywhere", "a global leader", privacy notices for the European Economic
  Area or "the EU AI Act". The cost is the rare "United States" posting whose text also hires in
  Europe. (A middle step, ignoring only "global", "international" and "worldwide" in descriptions,
  was tried first and left those 26.) Verified on a separate project: ruff, mypy and 217 tests
  pass, and three checks each undid one piece and saw a test fail. A dry run against the owner's
  data, rolled back, with live feeds and boards (Remotive skipped), on the same postings: the old
  code sent 60 of 72, 28 of them naming only other places, with 33 left out as remote only from
  elsewhere; the new code sent all 34 that passed, none naming only other places, with 71 left
  out. Cities aren't in the country list, so "San Francisco" or "New York; Remote" still go to
  the AI. Deployed to the owner's install, where a real ChatGPT run then sent the same 34, saved
  one job with a "1 new job found" notification, and removed one job at its second failed check.

- **No python.org feed, and no timezone in the prompt.** At the owner's request the Python.org
  feed is gone again: it has no dates, so its postings would be sent on every run. The prompt no
  longer names the user's timezone after the date ("Today is 2026-12-06."), since a place there
  steers the AI to local, lower-paid roles; a test checks it. Remote from now asks for the
  countries an employer can hire you in, usually where you are registered for tax. Verified on a
  separate project: ruff, mypy, Biome, `tsc` and 213 tests pass, and the new test fails with the
  timezone back.
- **Leaving out roles that aren't remote from your countries, without AI (pull request 39).**
  Prompts have a new **Remote from** setting (migration `5d2c8e7a41b9`): countries,
  checked against a list in `app/sources/remote.py`, which knows each country's areas such as
  the EU, Europe and EMEA. When set, feed and board postings are left out before the AI only in
  clear cases: nothing says remote (or the location says onsite or hybrid), or the location or
  title names only other places and the description names neither the country, its areas nor
  "anywhere". "US" and "UK" only count in capitals, so "join us" isn't a place. Postings from
  sites that only list remote roles have a new `remote` flag and skip the first test: without
  it, a live run dropped a Jobicy role in "Europe" and a Himalayas role open to dozens of
  countries as not remote. The worker logs the counts. Verified on a separate project: ruff,
  mypy, `tsc` and 212 tests pass, and 11 checks each undid one piece and saw a test fail. On
  today's live feeds (Remotive skipped), 92 of 254 Python postings were left out for a home in an
  EU country, and every one was read: all were limited to other countries or regions, onsite or
  hybrid. In the browser on the test copy, the Prompts page saved "portugal, uk" as "Portugal,
  United Kingdom" and refused "Europe" with "Unknown countries: Europe". Not tried: a real AI
  run.
- **More job sources (pull request 39).** The owner found issue 23
  (the app suggesting companies) off target: they wanted the search widened to boards and
  companies the current sources miss. New feeds: We Work Remotely's back-end RSS, Working Nomads'
  JSON, the Python.org job board's RSS, and the newest "Ask HN: Who is hiring?" thread through
  the HN Search API (top-level comments of the form "Company | Title | Location"). New career
  boards: Personio (its public XML feed, read in English and in the default language, since a
  posting's text is only in the language it was written in) and Teamtailor (`/jobs.rss`), both
  common with European companies. XML is read with ElementTree; expat 2.9.0 in the image refuses
  entity bombs, and a test checks that. The 60 places for the AI are now shared out: watched
  boards first, then the feeds taking turns, each newest first. Without that, We Work Remotely's
  full-stack feed (hundreds of big companies' jobs of every kind) filled all 60, so that feed was
  dropped. Left out on purpose: EU Remote Jobs (its terms forbid automated access), Arbeitnow (no
  remote Python roles in 300 jobs), SmartRecruiters (mostly large enterprises, one board had
  5,000 roles, and its list has no descriptions), and Recruitee (needs each company's token from
  10 February 2027). Verified on a separate project: ruff, mypy, Biome, `tsc` and 177 tests pass,
  and 15 checks each undid one piece and saw a test fail. Each new feed was read live once, and
  real Personio and Teamtailor boards were read and their postings checked: a real posting came
  back open and a made-up one removed. In the browser, the Companies page took a Personio and a
  Teamtailor link and refused a North American Teamtailor one. A prompt built for "python" on the
  test copy sent postings from a watched Teamtailor board, Hacker News, Python.org, We Work
  Remotely and Working Nomads. Not tried: a real AI run with the new sources. Open: issue 23's
  text doesn't match this work yet.

### 2026-12-05

- **Notifications and log limits.** The worker now saves notifications in a new `notifications`
  table (migration `976904993ceb`): a failed run, including one cut off by a restart, with its
  error; new jobs, best fit first; a plan limit 80% or more used, once per limit period; and a
  follow-up date that has arrived in the user's timezone, once per job and date, for the last 7
  days and not for rejected, withdrawn or not-proceeding applications. They are only shown in the
  app, as the owner chose. A Notifications page lists them with the time each was read, the header
  and menu show the unread count, checked every minute, and links open the job or the run
  (`/runs?run=<id>`). An error while making them is logged and never fails a run or stops the
  loop. `db`, `api` and `worker` now log with Docker's `local` driver, at most five 10 MB files
  each. Monitoring and log viewing went to issue 37, written so it doesn't depend on the Pi.
  Verified on a separate project: ruff, mypy, Biome, `tsc` and 160 tests pass, and nine checks each
  undid one piece and saw a new test fail. With the duplicate check undone, the unique constraint
  still stopped repeats, so only the follow-up test caught it. In the browser: a real Claude run
  without a token gave "Run failed", follow-ups came for a job due today and an overdue one but not
  a rejected one, and a staged ChatGPT answer gave "4 new jobs found" and "86% of the ChatGPT
  plan's limit is used". A second staged run repeated neither. Opening a run or job from a
  notification marked it read, Mark all read cleared the count, a changed follow-up date brought a
  new one, and the unread count showed in the header on a phone-sized screen. The worker's
  container used the `local` log driver. Not tried: a real ChatGPT run, or the 60-second refresh
  on its own.
- **Time limits for whole steps.** httpx's timeouts only limit each wait for data: a test page
  sending a byte every 3 seconds took 42 seconds with `timeout=20`, and a slower one could hold
  the single worker for days, blocking every run. A new `time_limits.time_limit` uses the alarm
  signal: 60 seconds for each page fetch with its redirects, feed and career board, and 90 minutes
  for a whole run. Nested limits share the alarm, the earliest wins, and the run's `RunTooLong` is
  a `BaseException`, so the feed reader's `except Exception` can't swallow it. Verified: ruff,
  mypy and 153 tests pass, each new test fails with its piece undone, and through `worker.tick` a
  posting check gave up on a page trickling a byte every 2 seconds after 60 seconds and finished
  with "Unclear: 1.". The 90-minute limit was only tried with a short value in a test.
- **Three frontend fixes from the review, and page caching.** Job sites opened from the app no
  longer get its address as the Referer: the source link has `rel="noreferrer"` and the page sets
  a no-referrer policy. A day without a time, such as a posting date, no longer shows a day early
  west of UTC. Only a 401 shows the login page; other failures show the error and **Try again**.
  While testing, a browser kept `index.html` from an earlier build, with its old scripts, because
  the page had no `Cache-Control`. It now gets `no-cache`, and the hashed scripts are unchanged.
  Verified: Biome, `tsc`, ruff, mypy and 147 tests pass. `formatDate` was run under Los Angeles,
  Athens and Auckland time, and on a test copy in the browser: both job links had `noreferrer`,
  the posting date was right, a stopped database showed the error page, Try again recovered once
  it was back, logging out showed the login page, and the page answered `no-cache` and a 304.
- **Tracking parameters, and fixes from a review of the whole project.** Job links and source
  links are saved without `utm_*`, click ids such as `gclid` and `fbclid`, or job-board source tags
  such as `gh_src` and `lever-source`, through a validator on `Job`. `ref`, `source` and `src` go
  only when their value has no digits, as some sites use them for the job's reference. Existing
  rows aren't rewritten until they are saved again. Three review findings fixed:
  - A link whose host name can't be looked up (`jobs..acme.com`) raised in the posting check and
    failed every run. `web_link` now rejects it, so the job form refuses it, the scout skips it
    and a check calls it unclear.
  - A name that answered the check with a public address and the connection with a private one
    got through. httpcore's `trace` extension now checks the address each connection reached,
    before anything is sent.
  - A run left "running" by an error while saving how it ended blocked its schedule until a
    restart. The worker now marks such runs failed at every tick, not only at start.

  Verified on a separate project: ruff, mypy and 146 tests pass, each new test fails with its fix
  undone, real pages and an http-to-https redirect load through the new check, and in the browser
  the job form refused a bad link and saved a tracked one cleaned. Open from the review: Claude's
  WebFetch runs in the worker outside this address check, and two checks close together count as
  two in a row.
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
