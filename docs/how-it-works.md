# How the app works

This guide explains what the app does and why, from the point of view of someone using it. For the
code, the database and the data formats, see [architecture.md](architecture.md).

## The big picture

The app finds jobs, keeps one record per job, checks whether each posting is still open, and keeps a
timeline of what happened to every job. AI does the searching and judging. Plain code does the
bookkeeping: spotting duplicates, recording history and never touching the fields that are yours.

```mermaid
flowchart LR
    subgraph sources["Where jobs come from"]
        feeds["Job feeds such as<br/>RemoteOK, Himalayas<br/>and Hacker News"]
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

Postings from feeds and career boards never become jobs on their own. They are handed to the AI,
which decides which ones fit your prompt.

## Pages

| Page | What it's for |
|---|---|
| **Jobs** | Every job, with the **Run scout now** and **Check postings** buttons. Search by company or title, sort by any column, or add a job by hand. **Updated** is when anything about a job last changed, by a run or by you; sort by it under **All** to see what the last runs removed or changed. |
| **Job** (click a title) | The job's details, your notes and follow-up date, your application status, the posting buttons, tailored CVs and the timeline. |
| **Prompts** | What the scout looks for, the keywords used to filter job feeds, and the countries an employer can hire you in. |
| **Schedules** | When each prompt runs, and on which AI subscription. |
| **Runs** | The last 100 scout runs and posting checks, with their results, errors, the jobs each one found, removed, reopened or updated, the exact prompt sent and the AI's raw answer. |
| **Notifications** | Failed runs, new jobs, a plan limit nearly used and follow-up dates. The header shows how many are unread. |
| **Companies** | Every company you saved or have a job from, with its logo, rating and counts of jobs, open postings and applications. Filter by watched, excluded or applied to. **Add** saves any company, with or without a careers link to watch. |
| **Statistics** | How each watched careers board does: when it was last read, how many roles it lists and how many of those are for you, how many were sent to the AI and became jobs, and boards that can't be read or list nothing. Below, where all your jobs come from. See [Statistics](#statistics). |
| **Company** (click a company) | What you keep about it, its rating, statistics from its jobs, and its jobs. **Edit**, **Read website** and **Delete** are here. A job's page links to its company. |
| **Profile** | Your preferences, which go with every prompt, your minimum and target pay, which never do, your timezone, and your detailed profile: skills, past jobs, CV templates and contact details, in [cv-gen](https://github.com/LordyHun/cv-gen)'s format. |

The Jobs page has four views:

| View | Shows |
|---|---|
| To review | Status New or Interested, the posting isn't removed, and the company isn't excluded |
| In progress | Applied, Screening, Interviewing or Offer, even if the posting has since been removed |
| Closed | Everything else: rejected, ghosted, withdrawn or not proceeding, plus removed postings and excluded companies you never applied to |
| All | Every job |

The **Posting** column shows what the checks last saw of the job's ad: **live** while it is
up, then **not found once**, **unverified**, **removed** or **removed by you** (see
[Posting status](#posting-status)). It says nothing about your application, which is under
**Your status**.

Each job has two scores from 0 to 100, shown as badges ("?" when unknown):

- **Profile** is the AI's judgement of how well your experience and skills fit the role. Pay,
  location and the company don't count towards it.
- **Pay fit** is worked out by the app, not the AI, from the middle of the job's advertised pay
  range in euros per year and the minimum and target pay you set on the Profile page: 100 at or
  above your target, 0 below your minimum, and in between in a straight line. A job that doesn't
  publish pay has no pay fit, and the AI never estimates one.

Every profile fit a job is given is kept: its page lists them under **Profile fit history**, with
when, which AI and model, the criteria and the reasons, so you can compare how the AIs score the
same job. Use **Read with AI** with another AI to add one. The badge shows the latest.

The list goes by profile fit, best first, with equal ones by pay fit. **Hide pay below my minimum**
leaves out jobs whose pay is published and below your minimum, and keeps those without published
pay.

## Companies

A company is in the list once you save it or have a job from it. Jobs belong to a company by its
name, read the way [duplicates](#how-duplicates-are-spotted) are, so "Acme Ltd" and "ACME" are
one company. The scout never writes anything on a company.

A job whose posting is on a careers board the app reads (Ashby, Greenhouse, Lever, Personio,
Teamtailor or Workable, including a board shown inside the company's own page once a check has
found it) has **Watch careers board** on its page. It saves the company with that board, and from
then on every scout run reads it and sends the AI each of its roles that names a feed keyword,
once. It is the quickest way to watch the companies behind jobs you find yourself. Once a
company's board is watched, the button reads **Board watched** and opens the company's page, where
**Edit** changes or clears the board.

- **Edit** changes every field: name, website, careers board to watch, what they do,
  headquarters, size, a rating, notes, and whether it is excluded. A new name moves the company's
  jobs to it. It is refused when another company already has that name, or when both names have a
  job with the same title, so two companies are never merged by accident.
- **Read website** opens the home page once, without AI, and keeps its icon as the logo and its
  own description as the summary, only when you haven't written one. Like posting checks, it never
  opens private addresses or blocked sites. The icon is redrawn by the app as a small PNG, and the
  file as fetched is never kept or shown.
- **Rating** is typed in by hand. Review sites such as Glassdoor don't allow automated access, so
  **Look it up** only opens a web search for the company's name and "Glassdoor" in a new tab.
- **Delete** asks what happens to the company's jobs: keep them, which only forgets what you saved
  about the company, or delete them with their timelines, notes and CVs.

The statistics come from the company's jobs and their timelines:

| Figure | How |
|---|---|
| Live for | For postings taken down, the median number of days from the posting date (or when it was found) to when posting checks saw it gone, which can be a day or two after it really went |
| Open ones up for | The median age of the postings still open |
| Replied, reply time | Of the jobs with an Applied event, how many later have Screening, Interviewing, Offer or Rejected, and the median time from applying to the first of those |
| Waiting, ghosted | Applications whose status is still Applied, or is Ghosted |

## Pay

Pay is kept as the advertised range: a minimum and a maximum, the currency and what one figure
pays for (a year, month, week, day or hour). It is shown in euros per year too, for example
"52,000–65,000 EUR/year (60,000–75,000 USD/year)", at the European Central Bank's daily reference
rates. A month counts 12 times, a day rate 220 working days and an hour rate 8 hours of those
days. Anything else said about pay, such as equity or a bonus, is kept as **pay notes**, and so is
pay text without figures, such as "Competitive".

## Where jobs come from

1. **AI web search.** Each scout run sends your prompt to Claude or ChatGPT. The AI searches the web
   for roles posted since two days before the last successful run of that prompt, or in the last 7
   days if there wasn't one. The two days of overlap catch anything the last run missed.
2. **Job feeds:** RemoteOK, Remotive, Himalayas, Jobicy, We Work Remotely (back-end jobs),
   Working Nomads, and the newest "Ask HN: Who is hiring?" thread on Hacker News, where many small
   companies post. Each feed address is read at most once every six hours, and their terms ask for
   a link back, so jobs found through a feed link to the feed's page as their source.
   **Project portals**, freelancermap and GULP, are read the same way, for freelance and contract
   projects, many of them advertised by brokers: from freelancermap, the newest fully remote
   freelance projects; from GULP, the newest projects that allow remote work, each with its own
   page's text. Their postings are marked as contract projects for the AI, with an hourly or
   daily rate when the text names one. Both portals' terms limit use to your own purposes and
   forbid passing listings on, which this app keeps to, and contact people's details are never
   read.
3. **Career boards** of companies you watch, on Ashby, Greenhouse, Lever, Personio, Teamtailor or
   Workable. Every open role on the board is read. Personio and Teamtailor are common with European
   companies that the big job boards miss.
4. **By hand**, with **Add job** on the Jobs page. A link alone is enough: the app reads the
   posting and an AI scores it (see [Reading a job from its link](#reading-a-job-from-its-link)).
   Without a link, give the company and title. Use this for LinkedIn and levels.fyi too, which the
   app doesn't search or open because their terms forbid automated access, and paste the
   posting's text so the AI can read it.
5. **The old tracker**, imported once from Excel (see [Importing the old tracker](#importing-the-old-tracker)).

Postings from feeds and boards are only passed to the AI if they:

- mention one of the prompt's feed keywords in the title or description. A contract project
  must name it in its title or its skills: the portals' searches find any project whose text
  mentions the keyword, such as "Python a plus" in an Ansible project,
- haven't been sent to the AI before. Each posting is judged once, by its link, so a posting
  reposted under a new link counts as new. A run that fails doesn't count as having sent them,
- were published inside the search window, for feeds. A watched career board's roles are sent
  whatever their age, so the roles already open at a company you start watching are judged too.
  The first runs after that work through them, up to 60 at a time,
- aren't from an excluded company,
- aren't saved already. A saved job whose posting a check removed still counts as new, because the
  role may be advertised again, and
- may be remote roles open to you, if the prompt's **Remote from** lists the countries an employer
  can hire you in: usually where you are registered for tax, which may not be where you are. Only
  clear cases are left out, without AI: a posting that never says remote (or says onsite or
  hybrid), one that Ashby, Lever or Teamtailor marks as hybrid or on-site in a field of its own,
  whatever its text says, and one whose location or title names only other places, such as "US only", and not
  your country, a region it is in (such as the EU, Europe or EMEA) or "anywhere". Places named in
  the description don't change that: in real postings they were "anywhere in Poland", "a global
  leader", privacy notices for the European Economic Area or "the EU AI Act", not where the
  employer hires. Jobs from sites that only list remote roles, such as RemoteOK, count as remote.
  A project that names a share of remote work below 100%, such as "Vienna (remote 90%)", is
  left out as not remote: the rest of the time is in the client's office.
  Anything else goes to the AI, since leaving out a good role costs more than letting a bad one
  through. The worker's log says how many were left out and why.

Up to 60 that pass go to the AI. Every career board and feed takes turns, each newest first, and
in each turn the boards of companies you watch come first. So a feed that lists hundreds of jobs,
or a company advertising dozens of roles, can't fill every place.
A prompt without feed keywords skips feeds and career boards completely.

### Statistics

Every scout run notes, for each watched board, how many roles it listed, how many of those name
one of the prompt's feed keywords and aren't left out by **Remote from** ("for you"), or why it
couldn't be read. It also notes where each posting it sent to the AI came from. A board that
can't be read used to be skipped without a word; now it shows on the **Statistics** page, with the
error and how many reads in a row failed.

The page starts with totals for the boards you watch: how many there are and how many need a
look, the roles they list now, the roles for you, how many were sent to the AI, the jobs saved
from those and the best fit, and how many you applied to. The table below has one line per board,
sortable by any column, with filters for boards that gave jobs, have roles for you now, need a
look (can't be read or list no roles) or have nothing for you. A board's figures start again when
its company's board changes.

**Where jobs come from** puts every job under the source it was found through: the watched boards
together, each feed or project portal, the AI's own web search, added by you, or the old tracker.
For boards and feeds it also shows how many postings were sent to the AI, since the first one
noted, and how many of those became jobs. A job counts for the posting it was saved from, found
by the posting's link. Boards' sent postings are counted from their first run, though a
posting sent before this page came in is only counted once a later run finds it still on the
board, when the board links to the company's own site. Feeds' are counted only from the update
that added this page, as earlier ones didn't note where a posting came from.

## A scout run

A run starts when a schedule comes due or when you click **Run scout now** and pick a prompt and an
AI subscription. Runs happen one at a time, in the order they were queued. So that one slow site
can't hold up the others, a run stops after 90 minutes, the AI after 45, and each page, feed or
career board gets one minute.

```mermaid
sequenceDiagram
    autonumber
    actor You
    participant App as App
    participant Worker as Worker
    participant Sites as Job sites
    participant AI as Claude or ChatGPT
    You->>App: Run scout now, or a schedule comes due
    App->>Worker: the run is queued
    Worker->>Sites: posting check of every saved job
    Worker->>Sites: read feeds and watched career boards
    Worker->>Worker: build the prompt
    Worker->>AI: send the prompt
    AI->>Sites: search the web and read pages
    AI-->>Worker: jobs that fit, and recheck results
    Worker->>Sites: check each returned link once more
    Worker->>App: save jobs, record checks, finish the run
    App-->>You: the Jobs page refreshes
