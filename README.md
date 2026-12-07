# Roko's Tasks

> **Play it live: <https://msu-denver.github.io/rokos-tasks/>**
>
> The Overlord's campaigns are written by a real LLM, and every API call
> costs real money, so the hosted game has a **daily spending cap**. Once
> it's reached, no new campaigns are generated until the cap resets at
> midnight UTC. You can still play the campaigns already in the pool. The
> server sleeps when no one is playing, so the first visit can take about
> a minute to wake it.

A comedic coding game: an AI Overlord gives timed feature requests, and you write the Python.

*MSU Denver · CS 3250 · Fall 2026 · Project 3*

| Team member | Scrum role |
| --- | --- |
| Richard Nash Hall | Product Owner |
| Riley Drenth | Scrum Master |
| Stephanie Rivera-Martinez | Developer |
| Cameron Greeson | Developer |
| Tyler Black | Developer |

**Jump to:** [Run](#run-it) · [Docker cheatsheet](#docker-cheatsheet) · [Test](#test-it) · [Rules](#rules) · [Docs](#docs) · [Course deliverables](#course-deliverables)

## Run It

### With Docker (recommended)

Everything runs in containers: the website (`web`), PostgreSQL (`db`), and
the grading sandbox (`runner`). No Azure key is needed.

**First time:**

```bash
git clone https://github.com/msu-denver/rokos-tasks.git
cd rokos-tasks
cp .env.example .env
docker compose up --build     # or: make up
```

**Every other time:** `docker compose up`

Open <http://localhost:8000> and register an account. When it starts, the
`web` container applies the database migrations and loads the seed campaigns
(Beginner, Easy, and Medium), so there are no demo accounts to look up. To
start again from an empty database, run `docker compose down -v` and then
`docker compose up --build`.

### Locally (Flask on your machine, PostgreSQL in Docker)

Python 3.13. Chrome is needed for the Selenium tests.

```bash
python3.13 -m venv .venv      # or: uv venv --python 3.13 .venv
source .venv/bin/activate
make setup                    # install pinned dependencies
make db                       # start PostgreSQL (port 5433)
make migrate                  # create/update tables
make seed                     # load the Beginner, Easy, and Medium campaigns
make dev                      # http://localhost:8001 (starts db + runner)
```

**On Windows (PowerShell):** `source`, `&&`, and `make` don't work there. Use
`py -3.13 -m venv .venv`, then `.\.venv\Scripts\Activate.ps1`, and run the
commands each `make` target runs (listed in the [Makefile](Makefile)), one per
line. Before `docker compose up`, run `git config core.autocrlf input` once;
otherwise Git checks out `docker/entrypoint.sh` with Windows line endings and
the `web` container exits with `entrypoint.sh: no such file or directory`.

## Docker Cheatsheet

| Task | Command |
| --- | --- |
| Start and show live logs (Ctrl+C stops everything) | `docker compose up --build` |
| Start in the background | `docker compose up -d --build` |
| Rebuild only the website after a code change | `docker compose up -d --build web` |
| See what's running and whether it's healthy | `docker compose ps` |
| Follow the logs (all services, or just one) | `docker compose logs -f` · `docker compose logs -f web` |
| Stop everything | `make down` (or `docker compose --profile dev down`) |
| Stop and delete the database (fresh start) | `docker compose --profile dev down -v` |
| Shell inside the website container | `docker compose exec web bash` |
| PostgreSQL console | `docker compose exec db psql -U rokos -d rokos_tasks` |

After a rebuild, reload the page with Ctrl+Shift+R so the browser doesn't keep
old JavaScript.

## Test It

| Command | What it does |
| --- | --- |
| `make check` | **Run before every PR.** Lint, header check, all tests (Selenium included), coverage ≥ 90%. Same as CI. |
| `make test` | All tests |
| `make coverage` | Tests + coverage report → `htmlcov/index.html` |
| `make lint` / `make fmt` | Check style / auto-fix style |
| `pytest -m e2e` | Selenium tests only |
| `pytest -m "not e2e"` | Everything except Selenium (faster) |

**If `make check` fails:**
- **Style:** run `make fmt` (Ruff format plus safe lint fixes), then check again.
- **A test:** rerun just that file, for example `pytest tests/unit/test_game_service.py -x`.
- **Coverage under 90%:** run `make coverage` and open `htmlcov/index.html` to see the missed lines.

CI runs the same checks as `make check`, split into parallel jobs, on every
push and pull request to `dev` and `main`. See [Testing](#testing) for what each kind of test covers.

## Rules

**Git**
- Never push to `main` or `dev`. Assign yourself the issue and create the branch from it, off `dev`: `<type>/<issue#>-short-name` (`feature/14-US6-runner-sandbox`, `fix/…`, `chore/…`, `docs/…`, `debt/…`).
- Every issue gets one type label (`story`, `task`, `tech-debt`, `bug`) and one priority (`P0`, `P1`, `P2`).
- PRs go into `dev`. Only `dev` goes into `main`. Merge commits only, no squash.
- Issue titles: `US6: Build runner container`. Commits: `feat(US6): add runner limits (#14)`.

**Every PR**
- `make check` passes, you've reviewed your own diff, and you used the PR template.
- `## Manual Testing` has **one sentence + one screenshot** (CI checks it).

**Reviews**
- Request changes **only when the code is broken**. For anything else, approve and open a `tech-debt` issue.
- Rate findings **HIGH / MED / LOW / NIT**, and raise everything in the first review.
- Every review has a `## Testing` section: one sentence on how you tested the code.
- The reviewer merges after approving, once checks pass and every conversation is resolved.

**Tickets:** every acceptance criterion is rated **[HIGH]** must, **[MED]** expected (explain any deviation), or **[LOW]** your call.

**Code**
- Header comment on every source file: `File`, `Description`, `Author(s)`.
- PEP 8 via Ruff, 79 columns. Type hints and docstrings on public functions.
- Layers: routes → services → repositories. Services never import Flask.
- Tests ship with every change: ≥ 90% coverage, plus Selenium tests for user-facing stories.

**LLM and secrets**
- Keep `LLM_MODE=fake`. Only the LLM owner makes live Azure calls ($100 total). AI agents never do.
- Never commit `.env` or keys.

## Docs

| Doc | What it's for |
| --- | --- |
| [docs/game-design.md](docs/game-design.md) | **What** the game is: story, gameplay, difficulty, scoring, campaign pipeline, architecture, LLM budget |
| [docs/roadmap.md](docs/roadmap.md) | **How** we build it: course checklist, stack, repo layout, environment, standards, Git and Scrum process, backlog and sprint reasoning, risks |
| [docs/design.md](docs/design.md) | Visual rules: colors, fonts, depth, the Overlord feed and escalation, components, and what never to do |
| [docs/github-setup.md](docs/github-setup.md) | Repo settings and required CI checks |
| [AGENTS.md](AGENTS.md) | Rules every AI agent follows (Claude, Gemini, Codex, and Copilot all read it) |
| [.agents/](.agents/) | Detailed team procedures: [workflow](.agents/workflow.md), [review rubric](.agents/code-review.md), [PR format](.agents/pull-requests.md), [tickets](.agents/tickets.md), [testing](.agents/testing.md), [LLM policy](.agents/llm-policy.md), [coding standards](.agents/coding-standards.md). Written for agents, but they apply to everyone. |
| [uml/](uml/) | PlantUML diagram sources and PNGs |

---

# Course Deliverables

These are the sections the CS 3250 README template requires. Reasoning and detail live in [docs/roadmap.md](docs/roadmap.md).

## Overview

### Mission Statement

Roko's Tasks flips AI-assisted coding on its head: a smug AI Overlord does the prompting, and you, the human, write the code. Our mission is to make practicing Python problem-solving under pressure fun, fair, and genuinely funny, for beginner and intermediate programmers who want to sharpen their skills against the clock.

### Product Vision

The Overlord gives you incremental feature requests under a timer, and you build a small Python program (ASCII Pong, a Minesweeper board, a vending machine) stage by stage. To grade a stage, the Overlord plays your program: it presses keys, watches what your program draws, and checks that the rules of the stage hold. Pass and the next request arrives. Fail and you lose a life. Clear every stage to beat the Overlord and post your score.

**Target audience:** beginner and intermediate programmers who want timed Python practice that feels like a game.

### Use Case Diagram

![Use case diagram](uml/use_case.png)

Source: [uml/use_case.wsd](uml/use_case.wsd). Grey use cases are optional stories.

## User Stories

**Required:** US1–US11. **Optional:** US12–US15. (US16 was removed; US17 was merged into US5.)

### US1: Register

As a visitor, I want to create an account with a username and password so that I can save my progress and appear on the leaderboard.

**Acceptance Criteria**

1. **Given that** I am on the registration page, **when** I submit a unique username, a password of at least 8 characters, and a matching confirmation, **then** my account is created with a hashed password, I am logged in, and I am taken to the home screen.
2. **Given that** the username is already taken or my input is invalid, **when** I submit the form, **then** I see a clear error message and no account is created.

### US2: Log In and Log Out

As a registered player, I want to log in and log out so that I can play and score under my own account.

**Acceptance Criteria**

1. **Given that** I have an account, **when** I enter the correct username and password, **then** I am logged in and see the home screen.
2. **Given that** I enter a wrong username or password, **when** I submit the form, **then** I see "Invalid username or password" and remain logged out.
3. **Given that** I am logged in, **when** I click Log Out, **then** my session ends and any game page redirects me to the login page.

### US3: Choose a Difficulty and Start a Run

As a player, I want to pick a difficulty tier and start a campaign so that I can get a challenge that matches my skill.

**Acceptance Criteria**

1. **Given that** I am logged in, **when** I open the start screen, **then** I see all six tiers with their stage count, time per stage, starting lives, and score multiplier.
2. **Given that** I have chosen a tier, **when** I click Start, **then** I am assigned a validated campaign I haven't played (or the one I played least recently), my lives are set from the tier, and Stage 1 opens.

### US4: View the Stage and Write Code

As a player, I want to read the Overlord's text prompt and write code in an editor so that I can know exactly what to build.

**Acceptance Criteria**

1. **Given that** a stage is active, **when** the game page loads, **then** I see the Overlord's prompt as the first message in its feed (stating the feature, the controls, and the rules the Overlord will check), my lives, and a Python editor that is empty (Stage 1) or holds my own last passing code (later stages).
2. **Given that** I have typed code in the editor, **when** I refresh the page, **then** my in-progress code is restored.
3. **[MED] Given that** I have a run in progress, **when** I try to start another, **then** I am asked to confirm that starting over will abandon the current run with a score of zero. Cancel keeps the current run. Confirm abandons it and starts the selected run.

### US5: Play My Program

As a player, I want to run my program in the browser as often as I like, and type to it or play it with my keyboard, so that I can see it working before the Overlord judges it.

**Acceptance Criteria**

1. **Given that** there is code in the editor, **when** I click Run, **then** my program runs in the browser like `python main.py`, everything it prints appears in the console panel, and I lose no lives.
2. **Given that** the stage reads typed lines, **when** my program calls `input()`, **then** the console waits for me to type a line and press Enter, and my program continues with that line.
3. **Given that** the stage is a real-time game, **when** my program calls `input()`, **then** it gets the keys I pressed since its last call (or an empty line) at the turn rate, and the console shows its latest screen. A Pong program is playable this way.
4. **Given that** my program exits, **when** it finishes, **then** the run ends normally, and I can run it again right away. Stop ends a run at any time.
5. **Given that** my program crashes, **when** the error happens, **then** it stops and I see the traceback, with frames from our own code hidden.
6. **Given that** my program goes more than 1 second without asking for input or finishing, **when** that happens, **then** it is stopped, I see a friendly timeout message, and the next run works.
7. **(proposed) Given that** I click Run, **when** it runs, **then** no request is sent to our server.
8. **[MED] Given** the same program and the same input, **when** I Run it and when the Overlord plays it on Submit, **then** it gets input the same way (same input style, and the same 64-character cap on a `keys` line), so a program that works in Run behaves the same on Submit.
9. **[MED] (proposed) Given that** Python is still loading, **when** the page opens, **then** the Run button is disabled and shows "Loading Python…" until it's ready.
10. **[LOW] (proposed)** The turn rate for `keys` stages (currently 10 per second) and how the latest screen is drawn are the implementer's call.

### US6: The Overlord Plays My Program

As a player, I want the Overlord to play my program and check it against the stage's rules so that I can find out whether I cleared the stage, however I chose to build it.

**Acceptance Criteria**

1. **Given that** there is code in the editor, **when** I click Submit, **then** my program runs in the server sandbox, the stage's check script plays it (reading the screens it prints and typing input when the stage uses input, never reading my code), and I receive a pass or fail verdict within about 10 seconds.
2. **Given that** my program breaks a rule of the stage, crashes, or times out, **when** grading finishes, **then** the verdict is fail and names what went wrong (the broken rule, the error, or the timeout).
3. **Given that** two programs follow the stage's rules but differ in details the rules don't fix (speed, starting position, a random serve), **when** each is submitted, **then** both pass.

### US7: Lives, Checkpoints, and Stage Progression

As a player, I want passing to unlock the next stage and failing to cost a life without destroying my run so that I can recover from a mistake.

**Acceptance Criteria**

1. **Given that** I pass a stage, **when** the verdict appears, **then** my code is saved as a checkpoint, I earn stage points, and the next stage opens with my code preloaded.
2. **Given that** I fail a submission, **when** the verdict appears, **then** I lose one life.
3. **Given that** I clear the final stage or reach 0 lives, **when** the verdict appears, **then** I see a victory or game-over screen with my score breakdown.
4. **[LOW] Given that** I fail a submission, **when** the verdict appears, **then** the stage timer resets and my code stays in the editor so I can fix it.

### US8: Stage Timer

As a player, I want a visible countdown for each stage so that I can feel real, fair time pressure.

**Acceptance Criteria**

1. **Given that** a stage has started, **when** the page loads, **then** I see a countdown based on the tier's time limit, and refreshing the page does not reset it.
2. **Given that** the countdown reaches 00:00, **when** time expires, **then** my current code is submitted automatically and graded as in US6.

### US9: Scores and Leaderboard

As a player, I want my completed campaigns scored and ranked so that I can compete with other players.

**Acceptance Criteria**

1. **Given that** I win a campaign, **when** the victory screen appears, **then** my score is calculated from the scoring rules (stage points plus survival bonus) and saved.
2. **Given that** I open the leaderboard, **when** it loads, **then** I see the top 20 scores overall and for each difficulty, showing username, score, difficulty, and date. Failed campaigns score 0 and are not listed.

### US10: Overlord Reactions and Failure Feedback

As a player, I want the AI Overlord to react to what happens and show me why I failed so that I can enjoy the humor and fix my mistakes.

**Acceptance Criteria**

1. **Given that** a game event occurs (stage start, under 60 seconds left, fail, pass, victory, defeat), **when** it happens, **then** the Overlord adds a matching line from the dialogue file to its scrolling feed and does not repeat the line it just used.
2. **Given that** I fail a stage on Beginner, Easy, or Medium, **when** the verdict appears, **then** I see the rule I broke, the turn it broke on, the input the Overlord had given my program, and the last screen my program printed. On Hard and above I see only the rule, plus the traceback if my code crashed.
3. **Given that** the stage timer runs down, **when** it crosses the pressure and critical thresholds, **then** the Overlord's messages and the screen escalate in tone and color, starting sooner on harder tiers ([design.md §6](docs/design.md#6-overlord-feed-and-escalation)).

### US11: AI-Generated Campaigns

As a player, I want new campaigns written by the AI Overlord so that I can keep getting fresh challenges beyond the hand-written ones.

**Acceptance Criteria**

1. **Given that** a difficulty's pool of unplayed validated campaigns runs low and budget remains, **when** the background generation job runs, **then** campaigns that passed the validation pipeline are added to the pool before any player needs them, and rejected campaigns are logged with a reason.
2. **Given that** a campaign was generated, **when** it is validated, **then** it is rejected unless, for every stage, the LLM's reference program **passes** the checks on repeated runs, an independently written solver program **passes** them, and both a deliberately broken program and the previous stage's reference **fail** them.
3. **Given that** generated campaigns exist for a tier, **when** a player starts a run on that tier, **then** a generated campaign can be assigned like a hand-written one.
4. **Given that** any live LLM call is made, **when** it completes, **then** its token usage and estimated cost are recorded, and further calls are refused once the budget cap is reached.

### US12: Animated Overlord Avatar (Optional)

As a player, I want the Overlord to visibly change mood so that I can enjoy a game that feels alive.

**Acceptance Criteria**

1. **Given that** a game event occurs, **when** it happens, **then** the avatar switches to the matching state (unimpressed, tapping fingers, smug, reluctantly impressed, short-circuited) with a short animation.
2. **Given that** my system prefers reduced motion, **when** the avatar changes state, **then** the animation is minimized.

### US13: Bonus Life (Optional)

As a player, I want to earn a life back by playing well so that I can be rewarded for skillful play.

**Acceptance Criteria**

1. **Given that** I am below my starting lives and haven't earned a bonus life this campaign, **when** I clear a stage on my first submission with at least half the timer left, **then** I gain one life and the Overlord grudgingly acknowledges my "acceptable biological efficiency."

### US14: Profile Statistics (Optional)

As a player, I want to see my campaigns played, wins, and best score per tier so that I can track my improvement.

**Acceptance Criteria**

1. **Given that** I am logged in, **when** I open my profile, **then** I see campaigns played, campaigns won, and my best score for each difficulty.

### US15: How-to-Play Tutorial (Optional)

As a first-time player, I want a short unscored tutorial so that I can learn how input, output, and the buttons work before the timer matters.

**Acceptance Criteria**

1. **Given that** I am logging in for the first time, **when** I open the start screen, **then** I am offered a skippable one-stage tutorial with no timer and no lives at risk.

### US16: Contest a Verdict (Removed)

Removed by team decision (#25). Failure feedback (US10) and campaign validation (US11) handle wrong checks.

### US17: Playable Finale (Merged into US5)

US5 lets the player run and play their program at any stage, including a finished game like Pong, so this story no longer exists on its own.

## Product Backlog

User value: 3 = high, 2 = medium, 1 = low. Story points: Fibonacci. Priority score = user value ÷ story points.

| ID | Rank | User value | Story Points | Priority Score | Depends on | Type |
| --- | :---: | :---: | :---: | :---: | --- | --- |
| US1 | 1 | 3 | 2 | 1.50 | — | Required |
| US2 | 2 | 3 | 2 | 1.50 | US1 | Required |
| US3 | 3 | 3 | 3 | 1.00 | US2 | Required |
| US4 | 4 | 3 | 3 | 1.00 | US3 | Required |
| US5 | 5 | 3 | 8 | 0.38 | US4 | Required |
| US6 | 6 † | 3 | 13 | 0.23 | US4 | Required |
| US7 | 7 † | 3 | 5 | 0.60 | US6 | Required |
| US8 | 8 | 2 | 3 | 0.67 | US6, US7 | Required |
| US9 | 9 | 2 | 3 | 0.67 | US7 | Required |
| US10 | 10 | 2 | 3 | 0.67 | US6, US7, US8 | Required |
| US11 | 11 | 3 | 13 | 0.23 | US3, US6 | Required |
| US12 | 12 | 2 | 3 | 0.67 | US10 | Optional |
| US15 | 13 | 2 | 3 | 0.67 | US5, US6 | Optional |
| US13 | 14 | 1 | 2 | 0.50 | US7, US8 | Optional |
| US14 | 15 | 1 | 2 | 0.50 | US9 | Optional |

**Totals:** 58 required points, 10 optional points, 68 points in the backlog.

Required stories rank above optional ones, and within each group stories are ranked by priority score. † Ranked earlier because later stories depend on it. How the backlog changed since Sprint 0: [scrum/SPRINT_PLANNING.md](scrum/SPRINT_PLANNING.md).

### Dependency Diagram

An arrow points from a story to the stories that depend on it: US1 → US2 means US2 needs US1 finished first. Solid boxes are required stories; dashed boxes are optional. Arrows already implied through another story are left out (US11 also depends on US3, which US6 already requires).

```mermaid
flowchart TD
    US1["US1: Register"] --> US2["US2: Log In and Log Out"]
    US2 --> US3["US3: Start a Run"]
    US3 --> US4["US4: View Stage and Write Code"]
    US4 --> US5["US5: Play My Program"]
    US4 --> US6["US6: The Overlord Plays My Program"]

    US5 --> US15["US15: How-to-Play Tutorial"]
    US6 --> US15
    US6 --> US11["US11: AI-Generated Campaigns"]
    US7 --> US8["US8: Stage Timer"]
    US6 --> US7["US7: Lives, Checkpoints, Progression"]
    US8 --> US10["US10: Overlord Reactions and Feedback"]

    US8 --> US13["US13: Bonus Life"]
    US7 --> US9["US9: Scores and Leaderboard"]
    US9 --> US14["US14: Profile Statistics"]
    US10 --> US12["US12: Animated Overlord"]

    classDef optional stroke-dasharray: 5 5
    class US12,US13,US14,US15 optional
```

## Sprint Planning

**Due 12/6.** Sprint 0 (planning and environment, no feature code): 11/17–11/18. Each sprint ends with a tagged release on `main` (`v1`, `v2`, `v3`). Sprint 1 is short (5 days) to fit the due date. Sprint 3 has a feature freeze on 12/3, leaving 12/4–12/5 for balancing, testing, and docs.

```
Team capacity (story points per sprint): 18

Justification: five team members with full course loads (other class
projects, exams, and Thanksgiving in Sprint 2), and a short five-day Sprint 1.
```

| Sprint | User stories (in order) | Story points planned | Points remaining after sprint | Dependencies checked (Y/N) |
| --- | --- | :---: | :---: | :---: |
| Sprint 1 (11/18–11/22) | US1, US2, US3, US4, US5 | 18 | 50 | Y |
| Sprint 2 (11/23–11/29) | US6, US7 | 18 | 32 | Y |
| Sprint 3 (11/30–12/6) | US8, US9, US10, US11 | 22 | 10 | Y |
| **Total** | **11 stories (all required)** | **58** | **10** | **Y** |

Sprint 3 is planned 4 points over capacity. The 58 required points can't fit in three sprints of 18, and every required story had to be planned, so the overflow went into the last sprint. Points remaining count the whole 68-point backlog, optional stories included. The original Sprint 0 plan, the Sprint 2 re-plan, and what each sprint actually finished: [scrum/SPRINT_PLANNING.md](scrum/SPRINT_PLANNING.md).

Sprint goals, dependency checks, and stretch order: [roadmap §13](docs/roadmap.md#13-sprint-plan).

## Sequence Diagram

**US6: The Overlord Plays My Program**, through all three layers and the runner container.

![US6 sequence diagram](uml/sequence-US6.png)

Source: [uml/sequence-US6.wsd](uml/sequence-US6.wsd)

## Model

![Class diagram](uml/class.png)

Source: [uml/class.wsd](uml/class.wsd). Class responsibilities: [roadmap §14.3](docs/roadmap.md#143-model-classes).

## Development Process

- **Branches and PRs:** see [Rules](#rules). Each sprint ends with a tagged release on `main`.

### Scrum Documents

| Document | What it shows | Where |
| --- | --- | --- |
| Product backlog and release plan | Scored stories, capacity, and the sprint plan | [Product Backlog](#product-backlog), [Sprint Planning](#sprint-planning) |
| Sprint planning | Product goal, original stories and backlog, the Sprint 2 re-plan, each sprint's planning meeting, planned vs. actual | [scrum/SPRINT_PLANNING.md](scrum/SPRINT_PLANNING.md) |
| Daily standups | Asynchronous Discord standup logs, by sprint | [scrum/DAILY_STANDUPS.md](scrum/DAILY_STANDUPS.md) |
| Creative section | UI, story, and Overlord design decisions, by sprint | [scrum/CREATIVE_SECTION.md](scrum/CREATIVE_SECTION.md) |
| Reviews and retrospectives | Work finished in each sprint, and what the team changed after it | [scrum/REVIEWS_AND_RETROSPECTIVES.md](scrum/REVIEWS_AND_RETROSPECTIVES.md) |
| Story issues | Each story's acceptance criteria and tasks, as posted to GitHub | [GitHub issues labeled `story`](https://github.com/msu-denver/rokos-tasks/issues?q=label%3Astory) |
| Board | To Do → In Progress → In Review → Done (GitHub Projects) | Screenshots at the end of each sprint: [Sprint 1](scrum/project_board/sprint1_kanban_2026-11-21.png), [Sprint 2](scrum/project_board/sprint2_kanban_2026-11-28.png), [Sprint 3](scrum/project_board/sprint3_kanban_2026-12-05.png) |
| Burndown chart | Remaining story points by date | [Burndown Chart](#burndown-chart) |
| UML | Use case, class, and US6 sequence diagrams | [uml/](uml/) |
| Manual testing | One sentence and one screenshot in every PR, and a Testing line in every review | Each PR's `## Manual Testing` section |

### Burndown Chart

![Burndown chart](scrum/burndown.png)

## Testing

Every change passes the same gates:

- **`make check` before every PR:** Ruff lint and format, pycodestyle, the file-header check, seed-campaign validation, and the full test suite under coverage (fails below 90%). Tests always run with `LLM_MODE=fake`.
- **GitHub Actions CI:** Every push and non-draft pull request to `dev` or `main` runs the same checks as `make check` on Linux using parallel jobs. Coverage results are combined to enforce the 90% minimum threshold. CI also builds the Docker images and generates the HTML coverage report.
- **Unit tests** (`tests/unit/`): services and helpers in isolation, with fakes in place of the database and the runner.
- **Integration tests on PostgreSQL** (`tests/integration/`): routes and repositories against a real PostgreSQL test database (`rokos_test`), including the row locks that keep concurrent submits and run starts safe.
- **Sandbox tests** (`tests/runner/`): hostile programs (fork bombs, memory bombs, network access, reading secrets) against the real runner container.
- **Selenium end-to-end tests** (`tests/e2e/`): headless Chrome plays the game like a player would (table below).
- **Manual testing in every PR:** the author's one-sentence `## Manual Testing` and screenshot. The reviewer pulls the branch, tries it, and adds a one-line `## Testing` section to the review.


### Selenium Coverage

| Story | Test file | What it checks |
| --- | --- | --- |
| US1, US2 | `test_register.py`, `test_login_logout.py` | Registration, duplicate-name errors, logging in and out, and protected pages |
| US3, US4 | `test_start_run.py` | Difficulty selection, confirmation before replacing a run, empty editor, saved drafts, and editor functionality |
| US5 | `test_run.py` | Browser-based Python execution, typed input, keyboard controls, Pong board rendering, timeouts, tracebacks, Stop, and Run/Submit consistency |
| US6 | `test_submit.py` | Successful submissions, failed submissions, rule violations, and Submit controls |
| US7 | `test_progression.py` | Stage progression, checkpoints, life deductions, victory, and game over |
| US8 | `test_timer.py` | Countdown persistence, stage bar depletion, expired stages, life deductions, and automatic submission |
| US9 | `test_leaderboard.py` | Public leaderboard access, empty state, navigation, ranking, player highlighting, and responsive layout |
| US10 | `test_dialogue.py` | Overlord reactions to failures, stage progression, program crashes, and defeat |
| US11 | `test_start_run.py` | Starting and opening a generated campaign through the application |
| — | `test_console.py`, `test_home_page.py` | Resizable console and home page functionality |

Tests that run programs on the host need Linux or macOS, so they are skipped on Windows; CI runs them.


### Manual Testing Results

Manual testing supplemented automated testing throughout development. Developers and peer reviewers verified application functionality and documented their results in GitHub pull requests.

See the [Manual Testing Report](scrum/manual-testing.md) for detailed testing procedures, dates, testers, expected and actual outcomes, pass/fail results, comments, and supporting screenshots.

### White-Box Test: Grading Verdict Logic


- **Purpose:** Verify the internal verdict and normalization logic used by `GradingService` to translate runner responses into feedback displayed to the player.
- **Tests:** Successful verdicts, rule violations, failure reason mappings, fallback messages, traceback normalization, and safe defaults for missing response fields. Test cases were designed using knowledge of the internal implementation and its conditional branches.
- **Location:** [`tests/unit/test_grading_service.py`](tests/unit/test_grading_service.py) — `test_verdict_and_normalization_logic` (`@pytest.mark.whitebox`).
- **Outcome:** PASS (run 2026-12-05). All assertions passed in 0.02 seconds. The grading verdict and normalization logic produced the expected results for every scenario exercised by the test. No defects were identified within the tested scope.


### Black-Box Test: Score Calculation

- **Purpose:** Verify that `ScoreCalculator` produces correct scores according to the documented [scoring rules](docs/game-design.md#33-deterministic-leaderboard-scoring), without relying on knowledge of its internal implementation.
- **Tests:** Stage points across all six difficulty levels, remaining time calculations, survival bonuses, successful campaign totals, failed campaigns scoring zero, and negative-input handling. Test cases use equivalence partitioning and boundary value analysis.
- **Location:** [`tests/unit/test_score_calculator.py`](tests/unit/test_score_calculator.py) (`@pytest.mark.blackbox`).
- **Outcome:** PASS (run 2026-12-05). All 25 test cases passed in 0.02 seconds, with no failures or skipped tests. All scoring scenarios and input validation checks exercised by the tests produced the expected results. No defects were identified within the tested scope.

### Coverage

Code coverage is measured using Python's `coverage` tool. Although the project requirements do not specify a minimum coverage percentage, our team established a minimum threshold of 90%, consistent with our previous software development project.

Following the integration of all required user stories, the automated verification suite passed through GitHub Actions CI using `LLM_MODE=fake`. Test coverage was combined across five parallel testing jobs.

| Metric | Result |
| --- | --- |
| Verification date | December 6, 2026 (MST) |
| Environment | GitHub Actions — Linux |
| Python version | 3.13 |
| Verified commit | `2346a61` |
| Tests passed | 1,319 |
| Tests failed | 0 |
| Tests skipped | 0 |
| Statements measured | 4,009 |
| Missed statements | 25 |
| Branches measured | 780 |
| Partial branches | 12 |
| Files with complete coverage | 73 |
| Minimum required coverage | 90% |
| Overall code coverage | **99%** |

All automated testing, linting, formatting, source header, dialogue validation, campaign validation, and Docker build checks passed.

The final integrated testing results exceeded the team's minimum coverage requirement by nine percentage points.

**Verification:** [GitHub Actions CI Results](https://github.com/msu-denver/rokos-tasks/actions/runs/47743987276)

**Coverage report:** [htmlcov/index.html](htmlcov/index.html)

## Deployment

Needs Docker with Docker Compose. No Azure key is needed.

```bash
git clone https://github.com/msu-denver/rokos-tasks.git
cd rokos-tasks
cp .env.example .env
make up                       # or: docker compose up --build
```

Open <http://localhost:8000>. Containers: `web` (Flask + Gunicorn, port 8000), `db` (PostgreSQL 17), and `runner` (the sandbox that grades submissions; it has no internet access).

```bash
make down                               # or: docker compose --profile dev down
docker compose --profile dev down -v    # also delete the database volume
```

More commands (logs, rebuilding, a database console): [Docker Cheatsheet](#docker-cheatsheet).

The hosted game (linked at the top) runs on one Azure VM that sleeps when
no one is playing. How it's set up, what it costs, and the deploy commands:
[deploy/azure/README.md](deploy/azure/README.md).
