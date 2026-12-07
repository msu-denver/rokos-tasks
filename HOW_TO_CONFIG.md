# How to Configure and Run the AI Overlord (US11)

Everything about AI-generated campaigns in one place: how they get into the
game, the Azure setup, the commands, every tuning knob, the budget, and fixes
for common problems.

**Agents:** read [.agents/llm-policy.md](.agents/llm-policy.md) first. Every
"live" step below is for a human only.

---

## 1. How it works

- **Players never wait on the LLM.** Campaigns are generated ahead of time and
  stored in the database. Starting a run just picks one.
- **The LLM writes; our code decides.** For each campaign, the pipeline:
  1. Plans the title and every stage's prompt.
  2. For each stage, writes the check script, a reference program, and a
     deliberately broken program.
  3. Has an independent "solver" write its own program from the player's prompt
     alone.
  4. Runs everything through our validator **in the runner sandbox**.

  A failing stage gets one retry with the reasons. After that the whole
  campaign is thrown away and the reason is logged.
- **Topics are picked by our code, at random,** from the tier's list in
  `config/generation.toml`. The LLM only ever sees the one topic it was given,
  never the titles already in the pool, so repeats happen only by chance.
- **Campaigns are shared, in a random order.** A campaign generated while one
  player was playing goes to every player. Each player gets a **random**
  campaign they haven't started yet: generated ones first, then hand-written
  seeds (seeds only fill gaps). Once they've played everything, they get a
  random one of the campaigns they started longest ago. So one player might
  get A, B, C and another C, D, A: each player's order is drawn at random,
  not taken from the pool.
- **Every tier keeps 3 campaigns in stock** (`[pool] fresh_per_tier` in
  `config/generation.toml`). Because campaigns are shared, "in stock" means
  generated campaigns that **even the busiest player** hasn't started yet, so
  every player always has at least 3 new ones. Two things keep it there:
  - **Committed stock.** `content/campaigns/generated/<tier>/` holds at least
    3 generated campaigns per tier. `make seed` (and `make up`) loads them,
    so a fresh database in `fake` mode is stocked from the start.
    `make validate-campaigns` (and CI) prints a warning while any tier has
    fewer, but doesn't fail, because not everyone has the AI usage to fill
    it. A short tier still plays the campaigns it has. Fill it for free with
    `make stock-local` (section 7).
  - **The refill job** (pre-production, section 8). It starts with the stack
    and, in `live` mode, checks every minute and generates with Azure until
    each tier is back to 3. In any other mode it logs one line and exits.
- **The default mode is `fake`**: no generation at all. That's what `make up`,
  the tests, and the grader use, so the game always works without a key, using
  the seeds plus any generated campaigns committed to
  `content/campaigns/generated/`.

### The LLM modes (`LLM_MODE`)

| Mode | What happens | Costs |
| :--- | :--- | :--- |
| `fake` (default) | No generation. The game plays committed campaigns. | Nothing |
| `replay` | Plays back recorded replies (`LLM_REPLAY_FILE`). Used by tests. | Nothing |
| `command` | Pipes each prompt to a local command (Codex by default). `make generate-local`. | Your ChatGPT plan, no Azure |
| `live` | Calls Azure. Needs `LLM_MODE` set to `live`, `CONFIRM_LIVE` set to `yes`, `AZURE_OPENAI_ENDPOINT`, and `AZURE_OPENAI_API_KEY`, all in the shell. | Azure credit, capped |

---

## 2. Quick start: get generated campaigns into your game

**The one command.** You need Docker running and `az login` done (once). It
generates one campaign and starts the game with it, so your next run on that
tier plays it. This spends Azure credit.

```bash
make generate-campaigns-and-play TIER=easy
```

It starts the database and runner, updates the database, reads the endpoint
and key from Azure for that command only, generates one campaign, and starts
the game at http://localhost:8000. If the campaign is rejected, it stops and
prints why instead of starting the game. Run it again to get another.

The step-by-step way, when you want more control:

1. Start the database and the runner, and bring the database up to date (once):

   ```bash
   make db runner PYTHON=.venv/bin/python
   ```

   ```bash
   make migrate PYTHON=.venv/bin/python
   ```

