# config/: the game's tuning knobs

Everything a human tunes without touching code lives here. Edit a file, then follow the
"takes effect" column. No agent is needed for any of it.

| File | What it controls | Takes effect |
| :--- | :--- | :--- |
| [game.toml](game.toml) | Each tier's stage count, minutes per stage, starting lives, score multiplier. How many turns per second Run plays a `keys` stage. | Restart the app (`make up` / `make dev`). |
| [generation.toml](generation.toml) | How the LLM writes campaigns: per-tier guidance, allowed input styles, size baselines, topic lists, retries, the refill pool size, and which seed stages it sees as examples. | The next generation run. The refill job reads it each pass. |
| [llm.toml](llm.toml) | Which Azure deployment and model each job uses, reasoning effort, output limits, prices, the total and daily spending caps, and the local AI tools (Codex, Claude Code, Gemini) for free generation. | The next generation run. |
| [prompts/](prompts/) | The exact text sent to the LLM (Jinja templates). | The next generation run. |

## Common changes

| I want to... | Change |
| :--- | :--- |
| Make Beginner easier | `generation.toml` `[tiers.beginner]`: lower `new_lines_per_stage`, soften `guidance`. Or give it more time in `game.toml`. |
| Give a tier more time or lives | `game.toml` `[tiers.<tier>]` `minutes_per_stage` / `starting_lives`. |
| Add a stage to a tier | `game.toml` `stages`. **Every campaign of that tier must then have that many stages**: run `make validate-campaigns` to see which no longer fit, and generate new ones. |
| Make `keys` games slower or faster in Run | `game.toml` `keys_turns_per_second`. The generator is told the same rate, so new games are designed for it. |
| Stop a tier from using real-time games | `generation.toml` `[tiers.<tier>]` `input_styles`: remove `"keys"`. |
| Add topics, or ban one | `generation.toml` `[tiers.<tier>]` `topics`. Our code picks one at random; the LLM never sees the list. |
| Use a cheaper or stronger model | `llm.toml` `[roles.<job>]`: `deployment` (the name you created in Azure) and `model` (for its price). Add a `[prices."<model>"]` entry for any new model, or live calls are refused. |
| Spend less per campaign | Lower `reasoning_effort` or `max_output_tokens`, or use a cheaper `model` for `solver`. |
| Change the spending caps | Save on `/admin/budget`, set `LLM_TOTAL_BUDGET_USD` / `LLM_DAILY_BUDGET_USD` in your shell, or edit `llm.toml` `[budget]`; every cap is bounded by `LLM_BUDGET_CEILING_USD`. |
| Keep more campaigns ready | `generation.toml` `[pool]` `fresh_per_tier`, then `make stock-local` so every tier has that many committed. |
| Use another local AI tool or model | `llm.toml` `[command]`: `backend` is the default, and each `[command.backends.<name>]` has its command and its model per job. |
| Change the Overlord's voice or the rules the LLM is taught | `prompts/_voice.md`, `prompts/_contract.md`, `prompts/_check_api.md`, `prompts/_checks.md`. |

Caps are chosen in the order `/admin/budget`, environment (`LLM_TOTAL_BUDGET_USD` /
`LLM_DAILY_BUDGET_USD`), then `llm.toml` `[budget]`, and each cap is lowered to
`LLM_BUDGET_CEILING_USD` (default `total_usd`, max `1000`) if above it.

## The prompts

| Template | Sent as | When |
| :--- | :--- | :--- |
| `system.md` | System message | Every plan, build, and retry call |
| `plan.md` | User message | Once per campaign: title, then each stage's input style, prompt, and check plan |
| `build.md` | User message | Once per stage: the check script, reference program, and broken program |
| `retry.md` | User message | When our validator rejects a stage: the reasons, the attempt, and the solver's program |
| `solver.md` | User message (no system message) | Once per stage, with **only** what a player sees |
| `_*.md` | Included by the others | Shared sections: the stage contract, the check-script API, our quality checks, the voice |

Templates use Jinja (`{{ value }}`, `{% if %}`, `{% include %}`). A mistake in a template stops
generation with a message naming the file. `{#- ... -#}` is a comment that is never sent.

## The LLM modes (`LLM_MODE`)

| Mode | What happens | Costs |
| :--- | :--- | :--- |
| `fake` (default everywhere) | No generation. The game plays committed campaigns. | Nothing |
| `replay` | Plays back recorded replies (`LLM_REPLAY_FILE`). Used by tests. | Nothing |
| `command` | Pipes each prompt to a local AI tool from `llm.toml` `[command]`: Codex (default), Claude Code, or Gemini. `make generate-local`, `make stock-local`. | Your own AI plan, no Azure |
| `live` | Calls Azure. Needs `CONFIRM_LIVE` set to `yes`, `AZURE_OPENAI_ENDPOINT`, and `AZURE_OPENAI_API_KEY` in the shell. Every call is priced, recorded, and capped. | Azure credit |

## Commands

```bash
make stock-local BACKEND=claude                 # free: top every tier up to 3 committed campaigns
make generate-local TIER=medium BACKEND=gemini  # free: one more campaign, into content/campaigns/generated/
make generate-local TIER=hard OUT=/tmp/try      # free, on Codex, into a scratch folder instead
make llm-spend                                  # what has been spent, and what's left
```

Live commands are for the LLM owner only (agents never run them; see
[.agents/llm-policy.md](../.agents/llm-policy.md)). Export the three variables in the one
terminal you run them from; never put the key in a file:

```bash
make llm-smoke                                  # one tiny call to prove the setup works
make generate-campaigns TIER=hard COUNT=1       # writes accepted campaigns for review
make generate-campaigns TIER=hard RECORD=/tmp/hard.json   # also save the replies for replay tests
make refill                                     # the background job that keeps every tier stocked
```

Accepted campaigns land in `content/campaigns/generated/<tier>/`. Play them, then commit the
good ones: `make seed` loads them, and `make validate-campaigns` (and CI) checks them on every PR.

## Free generation on a local AI tool

`[command]` in `llm.toml` has one backend per tool: `codex` (the default, on the same model as
Azure), `claude` (Claude Code), and `gemini` (the Antigravity CLI, `agy`). Pick one with
`BACKEND=` on the `make` command. Each must answer in the same JSON shape Azure does. Setup,
models, running without `make` on Windows, and replacing the command with `LLM_COMMAND` are in
[HOW_TO_CONFIG.md section 7](../HOW_TO_CONFIG.md#7-free-generation-on-codex-claude-code-or-gemini-any-os).