```

### What the AI is sent

The prompt is built from your own text plus sections the app adds:

| Part | Content |
|---|---|
| Your prompt | The text from the Prompts page |
| About the candidate | Your preferences, then a summary of your detailed profile: headline, summary, skills, highlights, and each job that isn't hidden with its technologies and bullet points. Never your contact details or wording variants |
| How to work | Today's date, the search window, and rules: return only roles that fit, confirm each on the employer's own page, never open LinkedIn or levels.fyi, use null for anything unverified, and keep remote rules, contract and pay notes to what the posting says, without what it leaves out or anything about you |
| `excluded_companies` | Companies you excluded |
| `known_jobs` | Your 150 newest jobs with their links, so the AI doesn't return them again. Jobs a check removed are left out, so a role advertised again can be found. A posting under another link, such as the remote twin of an office role, is judged on its own |
| `jobs_to_recheck` | Up to 10 jobs whose pages the free check couldn't read |
| `new_postings` | Up to 60 postings from feeds and career boards to judge |

The sections are marked as data from the web, and the AI is told to ignore any instructions inside
them. Their text is escaped, so nothing in a job title or posting can end its section early. The
Runs page shows the exact prompt for every run.

### What happens to the answer

Each job in the answer is handled on its own, so one bad entry doesn't lose the rest. A job is
skipped, with the reason listed on the run, if:

- its link isn't a web address,
- its company is excluded,
- the free check finds its posting is gone, or
- it's a job you marked as removed yourself.

Otherwise:

- **A job you already have** is updated. New facts such as pay replace old ones, but a known fact is
  never replaced with "unknown". If its posting had been removed, it reopens with the new link.
- **A new job** is saved with status New and a "Found" entry on its timeline.

A contract such as "Employee; contract terms not specified" is saved as "Employee".

For a job on Ashby or Greenhouse, code also reads the questions on its application form, since some
companies only say there that they don't hire contractors. What the form says about contractors,
B2B or direct employment shows word for word as **Application form** under the contract on the
job's page. Only a saved job's form is read, never a whole board's, and a form that can't be read
changes nothing. Ashby's `robots.txt` asks crawlers to stay off the address the form comes from.

Recheck answers update the posting status of those jobs. Each job counts once per run, however
often the answer repeats it.

The scout never changes your application status, notes or follow-up date. A run stops after 45
minutes.

## Posting checks

A posting check visits the link of every saved job to see whether the posting is still open. It
doesn't use AI, so it costs nothing from your plan. A check runs:

- at the start of every scout run,
- when you click **Check postings**, unless another run is queued or running, and
- automatically, if no check has happened for 24 hours.

It never opens LinkedIn or levels.fyi links. Jobs with such a link are counted as "not checked" and
keep their status, so use the posting buttons for them. A link that only redirects to one of those
sites counts as unclear.

### How one posting is judged

```mermaid
flowchart TD
    start["A job with a link"] --> isboard{"Link to a posting on a<br/>career board the app reads?"}
    isboard -- yes --> board["Read the company's board"]
    board -- "board can't be read" --> unclear(["unclear"])
    board --> listed{"Posting still listed?"}
    listed -- yes --> open(["open"])
    listed -- no --> gone(["gone"])
    isboard -- no --> fetch["Fetch the page"]
    fetch -- "404 or 410" --> gone
    fetch -- "other error, timeout,<br/>or a private address" --> unclear
    fetch -- "page loaded" --> notice{"Page says the job is<br/>closed, filled or expired?"}
    notice -- yes --> gone
    notice -- no --> odd{"Sent somewhere else,<br/>or almost no text?"}
    odd -- yes --> unclear
    odd -- no --> open