2. In **one terminal only**, export the Azure settings (section 3). The key
   lives in that shell and nowhere else.
3. Prove the setup works. This makes one tiny call that costs a fraction of a
   cent:

   ```bash
   make llm-smoke PYTHON=.venv/bin/python
   ```

4. Pick **one** of these:
   - **Keep every tier stocked automatically.** Leave this running in that
     terminal. Every minute it tops every tier up to 3 campaigns in stock
     (section 1), and it pauses at the spending caps.

     ```bash
     make refill
     ```

   - **Generate on demand and keep the good ones.** Accepted campaigns are
     written to `content/campaigns/generated/<tier>/`:

     ```bash
     make generate-campaigns TIER=hard COUNT=1 PYTHON=.venv/bin/python
     ```

     Then load them into your database:

     ```bash
     make seed PYTHON=.venv/bin/python
     ```

5. Start the game (`make up`) and start a run. You get a generated campaign
   whenever that tier has one you haven't played.

**`make refill` or files?** The refill job stores campaigns only in your
database, which is good for play-testing. Files in
`content/campaigns/generated/` get committed, so everyone (and the grader) gets
them. Every tier needs at least 3 committed (section 1).

**No Azure access?** Use your own AI subscription instead (Codex, Claude Code,
or Gemini). It's free and needs no key: see section 7.

```bash
make stock-local BACKEND=claude
```

---

## 3. Azure setup

### What already exists

| Thing | Value |
| :--- | :--- |
| Subscription | Azure for Students ($100 credit; Azure **disables the whole subscription** at $100) |
| Resource group | `rokos-tasks-rg` |
| Resource (Azure OpenAI) | `rokos-tasks-openai-533e46`, region **North Central US** |
| Endpoint | `https://rokos-tasks-openai-533e46.openai.azure.com/` |
| Deployment `rokos-terra` | gpt-5.6-terra (2026-07-09), Global Standard, 100K tokens/minute. Used for plan, build, and solver. It's also offered in Codex on a ChatGPT plan, so `make generate-local` dry runs use the exact same model |
| Deployment `rokos-strong` | gpt-5.4 (2026-03-05), Global Standard, 100K tokens/minute. Not used now; kept as an alternative |
| Deployment `rokos-cheap` | gpt-5.4-nano (2026-03-17), Global Standard, 50K tokens/minute. Used for `make llm-smoke` |

**Region policy:** the student subscription only allows these regions:
`northcentralus`, `canadacentral`, `swedencentral`, `norwayeast`, and
`belgiumcentral`. Creating anything in East US fails with
`RequestDisallowedByAzure`.

### Exporting the settings (each time you open a terminal for live work)

```bash
export AZURE_OPENAI_ENDPOINT=https://rokos-tasks-openai-533e46.openai.azure.com/
```

```bash
export AZURE_OPENAI_API_KEY="$(az cognitiveservices account keys list -g rokos-tasks-rg -n rokos-tasks-openai-533e46 --query key1 -o tsv)"
```

```bash
export CONFIRM_LIVE=yes
```

The live `make` targets set `LLM_MODE` to `live` themselves.

`AZURE_OPENAI_AUTH` is empty by default, so live mode signs in with
`AZURE_OPENAI_API_KEY`. On the hosted server (`deploy/azure/README.md`),
`AZURE_OPENAI_AUTH=managed-identity` signs in with the Azure VM's managed
identity instead so no key exists; any other value is an error.

**Rules:**
- **Never put the key in `.env` or any other file.** Agents run in this repo,
  and the policy depends on them never seeing it.
- **Remove any old Azure variables from your `.env`.** Docker Compose reads
  `.env` on its own, so an `AZURE_OPENAI_API_KEY`, `AZURE_OPENAI_ENDPOINT`,
  `LLM_MODE`, or `CONFIRM_LIVE` left there reaches the `refill` service
  without you exporting anything.
- **Close that terminal when you're done.**
- **If the key leaks:** switch to key 2, then regenerate key 1:

  ```bash
  az cognitiveservices account keys regenerate -g rokos-tasks-rg -n rokos-tasks-openai-533e46 --key-name key1
  ```

### Adding or changing a deployment

