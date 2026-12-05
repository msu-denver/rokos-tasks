{#- File: plan.md
    Description: The plan call: design the whole project first, then split
        it into stages and write every stage's input style and prompt.
    Author(s): Tyler Black -#}
# Task: plan one campaign

Topic: **{{ topic }}**. Kind of program: **{{ shape }}**. Build this kind of program around this topic and make it your own: choose the details and the rules. The topic comes first: if the pairing would force unnatural actions or words onto the topic, keep the topic's natural actions and pick the closest kind of program that fits them.

Difficulty tier: **{{ tier.label }}**. {{ tier.stages }} stages, {{ tier.minutes_per_stage }} minutes per stage, {{ tier.starting_lives }} lives.

What this tier means: {{ gen.guidance | trim }}

## Step 1: design the whole project before any stage

Decide what the finished program is, the way its user would describe it, and what data it keeps. Every stage is a visible piece of that one program, and the player builds it up across the stages. Keep the finished program small enough that all {{ tier.stages }} stages together fit the tier.

## Step 2: split it into stages

- **Stage 1 builds the foundation:** the core state and a display drawn from that state{% if "none" in gen.first_stage_styles %}. On this tier Stage 1 may just print the starting display and end, but the display must still come from the state.{% else %}, plus the simplest way to change it by reading input. A program that prints fixed text must not pass Stage 1. Stage 1's input style is one of: {{ gen.first_stage_styles | join(", ") }}.{% endif %}
- **Each later stage adds exactly one new idea** to the same program, and the player starts from their own previous program. Each new idea grows the project's central idea; it never bolts on an unrelated feature.
- **Every mechanic makes sense for the real thing and the story.** Controls and screens work the way the real thing would present them to its user, asking for a choice or showing a status where a real one would. A rule that exists only to give the check something to test, with no reason the thing would behave that way, doesn't belong.
- **Size each stage for the clock.** A competent {{ tier.label }} player must understand a stage's prompt in under a minute, and write and test the change in about half of the {{ tier.minutes_per_stage }} minutes. That's about {{ gen.rules_per_stage }} rules and {{ gen.new_lines_per_stage }} new lines of code per stage, and the brain power counts as much as the lines. If an idea needs more than that, split it across stages or leave it out.
- **Keep each prompt under about {{ gen.prompt_words }} words.**
- **A stage that reads input should keep reading it (a loop)** whenever that lets one run of the check test every rule. A stage that reads one line and exits can only be tested with one line.
- **Every stage must be testable deterministically,** even if the player's program uses randomness the prompt allows.

Allowed input styles for this tier: {{ gen.input_styles | join(", ") }}. Use no other. From Stage 2 on, every stage reads input ({{ gen.input_styles | reject("equalto", "none") | join(" or ") }}), because a stage without input could be passed by printing fixed text.

{% include "_contract.md" %}

{% include "_voice.md" %}

{% include "_check_api.md" %}

{% include "_checks.md" %}

## What to return

- `title`: the campaign's name (a few words).
- `project`: two or three plain sentences describing the finished program, as its user would. Players see Stage 1's prompt, so put the short version of this there too.
- `core_state`: one or two sentences naming the data the program keeps from Stage 1 on, with its starting values and limits.
- `stages`: exactly {{ tier.stages }} stages, numbered 1 to {{ tier.stages }}. Each has:
  - `stage`: its number.
  - `input`: its input style.
  - `goal`: one sentence saying what this stage adds to the program.
  - `prompt`: the stage prompt, in the shape described above.
  - `check_plan`: two to four plain sentences for the engineer who writes the check script: what the check sends, what it reads, and which rules it tests. This is never shown to the player.
