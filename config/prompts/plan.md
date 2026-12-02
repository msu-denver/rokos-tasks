{#- File: plan.md
    Description: The plan call: pick the program for one campaign and write
        every stage's input style and prompt.
    Author(s): Tyler Black -#}
# Task: plan one campaign

Topic: **{{ topic }}**. Build a campaign around this topic. Make it your own: choose the details, the rules, and how it grows across stages.

Difficulty tier: **{{ tier.label }}**. {{ tier.stages }} stages, {{ tier.minutes_per_stage }} minutes per stage, {{ tier.starting_lives }} lives.

What this tier means: {{ gen.guidance | trim }}

Baseline per stage (a guide, not a rule; difficulty is brain power as much as code length): about {{ gen.new_lines_per_stage }} new lines of player code and {{ gen.rules_per_stage }} rules the check enforces.

Allowed input styles for this tier: {{ gen.input_styles | join(", ") }}. Use no other.

{% include "_contract.md" %}

{% include "_voice.md" %}

{% include "_check_api.md" %}

{% include "_checks.md" %}

## What to return

- `title`: the campaign's name (a few words).
- `stages`: exactly {{ tier.stages }} stages, numbered 1 to {{ tier.stages }}. Each has:
  - `stage`: its number.
  - `input`: its input style.
  - `prompt`: the stage prompt, in the Overlord's voice, stating every rule exactly.
  - `check_plan`: two to four plain sentences for the engineer who writes the check script: what the check sends, what it reads, and which rules it tests. This is never shown to the player.

Plan the whole arc first. Stage 1 is small (often static, with input style `none`). Each later stage adds one clear mechanic that a check can test through the screen alone. Make sure every stage can be tested deterministically even if the player's program uses randomness the prompt allows.