1. Create it, using the Azure CLI or the Foundry portal.
2. Put its name in `config/llm.toml` under `[roles.<job>] deployment`.
3. Put the model behind it under `model`.
4. Add the model's price under `[prices."<model>"]`. A model without a price is
   refused in live mode.

List the models and versions available in the region:

```bash
az cognitiveservices model list -l northcentralus --query "[?kind=='OpenAI'].{name:model.name, version:model.version}" -o table
```

---

## 4. Commands

| Command | What it does | Who |
| :--- | :--- | :--- |
| `make llm-smoke` | One tiny live call that proves the Azure setup works, and prints its cost | Human only |
| `make generate-campaigns TIER=<tier> [COUNT=n] [RECORD=file]` | Generates campaigns with Azure and writes accepted ones to `content/campaigns/generated/<tier>/`. Prints every rejection with its reason, then the money left | Human only |
| `make refill` | The background job that keeps each tier stocked, in the foreground (Compose service `refill`; `make up` also starts it, and it only generates in `live` mode) | Human only |
| `make generate-local TIER=<tier> [BACKEND=codex\|claude\|gemini] [COUNT=n] [OUT=dir] [RECORD=file]` | The same pipeline, free, on a local AI tool (section 7). No Azure, no ledger | Anyone |
| `make stock-local [BACKEND=...] [TIER=<tier>]` | Tops every tier (or one) up to 3 committed generated campaigns, free on a local AI tool | Anyone |
| `make llm-spend` | Spend per model and job, and what's left under each cap | Anyone |
| `make seed` | Loads the seeds and `content/campaigns/generated/` into the database (the stack does this on every start). It checks each file's format only, so it takes seconds: CI already played every committed file in the runner (`make validate-campaigns`) | Anyone |
| `make validate-campaigns` | Validates every committed campaign (CI runs this). Generated files play only in the runner | Anyone |

`RECORD=/path/file.json` saves every LLM reply. A recording can become a
`replay` test fixture (see `tests/fixtures/llm/`).

---

## 5. Tuning: the `config/` folder

Edit these files yourself; no agent or code change is needed.

| File | Controls | Takes effect |
| :--- | :--- | :--- |
| `config/game.toml` | Each tier's stages, minutes per stage, starting lives, score multiplier; Run's `keys` turn rate | Restart the app (`make up` / `make dev`) |
| `config/generation.toml` | Per-tier guidance, allowed input styles, size baselines, topic lists, retries, pool size, worked examples | The next generation run (the refill job rereads it every pass) |
| `config/llm.toml` | Which deployment and model each job uses, reasoning effort, output limits, prices, spending caps, the local tools for free generation (`[command]`) | The next generation run |
| `config/prompts/*.md` | Every word sent to the LLM (Jinja templates) | The next generation run |

### Common changes

| I want to... | Change |
| :--- | :--- |
| Make a tier easier | `generation.toml` `[tiers.<tier>]`: soften `guidance`, lower `new_lines_per_stage` and `rules_per_stage`. Or give more time in `game.toml` `minutes_per_stage` |
| Give a tier more time or lives | `game.toml` `[tiers.<tier>]` `minutes_per_stage` / `starting_lives` |
| Add or remove a stage | `game.toml` `stages`. **Every campaign of that tier must then have that many stages**: `make validate-campaigns` lists the ones that don't, so regenerate them |
| Make `keys` games faster or slower | `game.toml` `keys_turns_per_second` (now 4). The generator is told the same rate |
| Keep real-time games off a tier | `generation.toml` `[tiers.<tier>]` `input_styles`: remove `"keys"` (Beginner allows only `none` and `lines`) |
| Add or ban topics | `generation.toml` `[tiers.<tier>]` `topics` |
| Change what kinds of program a tier gets (control panel, board game, text adventure, ...) | `generation.toml` `[tiers.<tier>]` `shapes`. Our code picks one at random with the topic, so campaigns differ in structure, not just story |
| Use a different model for a job | `llm.toml` `[roles.<job>]` `deployment` and `model` (and a price for it) |
| Spend less per campaign | Lower `reasoning_effort` (`minimal`, `low`, `medium`, `high`) or `max_output_tokens`, or use a cheaper model for `solver` |
| Change the caps | Save on `/admin/budget`, set `LLM_TOTAL_BUDGET_USD` / `LLM_DAILY_BUDGET_USD` in the shell, or edit `llm.toml` `[budget]` (every cap is bounded by `LLM_BUDGET_CEILING_USD`, default `total_usd`) |
| Keep more campaigns ready | `generation.toml` `[pool]` `fresh_per_tier` (then `make stock-local` so the committed stock matches) |
| Use another local AI tool or model | `llm.toml` `[command]`: `backend` is the default; each `[command.backends.<name>]` has its command and, under `.roles`, its model per job |
| Change the Overlord's voice or what the LLM is taught | `config/prompts/_voice.md`, `_contract.md`, `_check_api.md`, `_checks.md` |