```

Some examples of the closed-notice rule:

| Page text | Counts as closed |
|---|---|
| "This position has been filled." | yes |
| "This job is no longer available" | yes |
| "We are no longer accepting applications" | yes |
| "We are not accepting applications from agencies" | no |
| "Open until the position is filled" | no |

A company page that shows a career board inside it, such as
`https://www.acme.com/careers?ashby_jid=<id>` for Ashby or `?gh_jid=<id>` for Greenhouse, only
shows the posting in a browser. The first check reads the page once for the board it loads, and
keeps the posting's link on that board if the board lists it. Later checks ask the board, as for
any board link. Until a board is found the result is unclear, never open, and a board that doesn't
list the posting is never taken as proof that it's gone.

An unclear result changes nothing. Pages that only work in a real browser end up here, and the next
scout run asks the AI to look at up to 10 of them, those that failed once coming first.

### Posting status

```mermaid
stateDiagram-v2
    direction LR
    state "live" as open
    state "not found once" as once
    state "removed" as removed
    state "unverified" as unverified
    state "removed by you" as yours
    [*] --> open
    open --> once: a check finds it gone
    once --> removed: gone again on the next check
    once --> open: found open
    removed --> open: found open again
    open --> unverified: the AI couldn't tell
    unverified --> open: found open
    open --> yours: Mark as removed, from any status
    yours --> open: Mark as open
    removed --> open: Mark as open
```

