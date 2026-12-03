{#- File: retry.md
    Description: The retry call: fix a stage our validator rejected, given
        the reasons.
    Author(s): Tyler Black -#}
# Task: fix Stage {{ stage.stage }} of "{{ plan.title }}"

Our validator rejected your Stage {{ stage.stage }}. This is your one chance to fix it; if it fails again, the whole campaign is thrown away.

The project: {{ plan.project }}

## Why it was rejected

{% for problem in problems %}
- {{ problem }}
{% endfor %}

## The stage prompt the player sees (input: {{ stage.input }})

> {{ stage.prompt }}

## Your previous attempt

Check script:

```python
{{ attempt.check_script }}
```

Reference program:

```python
{{ attempt.reference_program }}
```

Broken program:

```python
{{ attempt.broken_program }}
```

{% if solver_program %}
The independent solver read only the prompt above and wrote:

```python
{{ solver_program }}
```
{% endif %}

{% if previous %}
## Stage {{ previous.stage }}'s reference program (yours extends it)

```python
{{ previous.reference_program }}
```
{% endif %}

{% include "_check_api.md" %}

{% include "_checks.md" %}

{% include "_voice.md" %}

## What to return

The same fields as before, all of them complete: `prompt`, `check_script`, `reference_program`, `broken_program`, and `broken_bug`.

Fix the cause, not the symptom. If the solver failed because the prompt was ambiguous or left a rule out, rewrite the prompt so it states the rule exactly (same feature, same input style, same voice). If the check was wrong, too strict, or too weak, fix the check. Never weaken a check just to let a wrong program through.