### The prompt templates

| Template | Sent as | When |
| :--- | :--- | :--- |
| `system.md` | System message | Every plan, build, and retry call |
| `plan.md` | User message | Once per campaign: the title, then each stage's input style, prompt, and check plan |
| `build.md` | User message | Once per stage: the check script, reference program, and broken program |
| `retry.md` | User message | When our validator rejects a stage: the reasons, the attempt, and the solver's program |
| `solver.md` + `solver_system.md` | User + system message | Once per stage, with **only** what a player sees |
| `_*.md` | Included by the others | Shared sections: stage contract, check-script API, our quality checks, the voice |

Templates are Jinja (`{{ value }}`, `{% if %}`, `{% include %}`). `{#- ... -#}`
is a comment that's never sent. A mistake in a template stops generation with
a message naming the file.

### What dry runs taught us so far

- Models copy rules meant for them into the player's prompt ("Write a complete
  Python 3.13 program..."). `_voice.md` now forbids restating the general rules.
- A stage that reads one line and exits can only be tested with one input.
  The prompts now prefer stages that keep reading input.
- Without a hard time limit, a Hard campaign asked for spreadsheet cycle
  detection. `plan.md` now treats the minutes per stage as a hard scope limit.

---

## 6. Budget and spending

- **Caps** (`config/llm.toml` `[budget]`): **$85 total, $10 per day**. The $15
  gap is margin, because our cost is an estimate and Azure stops everything at
  $100.
- **How a call is capped:**
  1. Before sending, the ledger **reserves the call's worst case** (its full
     input plus `max_output_tokens`) under a database lock. A call that could
     cross either cap is refused before anything is sent, and two processes
     can't spend the same balance.
  2. After the reply, the reservation becomes the real cost. A 4xx error from
     Azure releases it, because nothing was charged. A timeout or 5xx keeps it,
     because Azure may have charged it.
- **Prices** come from the Azure retail price API (Global Standard, North
  Central US, 2026-12-02), per 1M tokens in / out:

  | Model | In / out per 1M tokens |
  | :--- | :--- |
  | gpt-5.5 | $5 / $30 |
  | gpt-5.4 | $2.50 / $15 |
  | gpt-5.3-codex | $1.75 / $14 |
  | gpt-5.4-mini | $0.75 / $4.50 |
  | gpt-5.4-nano | $0.20 / $1.25 |

  Reasoning tokens count as output.
- **Rough cost:** a few cents to a dollar or two per campaign attempt, depending
  on the tier and retries. Check real numbers with `make llm-spend` after a few
  runs.
- **The ledger is per database.** Each Postgres (your main checkout, another
  worktree) keeps its own `llm_usage_records`, so `make llm-spend` shows only
  that database's spend. Azure Cost Management is the overall truth (it lags
  about a day).

### Cap order and ceiling

The total and daily caps are chosen in this order:

1. Caps saved on the admin page (`/admin/budget`), when an admin has saved any.
2. Otherwise `LLM_TOTAL_BUDGET_USD` and `LLM_DAILY_BUDGET_USD` from the
   environment.
3. Otherwise `total_usd` and `daily_usd` in `config/llm.toml` `[budget]`.