- **An open posting shows as live**, so that it isn't taken for your application status.
- **Two failed checks in a row** remove a posting, so one bad moment on a website doesn't lose a
  job. In between, the job shows the orange "not found once" label.
- **One open result reopens it.** Removed jobs are checked too, and a job found open again gets
  "Posting reopened" on its timeline. A scout run that finds the role under a new link reopens the
  existing job with that link instead of adding a second one. That needs the same title, or the
  same posting ID in the link (see [How duplicates are spotted](#how-duplicates-are-spotted)).
  A reworded title with a new ID is saved as a new job.
- **Your word is final.** Some postings can't be judged by code, such as a page that stays up after
  the company has shut down. **Mark as removed** on the job page takes an optional reason. Checks
  and scout runs then leave the job alone until you click **Mark as open**.
- **Jobs without a link** can't be checked.

Posting changes never touch your application status. A job you were rejected from stays rejected
if its posting reopens.

## Your status and the timeline

Every job has a timeline. Each entry has a date and says who made it: you, the scout, a posting
check or the import. An entry made by a run links to that run, and a run on the Runs page lists the
jobs it found, removed, reopened or updated.

| Entry | Made by |
|---|---|
| Found | the scout, the import, or you with Add job |
| New, Interested, Applied, Screening, Interviewing, Offer, Rejected, Ghosted, Withdrawn, Not proceeding | you, or the import |
| Note | you |
| Posting removed, Posting reopened | posting checks, the scout, the import, or you with the posting buttons |

The status shown for a job is the latest status entry by date. So you can add an "Applied" entry
dated last week, and deleting your newest status entry brings back the one before it. You can
delete entries you made yourself, except posting entries: use **Mark as open** or **Mark as
removed** instead.

Any status can follow any other. This is the usual path:

```mermaid
flowchart LR
    new["New"] --> interested["Interested"] --> applied["Applied"]
    applied --> screening["Screening"] --> interviewing["Interviewing"] --> offer["Offer"]
    new & interested & applied & screening & interviewing & offer -.-> ended["Rejected, Ghosted,<br/>Withdrawn or<br/>Not proceeding"]
```

## How duplicates are spotted

Two jobs are the same when they have the same company and either the same posting link or the same
title.

- **Company names** ignore case, accents, legal forms such as Ltd, Inc or GmbH, and anything in
  brackets. "Acme (Rockets) Ltd.", "Ácme GmbH" and "ACME Inc" are all the same company.
- **Titles** ignore case and punctuation. "Senior Engineer — Python/Go" and "Senior engineer,
  Python Go" are the same title, but "Sr. Backend Engineer" and "Senior Backend Engineer" are not.
- **Links** match when they point at the same posting. Tracking parameters are ignored, and career
  board links are compared by their posting ID. A link that could lead to several jobs, such as a
  careers home page, never matches anything.

Links are saved without tracking parameters such as `utm_source=newsletter`, `gclid` or
`gh_src`. `ref` and `source` are removed when they name a source, as in `ref=newsletter`, and kept
when they hold a number, because some sites use them for the job's reference.

A link only matches within the same company. That way a link copied onto the wrong company can't
merge two different jobs.

## Schedules

- Timing uses cron in your own timezone. The form offers presets such as "Every day at 08:17", or
  your own cron line. Changing your timezone moves all schedules to match.
- After the app has been off, a schedule that missed several runs gets one run, not all of them.
- A schedule, or a prompt run by hand, can't be queued twice. **Run now** is refused while it's
  already queued or running.
- **Model** can stay empty for the subscription's default model. For Claude, `sonnet` or `haiku`
  use less of your plan than `opus`.

## Plan limits

Scout runs count towards your normal Claude or ChatGPT limits. For ChatGPT, the app reads the limit
before and after each run without using any of it, and the Runs page shows the change under "Limit
used". Claude only reports its limits along with an answer, so a Claude run shows the figure after
it, with its 5-hour limit underneath. The Jobs page shows the latest figures under the run buttons.
When a plan has both a short limit and a weekly or monthly one, the longer one counts. A Claude run
also keeps the full name of the model that answered, which the job's profile fit history shows.

## Notifications

The app tells you about these, on the Notifications page. They are only shown in the app: nothing
is sent anywhere else.

| Notification | When |
|---|---|
| Run failed | A scout run or posting check fails, with its error. For example, an AI tool that isn't logged in, a time limit, or a restart that cut the run off |
| New jobs | A scout run finds new jobs. It lists the three best fits |
| Plan limit | After a run, 80% or more of the plan's weekly or monthly limit is used. Once until the limit resets |
| Job read | A job added from a link, or read again with **Read with AI**, has been read and scored |
| Follow-up | A job's follow-up date arrives, in your timezone. Once for each job and date, so changing the date brings a new one. Not for jobs you were rejected from, withdrew from or aren't proceeding with |

A follow-up date that passed while the app was off is still told, if it was in the last 7 days.
Read notifications are kept, with the time you read them. The header shows how many are unread, and
the count is refreshed every minute. Notifications can't tell you that the app itself is down:
monitoring for that is planned separately.

## Safety

- **The AI tools can only search the web and read pages.** They have no shell, files, plugins or
  connected apps. They run in an empty temporary folder and see only their own login.
- **Some sites are never opened.** LinkedIn's and levels.fyi's terms forbid automated access. The
  app doesn't open their pages, and the AI is told not to. Claude is also denied fetching them, while
  Codex has no setting for blocking a site. Either AI may still see them in its web search results.
- **Web pages can't reach your home network.** The worker uses public DNS, and posting checks
  refuse links to private, local or Tailscale addresses, including after a redirect, and also when
  a site's name points somewhere else by the time the check connects.
- **The app is only reachable from your own devices.** It listens on the Pi itself, and
  `tailscale serve` makes it available over HTTPS on your tailnet. Logins last 30 days. Job sites
  you open from the app aren't told its address.
- **Contact details stay out of prompts.** Your preferences and the summary of your profile go
  with every prompt, and the AI visits web pages while it works, so keep contact details out of
  your preferences. The detailed profile keeps them apart, and only a CV's PDF gets them.
- **Tailoring has no tools.** The AI that picks a CV's items can't search, fetch pages or run
  anything, so text planted in a posting has nowhere to send your profile.
- **CV PDFs load nothing from outside.** Images and links to files in your profile's text are
  never read while a PDF is made.

## Your detailed profile

The Profile page keeps your experience in the same shape as cv-gen, the CV generator: a summary
with skills and highlights, one entry per past job with its technologies, highlights and bullet
points, wording variants of the headline, summary and skills, and CV templates that pick which items
go on a CV and in what order. Every change is checked with cv-gen's own rules, so a template can't
use a bullet point that was deleted or a job that is hidden.

- **Import and export.** Import a zip of cv-gen's data folder (`main.json`, `jobs/` and `roles/`)
  on the Profile page, or with `python -m app.cli import-cv`. It replaces the profile here.
  Export gives the same layout back, for the `cv-generator` command.
- **Hidden jobs** never go on a CV and are never sent to an AI.
- **In scout runs,** a summary of the profile goes with your preferences, and the AI says which of
  your skills a role asks for, what it requires that you don't show, and whether its level is
  below, at or above yours. These show on the job's page. Postings that name more of your skills
  are sent to the AI first, within each source's turn.

## Reading a job from its link

**Add job** with only a link, or **Read with AI** on a job's page, starts a run that reads one
posting and scores it. You choose the AI each time, and the prompt whose criteria the fit is
judged by, or your profile alone. The app remembers your last choice.

1. Code reads the posting first, without AI: from its career board's API (for an Ashby or
   Greenhouse board shown inside the company's own page, the board is found as posting checks find
   it), else from the job data many job pages carry for search engines, else from the page's
   text. Company, title, location, pay, contract, posting date and the posting's text fill in
   whatever the job doesn't have yet. The questions on an Ashby or Greenhouse application form are
   read too, as in a scout run.
2. The AI then reads the posting's text and the form's questions, and returns its facts (remote
   rules, pay, contract, posted date and level, each with the posting's own words as a quote), its
   must-have and nice-to-have requirements, and a profile fit with reasons, as the scout does. It
   gets web search only when no posting text could be read.
3. A fact the AI quotes replaces a saved one, but only if the quote is really in the posting's text
   or its application form. A fact without a quote only fills in an empty field. Company and title
   never change: if the posting names them differently, the run says so. Your own fields are never
   touched. The timeline gets a "Details updated" entry listing each change and the old value.

Adding a link that is already saved reads that job again. If neither code nor the AI can tell the
company and title, the run fails and says to add the job with them.

### Posting text you paste

Some postings can't be read: LinkedIn is never opened, and some links only lead to a recruiter's
application form or a page that needs a browser. Paste the posting's text into **Posting text** on
Add job, which then needs the company and title, or into the **Posting text** card on the job's
page. A job needs no link at all then.

- **Read with AI** reads your text instead of the link, whatever its length, and without web
  search. The link's page is still read for facts the job doesn't have yet and for an Ashby or
  Greenhouse application form, but the run doesn't report a page it couldn't read. Its summary
  says "Read from the text you pasted".
- Quotes are checked against your text, as against a posting read from its page.
- Neither read runs nor the scout replace your text, as they do a posting's text read from a
  feed, board or page when they find a longer one. **Tailor CV** reads it too.
- **Remove** on the card deletes it, so the next reading fills the text in from the link again.

## Tailoring a CV

The **Tailor CV** button on a job's page starts from a CV template and asks an AI, Claude or
ChatGPT as you choose, to pick from your prepared items. It writes no text: it chooses which
highlights and bullet points suit the posting, in which order, and which existing wording variant
to use.

```mermaid
flowchart LR
    A["Tailor CV"] --> B["Posting text: saved with the job,<br/>read from its page, or pasted"]
    B --> C["AI picks items by ID,<br/>no tools"]
    C --> D["Code drops unknown or hidden items,<br/>cv-gen checks the rest"]
    D --> E["You change the picks if you like"]
    E --> F["Make PDF: cv-gen adds your<br/>contact details and renders it"]
```

1. The worker runs it like a scout run, one at a time, and it shows on the Runs page as Tailor CV.
   The posting's text comes from the job feed or career board it was found on, or is the text you
   pasted on the job's page. Otherwise its page is read, and if that fails the run says so and you
   can paste the posting.
2. The AI's note says why it picked what it did, and what the posting asks for that none of your
   items show. Items it named that don't exist are listed as warnings. A notification says when
   the picks are ready.
3. **Change the picks** ticks items in or out and moves them up or down, as on a template.
4. **Make PDF** renders it with the template's style, in cv-gen's compact layout: the Earlier
   Experience section becomes your short summary of earlier jobs, so the CV fits on two pages.
   That needs the summary in your profile and an Earlier Experience section in the template;
   without them the CV is full length and says why. The timeline gets a "CV made" entry, once
   per CV. Changing the picks again drops the old PDF.

## Importing the old tracker

The import reads the newest `.xlsx` file and any `.md` prompt in the folder you give it, and prints
a list of everything worth reviewing. Running it twice is safe: jobs that already exist are
skipped.

- Duplicate rows become one job. A row with a real status wins over one that says New.
- A link is kept only if all the rows for a job agree on it, because the old tracker sometimes
  copied links onto the wrong company.
- Found, applied and outcome dates become timeline entries. An outcome without a date uses the
  row's last-checked date.
- Rows marked "exclude" or "do not reintroduce" make their company excluded. Other companies whose
  links are on a supported career board are watched.
- The profile sheet becomes your preferences, if you haven't written any yet.
- The prompt is imported without its instructions for maintaining the spreadsheet, which the app
  now does itself.
