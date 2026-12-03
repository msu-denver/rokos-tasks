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
- **Which campaign a player gets:** an unplayed **generated** campaign first,
  then an unplayed hand-written seed (seeds only fill gaps), then the one that
  player started least recently.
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
     terminal. It tops every tier up to 3 fresh campaigns every 5 minutes, and
     pauses at the spending caps.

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
them. Commit at least one per tier.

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

**Rules:**
- **Never put the key in `.env` or any other file.** Agents run in this repo,
  and the policy depends on them never seeing it.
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
| `make refill` | The background job that keeps each tier stocked (Compose service `refill`, profile `llm`) | Human only |
| `make generate-local TIER=<tier> [COUNT=n] [OUT=dir] [RECORD=file]` | The same pipeline as a free dry run through `config/llm.toml` `[command]` (Codex). No Azure, no ledger | Anyone |
| `make llm-spend` | Spend per model and job, and what's left under each cap | Anyone |
| `make seed` | Loads the seeds and `content/campaigns/generated/` into the database. Generated files are validated in the runner, so the runner starts too | Anyone |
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
| `config/llm.toml` | Which deployment and model each job uses, reasoning effort, output limits, prices, spending caps, the dry-run command | The next generation run |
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
| Change the caps | `llm.toml` `[budget]`. For one run only: `LLM_TOTAL_BUDGET_USD` / `LLM_DAILY_BUDGET_USD` in the shell |
| Keep more campaigns ready | `generation.toml` `[pool]` `fresh_per_tier` |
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

---

## 7. Dry runs on your Codex plan (free)

`make generate-local` runs the whole pipeline (plan, build, solver, and
validation in the runner) with a local command instead of Azure. By default
that command is:

```
codex exec --skip-git-repo-check --ephemeral --sandbox read-only --model gpt-5.4-mini --output-schema {schema} --output-last-message {output} -
```

- Use a model close to the Azure one (a mini for a mini deployment), so the
  results predict what Azure will do. If your plan doesn't offer
  `gpt-5.4-mini`, change `--model` in `config/llm.toml` `[command]`.
- Try another tool for one run:

  ```bash
  LLM_COMMAND='my-llm-cli --json' make generate-local TIER=easy
  ```

  Without `{output}` in the command, the reply is read from stdout.
- Write campaigns somewhere outside the repo so nothing gets committed by
  accident:

  ```bash
  make generate-local TIER=beginner OUT=/tmp/us11-dry PYTHON=.venv/bin/python
  ```

---

## 8. Reviewing and committing generated campaigns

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

## 9. Troubleshooting

| Problem | Cause and fix |
| :--- | :--- |
| Runs always use the hand-written campaigns | There are no unplayed generated campaigns in **your** database yet. Run `make refill`, or `make generate-campaigns` and then `make seed` (section 2) |
| `make refill` logs `pass stopped: live mode spends real money...` or `...needs AZURE_OPENAI_ENDPOINT and AZURE_OPENAI_API_KEY` | The live variables weren't exported in the terminal that ran `make refill` (section 3) |
| `live mode spends real money: set CONFIRM_LIVE ...` | Export `CONFIRM_LIVE=yes` in that terminal |
| `Daily cap: ... cap $10` / `Total cap: ...` | A cap was reached. Wait for tomorrow (the daily cap resets at UTC midnight), or raise it in `config/llm.toml` |
| `RequestDisallowedByAzure` when creating something | Wrong region (see the region policy in section 3) |
| `Generated campaigns are validated in the runner; start it with make runner` | Start the runner: `make runner` |
| `relation "llm_usage_records" does not exist` | Run `make migrate` once on that database |
| "Python couldn't be downloaded from cdn.jsdelivr.net" in Run | The browser can't fetch Pyodide. Check your connection, or allow `cdn.jsdelivr.net` in your ad or privacy blocker. Submit still works |
| A campaign is rejected | The reason is printed (or logged by the refill job). Common ones: the solver failed (the prompt left a rule out or was ambiguous), the broken program passed (the check is too weak), or the previous stage's reference passed (the stage adds nothing new). Tune the prompts in `config/prompts/` |
| Port 5433 is already in use | Another checkout's Postgres is running. Stop it, or use another port: `DB_HOST_PORT=5434 make db` with `TEST_DATABASE_URL` pointed at 5434 |