Whichever source is used, each cap is lowered to `LLM_BUDGET_CEILING_USD` if
it is above it. `LLM_BUDGET_CEILING_USD` is read only from the environment and
can be at most `1000` (on the hosted server it is `60`; see
`deploy/azure/README.md`). If unset, the ceiling is `llm.toml`'s `total_usd`
(`85` today), so setting `LLM_TOTAL_BUDGET_USD=100` without raising the ceiling
gives a cap of `85` with no warning. The admin page cannot raise the ceiling
and refuses any cap above it.

---

## 7. Free generation on Codex, Claude Code, or Gemini (any OS)

`make generate-local` and `make stock-local` run the whole pipeline (plan,
build, solver, and validation in the runner) on an AI tool you already pay
for, instead of Azure. Nothing touches the Azure credit or the ledger, and no
key is needed. It works the same on macOS, Linux, and Windows.

### What you need

1. **Docker** running (the runner container validates every program).
2. **Python 3.13** with the project's packages (`make setup`).
3. **One** of these tools, installed and signed in:

   | `BACKEND=` | Tool | Install, then sign in once | Models it uses (`config/llm.toml`) |
   | :--- | :--- | :--- | :--- |
   | `codex` (default) | OpenAI Codex CLI, on a ChatGPT plan | `npm install -g @openai/codex`, then `codex login` | The same model as Azure (`[roles]`, now gpt-5.6-terra), so its results predict live mode |
   | `claude` | Claude Code, on a Claude plan | Install it (https://code.claude.com/docs), then run `claude` once and log in | Opus for plan and build, Sonnet for the solver (`[command.backends.claude.roles]`) |
   | `gemini` | Gemini through the Antigravity CLI (`agy`), on a Google plan | Install Antigravity, then run `agy` once and sign in | Gemini 4 Hydrogen (`[command.backends.gemini.roles]`); `agy models` lists yours |

   The tool must be on your `PATH`: `codex --version`, `claude --version`, or
   `agy --help` works in a new terminal. On Windows, npm's `.cmd` launchers
   are found automatically.

### Commands

Fill every tier up to its stock of 3 (only what's missing is generated):

```bash
make stock-local BACKEND=claude
```

One tier only:

```bash
make stock-local TIER=hard BACKEND=gemini
```

One extra campaign, written outside the repo so nothing gets committed by
accident:

```bash
make generate-local TIER=easy BACKEND=codex OUT=/tmp/us11-dry
```

Leave out `BACKEND` to use the default (`config/llm.toml` `[command]`
`backend`, Codex), or set `LLM_BACKEND` in your shell to change your own
default.

**No `make`** (for example Windows PowerShell or cmd): start the runner, then
call the script directly. Every `make` target above is a thin wrapper around
it.

```bash
docker compose up -d --build --wait runner
```

```bash
python scripts/generate_campaigns.py --local --backend claude --tier all --fill
```

`--tier` takes a tier name or `all`. `--fill` tops each tier up to the stock
target instead of making `--count` campaigns. `--out DIR` writes elsewhere,
and `--record FILE` saves every reply for replay tests.

### How long it takes

Each campaign is one plan call, then a build call and a solver call per stage
(plus a retry for a failed stage). A call takes one to several minutes, so a
Beginner campaign takes about 10 minutes and an Impossible one can take an
hour. With `--fill`, each campaign still needed gets up to 3 tries. Run
several tiers in separate terminals to go faster.

### Changing a tool's command or models

Each tool is a `[command.backends.<name>]` table in `config/llm.toml`:

- `argv` is the command. `{model}` and `{effort}` become the job's model and
  effort. `{schema}` and `{schema_json}` become the reply's JSON Schema (as a
  file, or as text). `{output}` is a file the reply is read from, and
  `{prompt}` a file holding the prompt, for tools that can't read stdin.
- `roles` sets the model per job (`plan`, `build`, `solver`). Without it, the
  Azure models in `[roles]` are used.
- `reply_fields` names the fields where a tool's JSON wrapper puts the answer.

The tool runs from an empty temporary folder, so it never reads this repo or
its agent instructions, and it never gets the Azure variables. To try any
other tool for one run, replace the whole command:

```bash
LLM_COMMAND='my-llm-cli --json' make generate-local TIER=easy
```

Without `{output}` in the command, the reply is read from stdout.

When it's done, review what it wrote (section 9), commit it, and run
`make seed` to load it into your database.

---

## 8. Pre-production: keeping the stock with Azure credit

The committed stock (section 1) means a new deployment never starts empty.
After that, the refill job spends Azure credit to keep every tier at 3 as
players use campaigns up. This is for the deployed game, run by a human:

1. Give the deployment the live settings from section 3 as **secrets**, never
   as a file in the repo: `LLM_MODE` set to `live`, `CONFIRM_LIVE` set to
   `yes`, `AZURE_OPENAI_ENDPOINT`, and `AZURE_OPENAI_API_KEY`.
2. Start the stack (`docker compose up -d`). The `refill` service starts with
   it, checks every minute (`[pool] interval_seconds`), and generates only for
   a tier that is short. Campaigns it accepts go straight into the database
   and are shared by every player.
3. Watch it with `docker compose logs -f refill`, and the spend with
   `make llm-spend`. It pauses at the caps (`config/llm.toml` `[budget]`).
   `LLM_TOTAL_BUDGET_USD` and `LLM_DAILY_BUDGET_USD` lower them for one
   deployment.

The web app itself never calls the LLM, so `web` keeps `LLM_MODE` at `fake`.

---

## 9. Reviewing and committing generated campaigns

1. Generate (`make generate-campaigns`). Accepted files land in
   `content/campaigns/generated/<tier>/gen-<topic>-<hash>.json`.
2. **Play Stage 1 of each one.** Read the prompts as a player:
   - Are they clear and fair?
   - Is the difficulty right for the tier?
   - Is the Overlord funny?
3. Delete the ones you don't like, and commit the rest. CI validates committed
   generated files in the runner, like seeds.
4. Record the total spend (`make llm-spend`) in the PR.

---

## 10. Troubleshooting

| Problem | Cause and fix |
| :--- | :--- |
| Runs always use the hand-written campaigns | There are no unplayed generated campaigns in **your** database yet. Run `make seed` to load the committed stock, or generate more (sections 2 and 7) |
| `make validate-campaigns` says a tier has too few generated campaigns | Every tier keeps 3 committed. Run `make stock-local TIER=<tier>` (section 7), review, and commit |
| `'codex' isn't installed or isn't on PATH` | Install that tool and sign in (section 7), or pick another with `BACKEND=claude` or `BACKEND=gemini` |
| A local tool's error says it isn't signed in | Run the tool by itself once (`codex login`, `claude`, or `agy`) and sign in |
| `Can't locate revision identified by '0010_llm_usage'` | Your database ran this branch before `dev`'s US9 migration took the number 0010; this one is now `0011_llm_usage`. If you don't need the data: `make down`, then `docker volume rm rokostasks_postgres_data`, then `make up` |
| `make refill` logs `pass stopped: live mode spends real money...` or `...needs AZURE_OPENAI_ENDPOINT and AZURE_OPENAI_API_KEY` | The live variables weren't exported in the terminal that ran `make refill` (section 3) |
| `live mode spends real money: set CONFIRM_LIVE ...` | Export `CONFIRM_LIVE=yes` in that terminal |
| `Daily cap: ... cap $10` / `Total cap: ...` | A cap was reached. Wait for tomorrow (the daily cap resets at UTC midnight), or raise it in `config/llm.toml` |
| `RequestDisallowedByAzure` when creating something | Wrong region (see the region policy in section 3) |
| `Generated campaigns are validated in the runner; start it with make runner` | Start the runner: `make runner` |
| `relation "llm_usage_records" does not exist` | Run `make migrate` once on that database |
| "Python couldn't be downloaded from cdn.jsdelivr.net" in Run | The browser can't fetch Pyodide. Check your connection, or allow `cdn.jsdelivr.net` in your ad or privacy blocker. Submit still works |
| A campaign is rejected | The reason is printed (or logged by the refill job). Common ones: the solver failed (the prompt left a rule out or was ambiguous), the broken program passed (the check is too weak), or the previous stage's reference passed (the stage adds nothing new). Tune the prompts in `config/prompts/` |
| Port 5433 is already in use | Another checkout's Postgres is running. Stop it, or use another port: `DB_HOST_PORT=5434 make db` with `TEST_DATABASE_URL` pointed at 5434 |
