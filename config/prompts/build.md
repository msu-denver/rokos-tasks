{#- File: build.md
    Description: The build call: write one stage's check script, reference
        program, and broken program, given the plan and the previous stage.
    Author(s): Tyler Black -#}
# Task: build Stage {{ stage.stage }} of "{{ plan.title }}"

Tier: {{ tier.label }} ({{ tier.stages }} stages, {{ tier.minutes_per_stage }} minutes each).

## The project

{{ plan.project }}

Core state: {{ plan.core_state }}

## The whole plan (for context)
{% for planned in plan.stages %}
### Stage {{ planned.stage }} (input: {{ planned.input }}){% if planned.stage == stage.stage %} <- the one you are building{% endif %}

Goal: {{ planned.goal }}

{{ planned.prompt }}

Check plan: {{ planned.check_plan }}
{% endfor %}

{% if previous %}
## Stage {{ previous.stage }}'s reference program (yours extends it)

```python
{{ previous.reference_program }}
```
{% endif %}

{% include "_contract.md" %}

{% include "_check_api.md" %}

{% include "_checks.md" %}

## A complete example stage (another topic; match its rigor, not its content)

Prompt (input: {{ example.input }}):

> {{ example.prompt }}

Check script:

```python
{{ example.check_script }}
```

Reference program:

```python
{{ example.reference_program }}
```

Broken program:

```python
{{ example.broken_program }}
```

## What to return

- `check_script`: the check script for Stage {{ stage.stage }}. It tests every rule of this stage, and the earlier rules this stage's prompt says still hold, through the screen alone.
- `reference_program`: a clean, readable program that does exactly what Stage {{ stage.stage }}'s prompt says{% if previous %}, written by extending Stage {{ previous.stage }}'s reference{% endif %}. It must pass the check on every run.
- `broken_program`: the reference with one subtle, realistic bug in this stage's new feature (an off-by-one, a missed edge case, a swapped direction). It must fail the check.
- `broken_bug`: one sentence describing that bug.
